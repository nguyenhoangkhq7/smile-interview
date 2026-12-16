"""Keep generated explanations short, without changing quoted answers or code."""
import re

_INTERNAL = re.compile(r"\b(?:evidence_form|requirement_id|requires_actual_experience|response_excerpt|"
                       r"criterion_id|resolves_contradiction|unresolved_aspects)\b|"
                       r"(?:checks|observations)\s*[:=]\s*\[|</?think>", re.I)
MAX_REASON_CHARS = 1100


def public_reason(text: str, performance: str) -> str:
    if len(text) <= MAX_REASON_CHARS and not _INTERNAL.search(text):
        return text
    if performance in {"AT_TARGET", "ABOVE"}:
        return "Câu trả lời đáp ứng phần đã kiểm tra. Xem từng ý và trích dẫn đối chiếu."
    if performance == "BELOW":
        return "Có nội dung chưa đúng hoặc còn thiếu. Xem từng ý cần sửa trong phần đối chiếu."
    return "Chưa có đủ bằng chứng để kết luận. Cần kiểm chứng thêm tiêu chí này."

_LABELS = {
    "DEMONSTRATED_ABOVE_TARGET": "vượt yêu cầu", "DEMONSTRATED_AT_TARGET": "đạt yêu cầu",
    "DEMONSTRATED_BELOW_TARGET": "dưới yêu cầu", "NOT_DEMONSTRATED": "chưa thể hiện được",
    "INSUFFICIENT_EVIDENCE": "chưa đủ bằng chứng", "NEEDS_VERIFICATION": "cần kiểm chứng thêm",
    "AT_TARGET": "đạt yêu cầu", "BELOW": "dưới yêu cầu", "ABOVE": "vượt yêu cầu",
    "UNDETERMINED": "chưa thể kết luận", "NOT_ASSESSED": "chưa đánh giá",
    "blueprint": "kế hoạch phỏng vấn",
}
_STATUS = re.compile(r"\b(?:" + "|".join(_LABELS) + r")\b")


def coaching_text(text: str) -> str:
    if _INTERNAL.search(text):
        return "Xem các ý đã được đối chiếu trong phần nhận xét từng câu."
    return _STATUS.sub(lambda match: _LABELS[match.group()], text)
