from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer
from typing import List, Optional, Literal
from uuid import NAMESPACE_URL, uuid5
from matching_cv.app.eligibility.models import EligibilityReport
from .enums import SkillType, SemanticAlignment, SeniorityLevel, RichnessLabel

UNASSIGNED_JOB_ID = "UNASSIGNED"
MAX_PARTIAL_TRANSFER = 0.99

# --- Module 1 Inputs (SBERT + GNN Contracts) ---

class ExtractedCVSkill(BaseModel):
    skill_id: str
    skill_name: Optional[str] = None
    type: SkillType
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, exclude=True)
    evidence_spans: List[str]

class ExtractedJDSkill(BaseModel):
    skill_id: str
    skill_name: Optional[str] = None
    type: SkillType
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, exclude=True)
    evidence_spans: List[str]

class MatchResult(BaseModel):
    jd_skill_id: str
    w_j: float = Field(ge=0.0, le=1.0, description="Trọng số tầm quan trọng của kỹ năng trong JD (từ Module 1 JSI)")
    matched_cv_skill_id: str
    soft_match: float = Field(ge=0.0, le=1.0, description="Độ tương đồng ngữ nghĩa định hướng (từ Module 1 SBERT + DAG)")
    verified_equivalent: bool | None = Field(
        default=None, description="Module 1 đã xác minh hai kỹ năng tương đương"
    )

    @property
    def has_verified_equivalence(self) -> bool:
        if self.matched_cv_skill_id in ("", "none"):
            return False
        if self.verified_equivalent is not None:
            return self.verified_equivalent
        # Older payloads supplied canonical IDs but no verification field.
        return self.matched_cv_skill_id == self.jd_skill_id and self.soft_match > 0.0

# --- Step A Models (Resume Segmenter) ---

class JobBlock(BaseModel):
    job_id: str
    title: str
    seniority_level: SeniorityLevel
    start_date: Optional[str] = Field(default=None, description="ISO YYYY-MM")
    end_date: Optional[str] = Field(default=None, description="ISO YYYY-MM hoặc None nếu là công việc hiện tại")
    raw_text: str
    raw_start_date: Optional[str] = Field(default=None, description="Legacy optional field")
    raw_end_date: Optional[str] = Field(default=None, description="Legacy optional field")
    raw_quote: Optional[str] = Field(default=None, description="Legacy optional field")

    @classmethod
    def model_json_schema(cls, *args, **kwargs):
        schema = super().model_json_schema(*args, **kwargs)
        props = schema.get("properties", {})
        for legacy_key in ("raw_start_date", "raw_end_date", "raw_quote"):
            props.pop(legacy_key, None)
            if "required" in schema and legacy_key in schema["required"]:
                schema["required"].remove(legacy_key)
        return schema

class SpanMapping(BaseModel):
    span: str
    job_id: str = Field(description="ID của JobBlock tương ứng hoặc 'UNASSIGNED'")

class SegmenterOutput(BaseModel):
    job_blocks: List[JobBlock]
    span_mappings: List[SpanMapping]
    degraded: bool = Field(default=False, description="True nếu quá trình trích xuất bị lỗi/fallback")
    flags: List[str] = Field(default_factory=list, description="Cờ cảnh báo kiểm toán")

# --- Step B Models (JD Requirement Parser) ---

JDTaskCoverage = Literal["VERIFIED", "INCOMPLETE"]
JD_DUTIES_SKILL_ID = "jd-source-duties"
JD_DUTIES_SKILL_NAME = "Nhiệm vụ theo mô tả công việc"


class TaskCvFinding(BaseModel):
    kind: Literal["DEMONSTRATED", "LIMITATION"]
    statement: str = Field(min_length=1)
    cv_quote: str = Field(min_length=1)


class TaskEvidenceReview(BaseModel):
    status: Literal["SUPPORTED", "PARTIAL", "NEEDS_VERIFICATION", "UNAVAILABLE"]
    evidence: list[TaskCvFinding] = Field(default_factory=list)
    needs_verification: list[str] = Field(default_factory=list)


class JobTask(BaseModel):
    task_id: str = ""
    evidence_spans: List[str] = Field(default_factory=list)
    required_level: float = Field(ge=1.0, le=5.0)
    requirement_kind: Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"] = "UNSPECIFIED"
    level_basis: Literal["EXPLICIT", "INFERRED", "FALLBACK"] = "INFERRED"
    source_outcomes: List[str] = Field(default_factory=list)
    source_start: int | None = Field(default=None, ge=0)
    cv_review: TaskEvidenceReview | None = None

    @model_serializer(mode="wrap")
    def serialize_task(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if not self.source_outcomes:
            data.pop("source_outcomes", None)
        if self.source_start is None:
            data.pop("source_start", None)
        if self.cv_review is None:
            data.pop("cv_review", None)
        return data

    @property
    def evidence_text(self) -> str:
        return " ".join(span.strip() for span in self.evidence_spans if span.strip())

    def evidence_id(self, skill_id: str) -> str:
        return str(uuid5(NAMESPACE_URL, f"{skill_id}:{sorted(set(self.evidence_spans))}"))


class JDRequirement(BaseModel):
    jd_skill_id: str
    required_level: float = Field(ge=1.0, le=5.0, description="Độ sâu năng lực yêu cầu P_JD trên thang chuẩn hóa 1.0 - 5.0")
    reasoning: str
    tasks: List[JobTask] = Field(default_factory=list)
    jd_task_coverage: JDTaskCoverage | None = None

class JDParserOutput(BaseModel):
    requirements: List[JDRequirement]
    degraded: bool = Field(default=False, description="True nếu parser phải chạy ở chế độ fallback")
    flags: List[str] = Field(default_factory=list, description="Cờ cảnh báo kiểm toán")

# --- Step C Models (Proficiency Estimator) ---

class SpanRichness(BaseModel):
    span: str
    richness_label: RichnessLabel
    modifier_score: Optional[float] = Field(
        default=None,
        description="Trường tùy chọn tương thích ngược (không yêu cầu LLM sinh ra để tránh tính trùng trọng số)",
    )

    @classmethod
    def model_json_schema(cls, *args, **kwargs):
        schema = super().model_json_schema(*args, **kwargs)
        props = schema.get("properties", {})
        props.pop("modifier_score", None)
        if "required" in schema and "modifier_score" in schema["required"]:
            schema["required"].remove("modifier_score")
        return schema

class ProficiencyResult(BaseModel):
    skill_id: str
    proficiency: float = Field(ge=1.0, le=5.0, description="Điểm năng lực ước lượng của ứng viên P_CV")
    c_evidence: float = Field(default=0.0, ge=0.0, le=1.0, description="Tỷ lệ bằng chứng giàu ngữ cảnh thực tế (RICH_CONTEXT)")
    effective_months: float = Field(default=0.0, ge=0.0, description="Tổng số tháng kinh nghiệm hiệu dụng sau khi nhân trọng số")
    recency_flag: bool = Field(default=False, description="True nếu kỹ năng không được thực hành trong vòng 3 năm gần đây")
    degraded: bool = Field(default=False, description="Cờ cảnh báo tính toán bị suy giảm")
    flags: List[str] = Field(default_factory=list, description="Danh sách cờ chẩn đoán")

# --- Step D Models (Skill Gap Detector) ---

class SkillGapSummary(BaseModel):
    jd_skill_id: str
    jd_skill_name: Optional[str] = None
    matched_cv_skill_name: Optional[str] = None
    semantic_alignment: SemanticAlignment
    matched_cv_skill_id: Optional[str]
    priority: float = Field(ge=0.0, le=1.0, description="Mức độ ưu tiên (w_j * required_proficiency / 5 * gap_magnitude)")
    required_proficiency: float = Field(description="P_JD từ Bước B")
    cv_evidence_spans: List[str] = Field(default_factory=list, description="Các đoạn trích dẫn bằng chứng từ CV")
    context_job: Optional[str] = Field(default=None, description="Tóm tắt công việc, chức danh và mốc thời gian")
    importance_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    job_tasks: List[JobTask] = Field(default_factory=list)
    jd_task_coverage: JDTaskCoverage | None = None
    jd_evidence_spans: List[str] = Field(default_factory=list, description="Trích dẫn JD khi chưa có nhiệm vụ cụ thể")

    @model_serializer(mode="wrap")
    def serialize_skill(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if self.job_tasks or not self.jd_evidence_spans:
            data.pop("jd_evidence_spans", None)
        if self.jd_task_coverage is None:
            data.pop("jd_task_coverage", None)
        return data


class SkillGapResult(SkillGapSummary):
    """Internal pipeline result with proficiency/gap diagnostics."""

    is_substituted: bool = Field(description="True nếu kỹ năng được bù đắp bởi kỹ năng tương đương (PARTIAL)")
    gap_magnitude: float = Field(ge=0.0, le=1.0, description="Độ thiếu hụt năng lực chuẩn hóa trên độ rộng thang đo 4.0")
    candidate_proficiency: float = Field(description="P_CV từ Bước C")
    degraded: bool = False
    flags: List[str] = Field(default_factory=list)


class ScoreFactors(BaseModel):
    estimated: float
    similarity: float | None
    transfer: float
    gap: float
    coverage: float


class MatchingScoreEvidence(BaseModel):
    method: str
    weight_total: float
    weighted_coverage: float
    skills: dict[str, ScoreFactors]


class SourceCheck(BaseModel):
    topic: str
    jd_quote: str
    cv_quote: str | None = None
    status: Literal["CV_EVIDENCE", "TRANSFERABLE", "NEEDS_VERIFICATION"]


class SkillGapReportSummary(BaseModel):
    source_checks: list[SourceCheck] = Field(default_factory=list)
    eligibility: EligibilityReport | None = None

    cv_skills: List[ExtractedCVSkill] = Field(default_factory=list)
    matching_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Module 1 semantic & dependency GNN CV-JD match score (S_semantic) on a 0-1 scale",
    )
    degraded: bool = False
    scoring: MatchingScoreEvidence | None = None

    @model_serializer(mode="wrap")
    def serialize_report(self, handler: SerializerFunctionWrapHandler):
        data = handler(self)
        if not self.source_checks:
            data.pop("source_checks", None)
        if self.eligibility is None:
            data.pop("eligibility", None)
        if self.scoring is None:
            data.pop("scoring", None)
        return data
