"""Practice data contracts and deterministic exercise builders."""
import random
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
ChoiceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Passage = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1800)]
Kind = Literal["LOG", "METRIC", "GUIDED"]


class QuizSuggestRequest(BaseModel):
    skill: Label
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class QuizData(BaseModel):
    question: Passage
    choices: list[ChoiceText] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: Passage

    @model_validator(mode="after")
    def validate_unique_choices(self):
        unique(self.choices)
        return self


class CriterionContext(BaseModel):
    description: Passage
    goal: Passage | None = None
    depth: int | None = Field(default=None, ge=1, le=4)
    feedback: list[Annotated[str, StringConstraints(min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=3
    )


class Generate(BaseModel):
    skill: Label
    kind: Kind
    objective: Passage
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1800)]
    focus: str = Field(default="", max_length=1000)
    criterion: CriterionContext | None = None

    @model_validator(mode="after")
    def validate_source(self):
        if self.criterion is not None:
            if self.kind != "GUIDED":
                raise ValueError("Criterion exercises require the guided format")
        elif not self.source:
            raise ValueError("A JD excerpt is required for exercises without a criterion")
        return self


class LogData(BaseModel):
    steps: list[Label] = Field(min_length=3, max_length=5)
    failed_index: int = Field(ge=0)
    error: Label


class MetricRow(BaseModel):
    name: Label
    quality: int = Field(ge=0, le=100)
    latency: int = Field(ge=1, le=10000)


class MetricData(BaseModel):
    rows: list[MetricRow] = Field(min_length=3, max_length=6)
    limit_ms: int = Field(ge=1, le=10000)


class GuidedData(BaseModel):
    scenario: Passage
    instructions: Passage
    checklist: list[Label] = Field(min_length=2, max_length=5)


def unique(labels):
    if len({s.casefold() for s in labels}) != len(labels):
        raise ValueError("Duplicate choices")


def question(prompt, choices, answer, explanation):
    choices = list(choices)
    unique(choices)
    random.SystemRandom().shuffle(choices)
    return dict(prompt=prompt, choices=choices, correct=choices.index(answer), explanation=explanation)


def log_exercise(raw):
    data = LogData.model_validate(raw)
    unique(data.steps)
    i = data.failed_index
    if i >= len(data.steps) - 1:
        raise ValueError("Need a downstream step")
    if any(any(c in value for c in "\r\n|") for value in [*data.steps, data.error]):
        raise ValueError("Multiline log value")
    def line(n, step):
        state = "OK" if n < i else f"FAILED · {data.error}" if n == i else "SKIPPED · phụ thuộc chưa hoàn thành"
        return f"L{n+1} | {step} | {state}"
    lines = [line(n, s) for n, s in enumerate(data.steps)]
    proof = f"L{i+1}"
    return "\n".join(lines), [
        question("Bước nào trực tiếp gặp lỗi?", data.steps, data.steps[i], lines[i]),
        question("Dòng nào ghi nhận nguyên nhân trực tiếp?", [f"L{n+1}" for n in range(len(lines))], proof, lines[i]),
    ]


def metric_exercise(raw):
    data = MetricData.model_validate(raw)
    names = [r.name for r in data.rows]
    unique(names)
    if any(any(c in s for c in "\r\n|") for s in names):
        raise ValueError("Invalid row label")
    eligible = sorted((r for r in data.rows if r.latency <= data.limit_ms), key=lambda r: -r.quality)
    if not eligible or len(eligible) == len(names) or (len(eligible)>1 and eligible[0].quality == eligible[1].quality):
        raise ValueError("Ambiguous or ineffective threshold")
    best = eligible[0]
    evidence = "\n".join(["Phương án | Điểm chất lượng /100 | Độ trễ (ms)"] +
                         [f"{r.name} | {r.quality} | {r.latency}" for r in data.rows])
    prompt = f"Chọn phương án có điểm chất lượng cao nhất với độ trễ tối đa {data.limit_ms} ms."
    return evidence, [question(prompt, names, best.name, f"{best.name}: đạt {best.quality}/100 điểm với độ trễ {best.latency} ms.")]
