"""Require the scope of experience in the same passage as its duration."""
import re

from .models import Experience, Period
from .policy import durations

# Supplement the structured JD groups when the extractor drops a named tool.
# A dependency is not evidence of the reverse relationship (e.g. Java -> Spring).
_ALIASES = {
    "node.js": ("nodejs", "node.js"), "express": ("express", "express.js", "expressjs"),
    "nestjs": ("nestjs", "nest.js"), "react": ("react", "react.js", "reactjs"),
    "next.js": ("next.js", "nextjs"), "spring boot": ("spring boot", "springboot"),
    "typescript": ("typescript",), "javascript": ("javascript",), "python": ("python",),
    "sql": ("sql",), "java": ("java",), "golang": ("golang", "go"),
    "kubernetes": ("kubernetes", "k8s"), "postgresql": ("postgresql", "postgres"),
    "c#": ("c#",), "c++": ("c++",), ".net": (".net", "dotnet"),
}
_CANONICAL = {alias: name for name, aliases in _ALIASES.items() for alias in aliases}
_IMPLIES = {"node.js": {"express", "nestjs"}, "react": {"next.js"}}
_BOUNDARY = re.compile(
    r"(?<=[.!?;])\s+|[•▪]|\n\s*\n|(?=\b(?:skills?|kỹ năng)\s*:)|"
    r",\s*(?=(?:proficient|familiar|skilled|strong|knowledge|thành thạo|biết)\b)", re.I,
)
_INFERRED = re.compile(
    r"\b(?:familiarity|basic knowledge|strong (?:foundation|knowledge)|learning|"
    r"knowledge of|no experience|without|never used|not using|not used|no prior|"
    r"coursework|training|tutorials?|personal projects?|non[- ]production|học thử|bài tập|"
    r"đang học|chưa dùng|chưa sử dụng|chưa có|biết cơ bản|kiến thức về)\b"
    r"|\b(?:foundation|familiarity)\b", re.I,
)
_OR = re.compile(r"\s*(?:,?\s*\b(?:or|hoặc)\b|/)\s*", re.I)
_PRODUCTION = re.compile(
    r"\b(?:production|customer-facing|live traffic|real users|người dùng thực tế|"
    r"(?:orders|requests|transactions|users)\s*(?:/|per )\s*(?:day|hour|second))\b", re.I,
)


def _name(text: str) -> str:
    return " ".join(text.casefold().split())


def _token(name: str) -> str:
    return r"(?<![\w+#])" + re.escape(name) + r"(?![\w+#])"


def _known(text: str) -> set[str]:
    return {_CANONICAL[m.group()] for m in _TECH.finditer(_name(text))}


_TECH = re.compile("|".join(_token(term) for term in sorted(_CANONICAL, key=len, reverse=True)))


def _listed(condition: Experience) -> list[set[str]]:
    quote = _name(condition.quote)
    groups = []
    for choices in condition.technology_groups:
        terms = {_name(c) for c in choices if c.strip()}
        found = {_CANONICAL.get(c, c) for c in terms if re.search(_token(c), quote) and len(_known(c)) < 2}
        if found:
            groups.append(found)
    return groups


def technology_groups(condition: Experience) -> list[set[str]]:
    """Derive explicit conjunctions from the JD even if the model mislabels them."""
    quote = _name(condition.quote)
    matches = list(_TECH.finditer(quote))
    groups: list[set[str]] = []
    for i, match in enumerate(matches):
        name = _CANONICAL[match.group()]
        if i and _OR.fullmatch(quote[matches[i-1].end():match.start()]):
            groups[-1].add(name)
        else:
            groups.append({name})
    for group in _listed(condition):
        if group - _ALIASES.keys():
            # Preserve an OR with an unfamiliar tool instead of requiring both.
            groups = [g for g in groups if not g.issubset(group)]
            groups.append(group)
    return groups


def _covers(groups: list[set[str]], text: str) -> bool:
    present = _known(text)
    present.update({name for name, implies in _IMPLIES.items() if present & implies})
    for choices in groups:
        if not (present & choices or any(re.search(_token(c), _name(text)) for c in choices)):
            return False
    return True


def supports_period(groups: list[set[str]], row: Period) -> bool:
    """A career total must state the technologies in the duration clause itself."""
    if not groups:
        return True
    if row.scope == "explicit_domain_total" or (row.months and not (row.start and row.end)):
        passages = [s for s in _BOUNDARY.split(row.quote) if durations(s) == [row.months]]
    else:
        # Keep separate jobs separate. A skill inventory is never a work record.
        passages = [re.split(r"\b(?:skills|kỹ năng)\s*:|\n(?:skills|kỹ năng)\b", row.quote, flags=re.I)[0]]
    return any(not _INFERRED.search(s) and _covers(groups, s) for s in passages)


def supports_environment(condition: Experience, row: Period) -> bool:
    """Production context must belong to this job or duration, not a separate claim."""
    if not re.search(r"\bproduction\b", condition.quote, re.I):
        return True
    if row.scope == "role":
        return bool(_PRODUCTION.search(row.quote))
    return any(durations(sentence) == [row.months] and _PRODUCTION.search(sentence)
               for sentence in _BOUNDARY.split(row.quote))
