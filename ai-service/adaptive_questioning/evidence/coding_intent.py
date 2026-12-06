"""Recognize an explicit code deliverable in a JD task and its own source quotes."""
import re

from .models import Criterion, GroundedRequirement


# Match an authoring action and its object together. A language, a cloud product,
# or an isolated verb such as "implement" is insufficient evidence.
_AUTHOR = (r"(?:writ(?:e|ing)(?:\s+and\s+optimi[sz](?:e|ing))?|implement(?:ing)?|develop(?:ing)?|"
           r"build(?:ing)?|creat(?:e|ing)|author(?:ing)?)")
_LANGUAGE = r"(?:python|java|javascript|typescript|go|golang|sql|bash|powershell|c\+\+|c#|ruby|rust|scala|kotlin|php)"
_QUALIFIER = (
    r"(?:an?|the|new|custom|reusable|maintainable|automated|automation|unit|integration|sorting|web|mobile|"
    r"native|ios|android|backend|rest(?:ful)?|"
    rf"{_LANGUAGE}|(?-i:[A-Z][\w+#-]*)|shell|boto3|terraform|etl|data processing|database|cloud|serverless|cache|cli|provisioning)"
)
_ARTIFACT = (
    r"(?:code|software|scripts?|functions?|programs?|algorithms?|queries|query|endpoints?|apis?|"
    r"modules?|helpers?|utilit(?:y|ies)|librar(?:y|ies)|microservices?|applications?|unit tests?|integration tests?)"
)
CODING_PATTERN = (
    rf"\b{_AUTHOR}\s+(?:{_QUALIFIER}\s+){{0,5}}{_ARTIFACT}\b"
    r"(?!\s+(?:reviews?|docs?|documentation|specifications?|guides?|reports?|of conduct|pipelines?|polic(?:y|ies)|"
    r"deployment|configuration|templates?|management|training|access controls?)\b)"
    rf"|\bimplement(?:ing)?\s+[\w -]{{1,55}}?\s+(?:using|in)\s+{_LANGUAGE}(?!\w)"
    rf"|\b(?:code|coding|program|programming)\s+in\s+{_LANGUAGE}(?!\w)"
    r"|\bcài đặt\s+(?:(?:một|các)\s+)?(?:thuật toán|hàm)\b"
    r"|\b(?:viết(?:\s+và\s+tối ưu)?|lập trình|xây dựng|phát triển)\s+(?:(?:một|các|đoạn)\s+){0,2}"
    r"(?:mã nguồn|code|script|tập lệnh|(?:câu )?lệnh SQL|hàm|thuật toán|truy vấn|ứng dụng|"
    r"chương trình(?!\s+(?:đào tạo|tiếp thị))|api|endpoint|thư viện|module)\b"
    r"|\bviết mã\b(?!\s+(?:định danh|số|vùng|hàng|sản phẩm))"
    rf"|\blập trình\s+(?:(?:bằng|với)\s+)?{_LANGUAGE}(?!\w)"
    rf"|\bbài\s+(?:coding\s+{_LANGUAGE}|SQL\s+trên\s+dữ liệu)\b"
)
_CODE = re.compile(CODING_PATTERN, re.IGNORECASE)
_NON_AUTHORING = re.compile(
    r"\b(?:not|never|without|no|explain|describe|document|review|teach|learn how|"
    r"không|mô tả|giải thích|đánh giá|hướng dẫn)\b", re.IGNORECASE,
)
_COMMAND = re.compile(r"\b(?:viết (?:các )?(?:câu )?lệnh|write (?:the |an? )?(?:cli )?commands?)\b", re.I)
_NON_CODING_CRITERION = re.compile(
    r"^(?:explain|describe|select|choose|configure|operate|deploy|diagnose|"
    r"giải thích|mô tả|lựa chọn|chọn|cấu hình|vận hành|triển khai hạ tầng|chẩn đoán)\b", re.I,
)


def requests_code(text: str) -> bool:
    for clause in re.split(r"[;!?\n]|\.(?=\s|$)|\s+(?:and then|but|nhưng|sau đó)\s+", text, flags=re.IGNORECASE):
        for match in _CODE.finditer(clause):
            if (not _NON_AUTHORING.search(clause[:match.start()])
                    and not re.match(r"\s+(?:(?:is|are)\s+)?(?:not required|optional|không bắt buộc)\b",
                                     clause[match.end():], re.I)):
                return True
    return False


def requires_authored_response(text: str) -> bool:
    """Prior authoring experience permits a coding probe or a walkthrough of the work."""
    clauses = re.split(r"(?<=[.!?;])\s+|\n+", text.strip())
    return any(requests_code(clause) and not re.match(
        r"^(?:(?:có |đã có )?kinh nghiệm\b|(?:prior |hands-on )?experience\b)", clause, re.I
    ) for clause in clauses)


def coding_task(requirement: GroundedRequirement) -> bool:
    skill_words = re.split(r"[-_\s]+", requirement["skill_id"].strip())
    skill_pattern = re.compile(r"(?<!\w)" + r"[-_\s]+".join(map(re.escape, skill_words)) + r"(?!\w)", re.I)

    def grounded_in(text: str, *, require_name: bool = False) -> bool:
        # An excerpt can list several independent duties, e.g. operating EC2 and writing SQL.
        # When it names this skill, use the duty that actually mentions it.
        duties = re.split(r"[,;.!?\n]|\s+(?:and|but|và|nhưng)\s+(?=(?:write|implement|develop|build|"
                          r"configure|manage|viết|cấu hình|quản lý|phát triển|xây dựng)\b)", text, flags=re.I)
        named = [duty for duty in duties if skill_pattern.search(duty)]
        return any(requests_code(duty) for duty in (named if named or require_name else duties))

    if not requirement["has_task"]:
        # Older profiles sometimes store the actual task only in skill-scoped JD quotes.
        return any(grounded_in(span, require_name=True) for span in requirement["jd_evidence_spans"])
    return grounded_in(requirement["description"]) and any(grounded_in(span) for span in requirement["jd_evidence_spans"])


def operational_criteria(criteria: list[Criterion]) -> set[int]:
    """Separate operational work from an explicitly authored deliverable in a mixed rubric."""
    if len(criteria) < 2 or not any(requests_code(c.description) for c in criteria):
        return set()
    return {i for i, c in enumerate(criteria)
            if _NON_CODING_CRITERION.search(c.description.strip()) and not requests_code(c.description)}


def adapt_coding_rubric(criterion: Criterion) -> None:
    """A legacy CLI/SDK submission should be assessable as an operational walkthrough."""
    def demands_submission(text: str) -> bool:
        return requests_code(text) or bool(_COMMAND.search(text))

    if not any(map(demands_submission, (criterion.description, criterion.expected_evidence, criterion.at_target))):
        return
    if demands_submission(criterion.description):
        # Keep the concrete outcome in e.g. "Viết script ... để kiểm tra quyền truy cập".
        parts = re.split(r"\s+(?:để|in order to|to)\s+", criterion.description, maxsplit=1, flags=re.I)
        outcome = parts[1] if len(parts) == 2 and len(parts[1]) >= 3 else criterion.description
        criterion.description = f"Giải thích cách thực hiện nhiệm vụ sau: {outcome}"
    if demands_submission(criterion.expected_evidence):
        purpose = re.split(r"\s+(?:để|in order to|to)\s+", criterion.expected_evidence, maxsplit=1, flags=re.I)
        behavior = purpose[-1] if len(purpose) == 2 else re.sub(
            r"^(?:viết|write)\s+(?:(?:đoạn|một|the|a)\s+)?(?:mã nguồn|code|script)\s+",
            "", criterion.expected_evidence, flags=re.I,
        )
        if not behavior.strip() or demands_submission(behavior):
            behavior = criterion.description
        criterion.expected_evidence = f"Giải thích cách thực hiện: {behavior}"
    criterion.below_target = "Chọn sai thao tác hoặc không xác định được kết quả cần đạt."
    if demands_submission(criterion.at_target):
        criterion.at_target = criterion.expected_evidence
    else:
        criterion.at_target = f"Giải thích các bước để đạt kết quả: {criterion.at_target}"
    if demands_submission(criterion.above_target):
        criterion.above_target = "Giải thích cách xử lý một ràng buộc hoặc sai sót cụ thể của tình huống."
