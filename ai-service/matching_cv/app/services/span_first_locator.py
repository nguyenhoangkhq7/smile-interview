"""
Stage 6C.3B.7: Span-First Mention Locator and Deterministic Evidence Grounding Service.

Decouples semantic skill discovery from text localization:
1. Locates extracted skill mentions directly against document text using controlled deterministic fallbacks.
2. Slices exact sentence boundaries and assigns structural section tags offline.
3. Preserves character-level provenance and verbatim substring invariants without LLM hallucination.
"""

from dataclasses import dataclass
import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional, Set, Tuple

from matching_cv.app.services.section_tagger import find_section_spans, SectionSpan

logger = logging.getLogger(__name__)


@dataclass
class GroundedMention:
    """Represents a deterministically grounded mention span in text."""
    surface_form: str
    sentence: str
    start: Optional[int]                 # sentence start offset
    end: Optional[int]                   # sentence end offset
    mention_start: Optional[int]         # mention start offset
    mention_end: Optional[int]           # mention end offset
    section: Optional[str]
    offset_resolved: bool
    verbatim_ok: bool
    match_strategy: str                  # exact_word, exact_sub, casefold_word, whitespace_norm, ungrounded
    is_ambiguous: bool = False
    ambiguous_count: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "surface_form": self.surface_form,
            "sentence": self.sentence,
            "start": self.start,
            "end": self.end,
            "mention_start": self.mention_start,
            "mention_end": self.mention_end,
            "section": self.section,
            "offset_resolved": self.offset_resolved,
            "verbatim_ok": self.verbatim_ok,
            "match_strategy": self.match_strategy,
            "is_ambiguous": self.is_ambiguous,
            "ambiguous_count": self.ambiguous_count,
        }


_BENEFITS_SECTION_KEYWORDS = (
    "benefit",
    "perk",
    "compensation",
    "salary",
    "quyền lợi",
    "phúc lợi",
    "đãi ngộ",
    "thu nhập",
)

_CV_NEGATION_PATTERNS = (
    re.compile(r"\bno\s+(?:prior\s+)?(?:experience|exposure|knowledge|background)\s+(?:with|in|of)\b", re.IGNORECASE),
    re.compile(r"\b(?:never|haven't|have\s+not|didn't|did\s+not)\s+(?:used|worked\s+with|built|migrated|reduced)\b", re.IGNORECASE),
    re.compile(r"\b(?:lack(?:ing)?|without)\s+(?:experience|knowledge)\s+(?:with|in|of)\b", re.IGNORECASE),
    re.compile(r"(?:chưa\s+có\s+kinh\s+nghiệm|chưa\s+từng\s+(?:sử\s+dụng|dùng|làm\s+việc\s+với)|không\s+có\s+kinh\s+nghiệm)", re.IGNORECASE),
)

_JD_NEGATION_PATTERNS = (
    re.compile(r"\b(?:not\s+required|no\s+prior\s+experience\s+(?:required|needed)|not\s+needed|we\s+do\s+not\s+use|no\s+longer\s+use)\b", re.IGNORECASE),
    re.compile(r"(?:không\s+yêu\s+cầu|không\s+cần\s+thiết|không\s+sử\s+dụng|không\s+dùng)", re.IGNORECASE),
)


def is_benefits_section_name(section: Optional[str]) -> bool:
    """Return True when a section tag represents JD perks/benefits rather than skill requirements."""
    if not section:
        return False
    lowered = section.casefold()
    return any(kw in lowered for kw in _BENEFITS_SECTION_KEYWORDS)


def is_negated_skill_sentence(sentence: str, mention: str, doc_type: str = "CV") -> bool:
    """Detect explicit negation of a skill mention within its local clause (EN & VI)."""
    if not sentence or not mention:
        return False
    # Inspect the local clause containing the mention to avoid false negation from unrelated clauses
    clauses = re.split(r"[;.]|\b(?:but|however|nhưng|tuy nhiên)\b", sentence, flags=re.IGNORECASE)
    mention_cf = mention.casefold()
    target_clauses = [c for c in clauses if mention_cf in c.casefold()] or [sentence]
    patterns = _JD_NEGATION_PATTERNS if doc_type.upper() == "JD" else _CV_NEGATION_PATTERNS
    for clause in target_clauses:
        # Preserve optional/nice-to-have cues in JD ("không bắt buộc" is optional, not negated)
        if doc_type.upper() == "JD" and "không bắt buộc" in clause.casefold():
            continue
        if any(pat.search(clause) for pat in patterns):
            return True
    return False


def filter_grounded_mentions_by_context(
    grounded_mentions: List[GroundedMention],
    mention: str,
    doc_type: str = "CV",
) -> List[GroundedMention]:
    """Filter out JD benefits-only spans and negated-clause spans from grounded mentions."""
    valid: List[GroundedMention] = []
    for gm in grounded_mentions:
        if not gm.offset_resolved or not gm.sentence:
            continue
        if doc_type.upper() == "JD" and is_benefits_section_name(gm.section):
            continue
        if is_negated_skill_sentence(gm.sentence, gm.surface_form or mention, doc_type=doc_type):
            continue
        valid.append(gm)
    return valid


def _build_word_boundary_pattern(mention: str, case_sensitive: bool = True) -> Optional[re.Pattern]:
    """
    Constructs Unicode-safe regex pattern matching mention with boundary lookarounds.
    Handles Vietnamese diacritics and symbols (e.g., 'C++', 'C#', '.NET') where \\b fails.
    """
    clean = mention.strip()
    if not clean:
        return None

    escaped = re.escape(clean)

    # Left boundary: Unicode-aware word boundary or punctuation-safe symbol boundary
    if clean.startswith("."):
        left_boundary = r"(?<![\w.])"
    elif re.match(r"^\w", clean, flags=re.UNICODE):
        left_boundary = r"(?<!\w)"
    else:
        left_boundary = r"(?<![\w+#])"

    # Right boundary: avoid matching 'C' inside 'C++'/'C#', and allow trailing punctuation like ',' or ')'
    if clean.upper() == "C":
        right_boundary = r"(?![\w+#])"
    elif clean[-1] in "+#":
        right_boundary = r"(?![\w+#])"
    elif re.search(r"\w$", clean, flags=re.UNICODE):
        right_boundary = r"(?!\w)"
    else:
        right_boundary = r"(?!\w)"

    pattern_str = f"{left_boundary}{escaped}{right_boundary}"
    flags = re.UNICODE | (0 if case_sensitive else re.IGNORECASE)
    try:
        return re.compile(pattern_str, flags)
    except re.error:
        return None


def _build_whitespace_pattern(mention: str, case_sensitive: bool = True) -> Optional[re.Pattern]:
    """Builds regex pattern matching tokens separated by flexible whitespace / punctuation."""
    tokens = [t.strip() for t in re.split(r"\s+", mention.strip()) if t.strip()]
    if not tokens:
        return None

    escaped_tokens = [re.escape(t) for t in tokens]
    # Allow whitespace and optional hyphens/slashes between tokens
    sep = r"[\s\-_/]+"
    inner = sep.join(escaped_tokens)

    left = r"(?<!\w)" if re.match(r"^\w", tokens[0]) else r"(?<!\S)"
    right = r"(?!\w)" if re.search(r"\w$", tokens[-1]) else r"(?!\S)"

    pattern_str = f"{left}{inner}{right}"
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        return re.compile(pattern_str, flags)
    except re.error:
        return None


_SENTENCE_BOUNDARY_BACK_RE = re.compile(
    r"\n\n|[.!?]\s+|(?<=[.!?:])\s*\n|\n(?=\s*(?:[-•*+▪▫▸►]|\d+[\.\)])\s+)"
    r"|(?<=[A-Za-z]{2})[.!?](?=[A-Z][a-z]{2})|(?<=\))[.!?](?=[A-Z][a-z]{2})"
    r"|(?<=[A-Za-z]{2})[.!?](?=\d+\+?\s+(?:years?|yrs?|months?|năm))"
)
_SENTENCE_BOUNDARY_FWD_RE = re.compile(
    r"\n\n|[.!?](?:\s|\Z)|(?<=[.!?:])\s*\n|\n(?=\s*(?:[-•*+▪▫▸►]|\d+[\.\)])\s+)"
    r"|(?<=[A-Za-z]{2})[.!?](?=[A-Z][a-z]{2})|(?<=\))[.!?](?=[A-Z][a-z]{2})"
    r"|(?<=[A-Za-z]{2})[.!?](?=\d+\+?\s+(?:years?|yrs?|months?|năm))"
)


def _derive_sentence_bounds(
    text: str,
    m_start: int,
    m_end: int,
    max_window: int = 300,
    min_bound: int = 0,
    max_bound: Optional[int] = None,
) -> Tuple[int, int]:
    """
    Derives sentence boundary offsets [start, end] around a mention span.
    Always picks the nearest boundary among paragraph breaks, bullet line breaks,
    and sentence terminators while keeping PDF soft-wrapped lines intact and
    respecting optional section [min_bound, max_bound] clamps.
    """
    doc_len = len(text)
    lower_bound = max(0, min(min_bound, m_start))
    upper_bound = doc_len if max_bound is None else min(doc_len, max(max_bound, m_end))

    # 1. Look back for nearest sentence/bullet/paragraph start
    back_limit = max(lower_bound, m_start - max_window)
    pre_window = text[back_limit:m_start]

    sent_start = back_limit
    back_matches = list(_SENTENCE_BOUNDARY_BACK_RE.finditer(pre_window))
    if back_matches:
        sent_start = max(sent_start, back_limit + back_matches[-1].end())

    # 2. Look forward for nearest sentence/bullet/paragraph end
    fwd_limit = min(upper_bound, m_end + max_window)
    post_window = text[m_end:fwd_limit]

    sent_end = fwd_limit
    fwd_match = _SENTENCE_BOUNDARY_FWD_RE.search(post_window)
    if fwd_match:
        match_text = fwd_match.group(0)
        # Keep trailing terminal punctuation (.!?) inside the sentence, exclude newline/bullet break
        if match_text.startswith("\n"):
            sent_end = min(sent_end, m_end + fwd_match.start())
        else:
            sent_end = min(sent_end, m_end + fwd_match.end())

    # Trim leading/trailing whitespace around the span
    while sent_start < m_start and text[sent_start].isspace():
        sent_start += 1
    while sent_end > m_end and text[sent_end - 1].isspace():
        sent_end -= 1

    # Guarantee validity
    sent_start = max(lower_bound, min(sent_start, m_start))
    sent_end = min(upper_bound, max(sent_end, m_end))

    return sent_start, sent_end


class SpanFirstLocator:
    """
    Deterministic span-first mention locator.
    Resolves mentions directly against document text with strict precision and controlled fallbacks.
    """

    def __init__(self, doc_type: str = "CV"):
        self.doc_type = doc_type

    def locate_mention(
        self,
        document_text: str,
        mention: str,
        chunk_offset_start: int = 0,
        section_spans: Optional[List[SectionSpan]] = None,
        return_all_matches: bool = True,
    ) -> List[GroundedMention]:
        """
        Locate all valid occurrences of mention in document_text.
        If return_all_matches is True, returns an evidence instance for each occurrence.
        """
        if not document_text or not mention:
            return [
                GroundedMention(
                    surface_form=mention or "",
                    sentence="",
                    start=None,
                    end=None,
                    mention_start=None,
                    mention_end=None,
                    section=None,
                    offset_resolved=False,
                    verbatim_ok=False,
                    match_strategy="ungrounded",
                )
            ]

        if section_spans is None:
            section_spans = find_section_spans(document_text, self.doc_type)

        clean_mention = mention.strip()
        matched_spans: List[Tuple[int, int]] = []
        strategy_used = "ungrounded"

        # Strategy 1: Exact case-sensitive with word boundary
        wb_pat = _build_word_boundary_pattern(clean_mention, case_sensitive=True)
        if wb_pat:
            matched_spans = [m.span() for m in wb_pat.finditer(document_text)]
            if matched_spans:
                strategy_used = "exact_word_boundary"

        # Strategy 2: Exact case-sensitive substring (fallback if punctuation/symbol in mention)
        if not matched_spans:
            sub_idx = 0
            while True:
                found = document_text.find(clean_mention, sub_idx)
                if found == -1:
                    break
                matched_spans.append((found, found + len(clean_mention)))
                sub_idx = found + max(1, len(clean_mention))
            if matched_spans:
                strategy_used = "exact_substring"

        # Strategy 3: Case-insensitive with word boundary
        if not matched_spans:
            wb_pat_ci = _build_word_boundary_pattern(clean_mention, case_sensitive=False)
            if wb_pat_ci:
                matched_spans = [m.span() for m in wb_pat_ci.finditer(document_text)]
                if matched_spans:
                    strategy_used = "casefold_word_boundary"

        # Strategy 4: Flexible whitespace pattern
        if not matched_spans:
            ws_pat = _build_whitespace_pattern(clean_mention, case_sensitive=False)
            if ws_pat:
                matched_spans = [m.span() for m in ws_pat.finditer(document_text)]
                if matched_spans:
                    strategy_used = "whitespace_normalized"

        # Strategy 5: Unicode NFKC normalization fallback
        if not matched_spans:
            norm_doc = unicodedata.normalize("NFKC", document_text)
            norm_mention = unicodedata.normalize("NFKC", clean_mention)
            if norm_mention in norm_doc:
                pos = norm_doc.find(norm_mention)
                if pos != -1 and pos + len(norm_mention) <= len(document_text):
                    matched_spans = [(pos, pos + len(norm_mention))]
                    strategy_used = "unicode_nfkc_normalized"

        # If completely ungrounded
        if not matched_spans:
            return [
                GroundedMention(
                    surface_form=clean_mention,
                    sentence="",
                    start=None,
                    end=None,
                    mention_start=None,
                    mention_end=None,
                    section=None,
                    offset_resolved=False,
                    verbatim_ok=False,
                    match_strategy="ungrounded",
                    is_ambiguous=False,
                    ambiguous_count=0,
                )
            ]

        # Process grounded spans
        is_ambiguous = len(matched_spans) > 1
        ambiguous_count = len(matched_spans)

        grounded_results: List[GroundedMention] = []
        target_spans = matched_spans if return_all_matches else [matched_spans[0]]

        for local_m_start, local_m_end in target_spans:
            exact_surface = document_text[local_m_start:local_m_end]

            # Section lookup
            matched_section = "header"
            matched_section_span: Optional[SectionSpan] = None
            for span in section_spans:
                if span.start <= local_m_start < span.end:
                    matched_section = span.name
                    matched_section_span = span
                    break

            # Clamp sentence window to the active section body (excluding heading lines),
            # and keep structured header metadata lines isolated to a single line.
            min_bound = 0
            max_bound = len(document_text)
            if matched_section_span is not None:
                min_bound = matched_section_span.start
                max_bound = matched_section_span.end
                if matched_section_span.heading_text:
                    heading_nl = document_text.find(
                        "\n", matched_section_span.start, matched_section_span.end
                    )
                    if heading_nl != -1 and local_m_start > heading_nl:
                        min_bound = heading_nl + 1
                elif matched_section_span.name == "header" and len(section_spans) > 1:
                    prev_nl = document_text.rfind("\n", matched_section_span.start, local_m_start)
                    if prev_nl != -1:
                        min_bound = prev_nl + 1
                    next_nl = document_text.find("\n", local_m_end, matched_section_span.end)
                    if next_nl != -1:
                        max_bound = next_nl

            # Derive sentence window
            local_s_start, local_s_end = _derive_sentence_bounds(
                document_text,
                local_m_start,
                local_m_end,
                min_bound=min_bound,
                max_bound=max_bound,
            )
            sentence_text = document_text[local_s_start:local_s_end].strip()

            # Global offsets
            global_m_start = chunk_offset_start + local_m_start
            global_m_end = chunk_offset_start + local_m_end
            global_s_start = chunk_offset_start + local_s_start
            global_s_end = chunk_offset_start + local_s_end

            # Verbatim check: exact match against original document
            verbatim_ok = (exact_surface.strip().lower() == clean_mention.lower()) or (
                unicodedata.normalize("NFKC", exact_surface).strip().lower()
                == unicodedata.normalize("NFKC", clean_mention).strip().lower()
            )

            grounded_results.append(
                GroundedMention(
                    surface_form=exact_surface,
                    sentence=sentence_text,
                    start=global_s_start,
                    end=global_s_end,
                    mention_start=global_m_start,
                    mention_end=global_m_end,
                    section=matched_section,
                    offset_resolved=True,
                    verbatim_ok=verbatim_ok,
                    match_strategy=strategy_used,
                    is_ambiguous=is_ambiguous,
                    ambiguous_count=ambiguous_count,
                )
            )

        return grounded_results
