"""Deterministic guards shared by live and previously prepared clarifications."""
import re

from .models import Criterion, PreparedClarification, Question, Turn

_ANSWER_TERMS = re.compile(
    r"`([A-Za-z][\w.#-]*)`"
    r"|(?<!\w)([A-Z][a-z0-9]+(?:[ \t]+(?:[a-z]{2,4} )?[A-Z][a-z0-9]+)+"
    r"|[A-Z]{2,}[A-Z0-9]*|[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)+)(?!\w)"
)


def contains_term(text: str, term: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", " ".join(text.split()).casefold()) is not None


def protected_answer_terms(criterion: Criterion, visible_context: str) -> list[str]:
    rubric = "\n".join((criterion.expected_evidence, criterion.at_target, criterion.above_target))
    terms = set()
    for quoted, plain in _ANSWER_TERMS.findall(rubric):
        words = (quoted or plain).split()
        terms.add(" ".join(words).casefold())
        if len(words) > 1:
            # Naming just "Retry" already cues "Retry with Backoff" when neither was in the task.
            terms.update(word.casefold() for word in words if word[0].isupper())
    return sorted(term for term in terms if not contains_term(visible_context, term))


def clarification_question(turn: Turn, probe: PreparedClarification) -> Question:
    return Question(text=probe.question, mode=turn.mode, depth=turn.question_depth,
                    criterion_ids=turn.question.criterion_ids, evidence_scope=turn.question.evidence_scope)
