"""Run and score blueprint generation on normalized requirements from public JDs."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from adaptive_questioning.evidence import telemetry
from adaptive_questioning.evidence.models import (
    Blueprint, BlueprintRequest, BlueprintReview, InterviewOpening, InterviewSkill, Mode,
)
from adaptive_questioning.evidence.policy_config import configured_policy
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from adaptive_questioning.optimization.benchmark_module3 import SessionTelemetryCapture
from adaptive_questioning.optimization.compiler import DEFAULT_COMPILED_DIR


CORPUS = Path(__file__).with_name("blueprint_public_jds.json")
DIMENSIONS = ("coverage", "grounding", "observable", "fit", "anchors")
logger = logging.getLogger(__name__)


class PublicJDProvider(DSPyAssessmentProvider):
    def review_blueprint(self, context: str, requirements: tuple[str, ...]) -> BlueprintReview:
        feedback = super().review_blueprint(context, requirements)
        if feedback.rubric_corrections or feedback.minimum_corrections:
            logger.info("%s rejected rubric: %s", telemetry.session_id.get(), feedback.model_dump())
        return feedback


class Requirement(BaseModel):
    id: str
    skill: str
    task: str
    jd_quotes: list[str] = Field(default_factory=list)
    kind: Literal["REQUIRED", "OPTIONAL"] = "REQUIRED"
    depths: list[int] = Field(min_length=1)
    modes: list[Mode] = Field(min_length=1)
    outcomes: str

    @property
    def key(self) -> str:
        return f"{self.id}:main"

    @property
    def evidence(self) -> list[str]:
        return self.jd_quotes or [self.task]

    def interview_skill(self) -> InterviewSkill:
        return InterviewSkill(
            jd_skill_id=self.id, jd_skill_name=self.skill, required_proficiency=2,
            priority=0.8, importance_weight=0.8, jd_evidence_spans=self.evidence,
            job_tasks=[{"task_id": "main", "evidence_spans": self.evidence,
                        "required_level": 2, "requirement_kind": self.kind, "level_basis": "INFERRED"}],
        )


class Case(BaseModel):
    id: str
    split: Literal["main", "holdout"]
    company: str
    role: str
    source: str
    requirements: list[Requirement] = Field(min_length=1)


def load_cases(path: Path, split: str) -> list[Case]:
    cases = [Case.model_validate(row) for row in json.loads(path.read_text(encoding="utf-8"))]
    if len({case.id for case in cases}) != len(cases) or any(
        len({req.id for req in case.requirements}) != len(case.requirements) for case in cases
    ):
        raise ValueError("Duplicate case or requirement IDs")
    selected = [case for case in cases if split == "all" or split == case.split]
    if not selected:
        raise ValueError(f"No cases for split {split}")
    return selected


def score_structure(case: Case, blueprint: Blueprint) -> dict:
    objectives = {objective.requirement_id: objective for objective in blueprint.objectives}
    expected = {req.key for req in case.requirements}
    missing = sorted(expected - objectives.keys())
    extra = sorted(objectives.keys() - expected)
    duplicate = sorted(key for key, count in Counter(obj.requirement_id for obj in blueprint.objectives).items()
                       if count > 1)
    mismatches = {"source": [], "fit": {}}
    for req in case.requirements:
        objective = objectives.get(req.key)
        if objective is None:
            continue
        expected_claim = " ".join(quote.strip() for quote in req.evidence if quote.strip())
        if (objective.skill_id != req.id or objective.claim != expected_claim or objective.requirement_kind != req.kind
                or objective.jd_evidence_spans != req.evidence):
            mismatches["source"].append(req.key)
        modes = {mode.mode for mode in objective.suitable_modes}
        covered = {index for mode in objective.suitable_modes if mode.mode in req.modes
                   for index in (mode.criterion_indices or range(len(objective.criteria)))}
        essential = {index for index, criterion in enumerate(objective.criteria) if criterion.essential}
        if objective.target_depth not in req.depths or not modes <= set(req.modes) or not essential <= covered:
            mismatches["fit"][req.key] = {
                "depth": objective.target_depth, "modes": sorted(mode.value for mode in modes),
                "uncovered_essential_indices": sorted(essential - covered),
            }
    return {"missing": missing, "extra": extra, "duplicate": duplicate, **mismatches}


def generate(case: Case, provider: DSPyAssessmentProvider, capture: SessionTelemetryCapture) -> dict:
    request = BlueprintRequest(skills=[req.interview_skill() for req in case.requirements],
                               opening=InterviewOpening(company=case.company, role_title=case.role))
    token = telemetry.session_id.set(case.id)
    row = {"case_id": case.id, "split": case.split, "interview_model": provider.lm.model}
    start = perf_counter()
    try:
        # A fresh workflow per case prevents preparation caching from masking repeatability.
        blueprint = EvidenceWorkflow(provider, policy=configured_policy()).build_blueprint(request)
    except Exception as error:
        row["error"] = {"type": type(error).__name__, "status": getattr(error, "status", None)}
    else:
        row["blueprint"] = blueprint.model_dump(mode="json")
        row["structure"] = score_structure(case, blueprint)
    finally:
        row["seconds"] = round(perf_counter() - start, 3)
        row["telemetry"], _ = capture.pop_session(case.id)
        telemetry.session_id.reset(token)
    return row


class SemanticAudit(BaseModel):
    grounding: bool
    observable: bool
    fit: bool
    anchors: bool
    rationale: str = Field(min_length=3)


def score(row: dict, audit: SemanticAudit | None) -> dict[str, bool | None]:
    if "error" in row:
        return dict.fromkeys(DIMENSIONS, False)
    structure = row["structure"]
    coverage = not any(structure[key] for key in ("missing", "extra", "duplicate"))
    return {
        "coverage": coverage,
        "grounding": (audit.grounding if audit else None) if not structure["source"] else False,
        "observable": audit.observable if audit else None,
        "fit": (audit.fit if audit else None) if not structure["fit"] else False,
        "anchors": audit.anchors if audit else None,
    }


def summarize(rows: list[dict], audits: dict[str, SemanticAudit]) -> dict:
    scores = {row["case_id"]: score(row, audits.get(row["case_id"])) for row in rows}
    successful_times = sorted(row["seconds"] for row in rows if "error" not in row)
    return {
        "cases": len(rows),
        "generated": len(successful_times),
        "passed_all": sum(all(values[key] is True for key in DIMENSIONS) for values in scores.values()),
        "passed_by_dimension": {key: sum(values[key] is True for values in scores.values()) for key in DIMENSIONS},
        "unreviewed_by_dimension": {key: sum(values[key] is None for values in scores.values()) for key in DIMENSIONS},
        "p50_seconds": median(successful_times) if successful_times else None,
        "p95_seconds": successful_times[ceil(0.95 * len(successful_times)) - 1] if successful_times else None,
        "rubrics_rejected": sum(int(event["fields"]["count"]) for row in rows for event in row["telemetry"]
                                if event["event"] == "blueprint.rubric_rejected"),
        "attempts_by_route": dict(Counter(
            f'{event["fields"]["route"]} {event["fields"]["model"]}'
            for row in rows for event in row["telemetry"] if event["event"] == "model.route"
        )),
        "scores": scores,
    }


def run(cases: list[Case], output: Path, workers: int) -> None:
    ai_dir = CORPUS.parents[2]
    load_dotenv(ai_dir / ".env")
    load_dotenv(ai_dir.parent / ".env")
    provider = PublicJDProvider(compiled_dir=str(DEFAULT_COMPILED_DIR))
    capture = SessionTelemetryCapture()
    telemetry.logger.setLevel(logging.INFO)
    telemetry.logger.addHandler(capture)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file, ThreadPoolExecutor(workers) as pool:
        for row in pool.map(lambda case: generate(case, provider, capture), cases):
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
            file.flush()
            print(row["case_id"], row.get("error") or row["structure"], row["seconds"], flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--output", type=Path, help="Write raw generation results as JSONL")
    actions.add_argument("--summarize", type=Path, help="Read raw generation results as JSONL")
    parser.add_argument("--cases", type=Path, default=CORPUS)
    parser.add_argument("--split", choices=("main", "holdout", "all"), default="all")
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--audit", type=Path, help="Manual semantic verdicts keyed by case ID")
    parser.add_argument("--require-pass", action="store_true", help="Exit with status 1 if any case fails")
    args = parser.parse_args()
    if args.output:
        if args.audit or args.require_pass:
            parser.error("--audit and --require-pass apply to --summarize")
        run(load_cases(args.cases, args.split), args.output, args.workers)
        return
    rows = [json.loads(line) for line in args.summarize.read_text(encoding="utf-8").splitlines() if line]
    cases = load_cases(args.cases, args.split)
    if Counter((row["case_id"], row["split"]) for row in rows) != Counter((case.id, case.split) for case in cases):
        parser.error("The run must contain every case in the selected split exactly once")
    audits = {key: SemanticAudit.model_validate(value) for key, value in
              json.loads(args.audit.read_text(encoding="utf-8")).items()} if args.audit else {}
    if audits.keys() - {row["case_id"] for row in rows}:
        parser.error("The audit contains unknown case IDs")
    summary = summarize(rows, audits)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.require_pass and summary["passed_all"] != summary["cases"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
