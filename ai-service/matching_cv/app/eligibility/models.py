"""Structured extraction and public report contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

Operator = Literal[">", ">=", "=", "<=", "<"]
Priority = Literal["required", "preferred", "unspecified"]
Enrollment = Literal["enrolled", "graduated"]
Decision = Literal["met", "not_met", "insufficient_evidence"]
Number = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Months = Annotated[int, Field(ge=0)]
YearMonth = Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    quote: str = Field(min_length=1)


class Condition(Source):
    priority: Priority


class Education(Condition):
    type: Literal["education"]
    school: str | None = None
    status: Enrollment | None = None
    degree: str | None = None


class GPA(Condition):
    type: Literal["gpa"]
    operator: Operator | None = None
    value: Number | None = None
    scale: Number | None = None


class Experience(Condition):
    type: Literal["experience"]
    domain: str | None = None
    operator: Operator | None = None
    months: Months | None = None
    # Every group is required. Alternatives within a group are interchangeable.
    technology_groups: list[list[str]] = Field(default_factory=list)


AcademicStage = Literal["final_year", "recent_graduate", "enrolled", "graduated"]
LanguageTest = Literal["IELTS", "TOEIC", "JLPT", "CEFR"]


class AcademicStatus(Condition):
    type: Literal["academic_status"]
    status: AcademicStage


class Certification(Condition):
    type: Literal["certification"]
    name: str = Field(min_length=1)


class Language(Condition):
    type: Literal["language"]
    exam: LanguageTest
    operator: Operator
    level: str = Field(min_length=1)


class Manual(Condition):
    type: Literal["manual"]


class Group(Condition):
    type: Literal["group"]
    logic: Literal["AND", "OR"]
    children: list["Requirement"] = Field(min_length=2)


Requirement = Annotated[
    Education | GPA | Experience | AcademicStatus | Certification | Language | Manual | Group,
    Field(discriminator="type"),
]
Group.model_rebuild()


class Requirements(BaseModel):
    conditions: list[Requirement]
    _partial: bool = PrivateAttr(default=False)


class Observation(Source):
    condition_id: str


class Study(Observation):
    type: Literal["education"]
    school: str | None = None
    status: Enrollment | None = None
    degree: str | None = None
    # Only an explicit, exhaustive statement can rule out unlisted studies.
    exclusive: bool = False


class Grade(Observation):
    type: Literal["gpa"]
    value: Number | None = None
    scale: Number | None = None


class Period(Observation):
    type: Literal["experience"]
    relevance: Literal["confirmed", "unknown", "unrelated"]
    scope: Literal["role", "explicit_domain_total"]
    months: Months | None = None
    after_quote: str | None = None
    start: YearMonth | None = None
    end: YearMonth | None = None


class AcademicRecord(Observation):
    type: Literal["academic_status"]
    status: AcademicStage
    # Only when this is explicitly the candidate's only relevant program.
    exclusive: bool = False


class Credential(Observation):
    type: Literal["certification"]
    name: str = Field(min_length=1)
    status: Literal["held", "absent", "pending"]


class LanguageScore(Observation):
    type: Literal["language"]
    exam: LanguageTest
    level: str = Field(min_length=1)


Evidence = Annotated[
    Study | Grade | Period | AcademicRecord | Credential | LanguageScore, Field(discriminator="type"),
]


class Observations(BaseModel):
    records: list[Evidence]
    _invalid_ids: set[str] = PrivateAttr(default_factory=set)


class ConditionResult(BaseModel):
    condition_id: str
    type: Literal["education", "gpa", "experience", "manual", "academic_status",
                  "certification", "language", "group"]
    priority: Priority
    jd_quote: str
    cv_quotes: list[str]
    status: Decision
    reason: str


class EligibilityReport(BaseModel):
    state: Literal["complete", "partial", "unavailable"]
    results: list[ConditionResult] = Field(default_factory=list)
