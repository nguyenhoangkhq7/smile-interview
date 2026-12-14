"""Evaluate compound criteria via leaf evidence and keep the public report flat."""
from collections.abc import Iterator
import re

from .models import ConditionResult, Decision, Evidence, Group, Requirement
from .rules import evaluate, unknown

_LABELS = {"met": "Đạt", "not_met": "Không đạt", "insufficient_evidence": "Chưa đủ thông tin"}


def leaves(key: str, condition: Requirement) -> Iterator[tuple[str, Requirement]]:
    if isinstance(condition, Group):
        for i, child in enumerate(condition.children, 1):
            yield from leaves(f"{key}.{i}", child)
    else:
        yield key, condition


def valid_connector(condition: Group) -> bool:
    """Require explicit logic outside the child spans, including for nested groups."""
    rest = " ".join(condition.quote.split())
    for child in sorted(condition.children, key=lambda c: len(c.quote), reverse=True):
        quote = " ".join(child.quote.split())
        if quote not in rest:
            return False
        rest = rest.replace(quote, " ", 1)
    has_and = bool(re.search(r"\b(?:and|và|đồng thời|cũng như)\b|&", rest, re.I))
    has_or = bool(re.search(r"\b(?:or|hoặc|hay)\b|/", rest, re.I))
    return has_and != has_or and has_and == (condition.logic == "AND")


def combine(logic: str, decisions: list[Decision]) -> Decision:
    decisive, unanimous = ("not_met", "met") if logic == "AND" else ("met", "not_met")
    if decisive in decisions:
        return decisive
    if decisions and all(d == unanimous for d in decisions):
        return unanimous
    return "insufficient_evidence"


def _group_result(condition: Group, parts: list[ConditionResult]):
    status = combine(condition.logic, [part.status for part in parts])
    heading = "Cần đáp ứng tất cả các điều kiện" if condition.logic == "AND" else "Cần đáp ứng ít nhất một điều kiện"
    reasons = [heading]
    for part in parts:
        detail = part.reason.replace("\n", "\n    ")
        reasons.append(f"• {part.jd_quote} — {_LABELS[part.status]}. {detail}")
    quotes = list(dict.fromkeys(q for part in parts for q in part.cv_quotes))
    return status, "\n".join(reasons), quotes


class Assessment:
    def __init__(self, records: dict[str, list[Evidence]], invalid: set[str], cv_text: str):
        self.invalid = invalid
        source = " ".join(cv_text.split())
        self.records = {key: sorted(items, key=lambda r: source.index(" ".join(r.quote.split())))
                        for key, items in records.items()}

    def result(self, key: str, condition: Requirement) -> ConditionResult:
        if isinstance(condition, Group):
            parts = [self.result(f"{key}.{i}", child) for i, child in enumerate(condition.children, 1)]
            status, reason, quotes = _group_result(condition, parts)
        else:
            evidence = self.records[key]
            status, reason = (unknown("Chưa xác minh được dữ liệu trích xuất từ CV.") if key in self.invalid
                              else evaluate(condition, evidence))
            quotes = list(dict.fromkeys(r.quote for r in evidence))
        return ConditionResult(
            condition_id=key, type=condition.type, priority=condition.priority, jd_quote=condition.quote,
            cv_quotes=quotes, status=status, reason=reason,
        )
