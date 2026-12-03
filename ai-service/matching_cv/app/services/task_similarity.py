"""Requirement-level similarity for explicit co-use of skills in one task."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

import torch
from torch.nn import functional as F
from torch_geometric.data import HeteroData

from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill
from matching_cv.research.paper_aligned_gnn.schemas import PaperAlignedGraphData

from matching_cv.app.schemas.gnn_inference import TaskMatch
from matching_cv.app.services.extraction_adapter import build_term_pattern
from matching_cv.app.services.semantic_embedding_service import semantic_embedding_service


# Explicit instrumental constructions. A list, alternative or negated claim is
# insufficient to connect skills to a shared task.
_ACTION = (r"automat\w*|execut\w*|quer(?:y|ied|ying)|ran|run\w*|writ\w*|wrote|"
           r"build\w*|built|deploy\w*|integrat\w*|process\w*|develop\w*|"
           r"implement\w*|test\w*|monitor\w*|generat\w*|schedul\w*|"
           r"tự động hóa|truy vấn|xây dựng|viết|triển khai|tích hợp|xử lý|kiểm thử")
_ACTION_RE = re.compile(rf"\b(?:{_ACTION})\b", re.I)
_LINK = re.compile(r"\b(?:us(?:e[ds]?|ing)|with|via|through|in|into|from|to|"
                   r"bằng|để|với|thông qua|kết hợp|sử dụng|dùng)\b", re.I)
_EXCLUDE = re.compile(r"\b(?:or|either|without|not|never|no experience|hoặc|chưa|không)\b", re.I)
_SEPARATE_PURPOSES = re.compile(r"\b(?:for|to|để)\b[^.;\n]*\b(?:and|và)\b[^.;\n]*\b(?:for|to|để)\b", re.I)
_INVENTORY = re.compile(r"^(?:required skills|technical skills|skills|technologies|stack|kỹ năng|công nghệ)\s*:", re.I)
# Stack notation identifies the tool on each side of a delivered feature.
_TOOL = r"[\w.#-]+"
_STACK_ROLE = re.compile(
    rf"(?P<stack>{_TOOL}(?:\s*[/+]\s*{_TOOL})*)\s+(?P<role>back[- ]?end|front[- ]?end)s?\b", re.I
)
_CROSS_STACK = re.compile(r"\b(?:spanning|across|end[- ]to[- ]end|full[- ]stack|features?|applications?)\b", re.I)
_BULLET = re.compile(r"^\s*[•●▪*-]\s+")
_CONTINUES = re.compile(r"(?:\b(?:and|with|using|a|the|our|by)|[,+(])\s*$", re.I)
_CLAUSE = re.compile(rf"[;•!?]+|(?<=[.])\s+|,\s*(?:while|whereas)\s+|"
                     rf"\s+(?:and|và)\s+(?=(?:I\s+|tôi\s+)?(?:{_ACTION}|used|dùng|sử dụng)\b)", re.I)


@dataclass(frozen=True)
class Task:
    text: str
    skills: frozenset[int]
    # Each entry is a required role and the source-stated alternatives for that slot.
    roles: tuple[tuple[str, frozenset[str]], ...] = ()
    mentions: frozenset[str] = frozenset()


@dataclass(frozen=True)
class TaskGraph:
    requirements: list[Task]
    evidence: list[Task]


def _clauses(text: str):
    """Preserve wrapped bullet evidence while keeping different projects separate."""
    paragraph = ""
    for line in text.splitlines():
        stripped = line.strip()
        if (_BULLET.match(paragraph) and stripped and not _BULLET.match(line)
                and not paragraph.rstrip().endswith((".", "!", "?", ";", ":"))
                and (stripped[0].islower() or stripped[0].isdigit() or _CONTINUES.search(paragraph)
                     or paragraph.count("(") > paragraph.count(")"))):
            paragraph += "\n" + line
        else:
            yield from _CLAUSE.split(paragraph)
            paragraph = line
    yield from _CLAUSE.split(paragraph)


def _stack_task(clause, aliases):
    """Bind stack terms to their roles in one action. Slash denotes a stack
    family for this relation; plus denotes additional participating tools."""
    if not _CROSS_STACK.search(clause):
        return None
    roles, nodes = [], set()
    for match in _STACK_ROLE.finditer(clause):
        role = re.sub(r"[- ]", "", match["role"].casefold())
        for slot in match["stack"].split("+"):
            terms = frozenset(normalize_canonical_skill(term.strip()) for term in slot.split("/"))
            if not any(aliases.get(term) for term in terms):
                return None
            roles.append((role, terms))
            for term in terms:
                nodes.update(aliases.get(term, ()))
    if {role for role, _ in roles} == {"backend", "frontend"} and len(nodes) >= 2:
        return Task(clause, frozenset(nodes), tuple(roles))
    return None


def _matched_roles(req: Task, evidence: Task) -> dict[str, list[str]] | None:
    """None means unsupported. An empty mapping is an ordinary (untyped) joint task."""
    if not req.roles:
        return {} if req.skills.issubset(evidence.skills) else None
    available = defaultdict(set)
    for role, terms in evidence.roles:
        available[role].update(terms)
    # An unlabeled but explicit joint action can support the concrete tools.
    # When roles are stated, require agreement on the roles too.
    unlabeled = not evidence.roles and not _STACK_ROLE.search(evidence.text)
    matched = defaultdict(set)
    for role, options in req.roles:
        overlap = options & (evidence.mentions if unlabeled else available[role])
        if not overlap:
            return None
        matched[role].update(overlap)
    return {role: sorted(terms) for role, terms in matched.items()}


def _tasks(text: str, names: list[tuple[int, list[str]]]) -> list[Task]:
    patterns = [(i, build_term_pattern(name)) for i, aliases in names for name in set(aliases) if name]
    aliases = defaultdict(set)
    for index, surfaces in names:
        for surface in surfaces:
            aliases[normalize_canonical_skill(surface)].add(index)
    tasks = []
    seen = set()
    for clause in _clauses(text):
        clause = clause.strip(" \t\r-:").removesuffix(".")
        key = " ".join(clause.casefold().split())
        if not key or key in seen or _EXCLUDE.search(clause):
            continue
        if _INVENTORY.match(clause) or _SEPARATE_PURPOSES.search(clause):
            continue
        if not _ACTION_RE.search(clause):
            continue
        stack = _stack_task(clause, aliases)
        if stack is not None:
            tasks.append(stack)
            seen.add(key)
            continue
        if not _LINK.search(clause):
            continue
        # Keep the longest mention at an offset (e.g. SQL Server vs SQL).
        spans = sorted((m.start(), -m.end(), i) for i, pat in patterns for m in pat.finditer(clause))
        skills, mentions = set(), set()
        end = -1
        for start, neg_end, i in spans:
            if start >= end:
                end = -neg_end
                skills.add(i)
                mentions.add(normalize_canonical_skill(clause[start:end]))
        if len(skills) >= 2:
            tasks.append(Task(clause, frozenset(skills), mentions=frozenset(mentions)))
            seen.add(key)
    return tasks


def build_task_graph(
    graph_data: PaperAlignedGraphData, node_ids: list[str], cv_text: str, jd_text: str,
    jd_groups: dict[str, tuple[str, ...]] | None = None,
) -> TaskGraph | None:
    """Incidence lists refer to the exact skill node indices used by the GNN."""
    jd_names, cv_names = [], []
    for i, node_id in enumerate(node_ids):
        node = graph_data.skill_nodes[node_id]
        for canonical, surfaces, names in (
            (node.jd_canonical_id, node.jd_surface_names, jd_names),
            (node.cv_canonical_id, node.cv_surface_names, cv_names),
        ):
            if canonical:
                aliases = [canonical, canonical.replace("-", " "), *surfaces]
                if names is jd_names and jd_groups:
                    aliases.extend(jd_groups.get(canonical, ()))
                names.append((i, aliases))
    requirements = _tasks(jd_text, jd_names)
    return TaskGraph(requirements, _tasks(cv_text, cv_names)) if requirements else None


def score_tasks(
    tasks: TaskGraph, graph: HeteroData, skill_states: torch.Tensor, base: float
) -> tuple[float, list[TaskMatch]]:
    """Pool trained GNN states at task nodes and compare only grounded CV clauses."""
    texts = [t.text for t in tasks.requirements + tasks.evidence]
    vectors = semantic_embedding_service.encode_unique_texts(texts)
    cv_indices = graph["resume", "has_skill", "skill"].edge_index[1]
    inputs = F.normalize(graph["skill"].x, dim=1)
    edges = graph["job", "requires_skill", "skill"]
    weights = dict(zip(edges.edge_index[1].tolist(), edges.edge_attr.flatten().tolist()))
    if sum(weights.values()) <= 0:
        weights = dict.fromkeys(weights, 1.0)
    # Distribute each skill's importance across the requirements that use it.
    counts = Counter(i for task in tasks.requirements for i in task.skills)
    total = sum(weights.values())
    score = base
    rows = []

    def pool(task: Task) -> torch.Tensor:
        indices = sorted(task.skills)
        # The task text determines each incident skill's contribution to its
        # task node. The messages are the trained GNN's final skill states.
        query = torch.as_tensor(vectors[task.text], device=inputs.device, dtype=inputs.dtype)
        attention = (inputs[indices] @ query).softmax(0)
        return F.normalize(attention @ skill_states[indices], dim=0)

    evidence_states = [pool(evidence) for evidence in tasks.evidence]
    for req in tasks.requirements:
        indices = sorted(req.skills)
        atomic = 0.0
        if cv_indices.numel():
            atomic = (inputs[indices] @ inputs[cv_indices].T).amax(1).clamp(0, 1).mean().item()
        state = pool(req)
        best, quote, roles = 0.0, None, {}
        for ev, ev_state in zip(tasks.evidence, evidence_states):
            supported_roles = _matched_roles(req, ev)
            if supported_roles is None:
                continue
            semantic = float(vectors[req.text] @ vectors[ev.text])
            similarity = max(0.0, min(1.0, semantic)) * float(state.dot(ev_state).clamp(0, 1))
            if similarity > best:
                best, quote, roles = similarity, ev.text, supported_roles
        weight = sum(weights[i] / counts[i] for i in indices) / total
        local = (atomic + best) / 2
        # Half the covered importance goes to the local readout; independent
        # requirements retain the document GNN prediction as their baseline.
        score += 0.5 * weight * (local - base)
        rows.append(TaskMatch(
            requirement=req.text,
            skills=[graph["skill"].canonical_ids[i] for i in indices],
            evidence=quote,
            matched_roles=roles,
            skill_similarity=atomic,
            relation_similarity=best,
            importance_share=min(1.0, weight),
        ))
    return max(0.0, min(1.0, score)), rows
