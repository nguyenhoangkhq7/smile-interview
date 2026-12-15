"""Inference-only artifact contracts and loading for calibrated interview modules."""
import hashlib
import json
from pathlib import Path

from app.artifact_integrity import canonical_json_digest as _artifact_digest
from .dspy_modules import (
    BlueprintReviewerModule, BlueprintReviewSignature, BlueprintReviewEntry,
    CalibratedBlueprintModule, CalibratedJudgeModule, CalibratedJudgeSignature,
    CalibratedQuestionModule, CalibratedQuestionDraft, CalibratedTaskReviewerModule,
    CalibratedReview, DraftCalibratedVerbal, EvidenceAssessment, GenerateCalibratedQuestion,
    LockedTaskRubricSignature, ObjectiveBlueprintDraft, ReviewCalibratedTask,
    SkillRubricSignature, TaskReviewReading, VerbalDraft,
)

DEFAULT_COMPILED_DIR = Path(__file__).resolve().parent.parent / "compiled_modules"
ARTIFACT_VERSION = "calibrated-v1-dspy-1"
BLUEPRINT_FILE = "calibrated_blueprint.json"
BLUEPRINT_REVIEW_FILE = "blueprint_reviewer.json"
QUESTION_FILE = "calibrated_question.json"
TASK_REVIEW_FILE = "task_reviewer.json"
JUDGE_FILE = "calibrated_judge.json"


def contract_fingerprint() -> str:
    """SHA-256 over all 5 Calibrated V1 module signatures and Pydantic schemas."""
    contract = {
        "locked_task_rubric": [LockedTaskRubricSignature.instructions, ObjectiveBlueprintDraft.model_json_schema()],
        "skill_rubric": SkillRubricSignature.instructions,
        "blueprint_review": [BlueprintReviewSignature.instructions, BlueprintReviewEntry.model_json_schema()],
        "calibrated_verbal": [DraftCalibratedVerbal.instructions, VerbalDraft.model_json_schema()],
        "calibrated_question": [GenerateCalibratedQuestion.instructions, CalibratedQuestionDraft.model_json_schema()],
        "task_reviewer": [
            ReviewCalibratedTask.instructions,
            TaskReviewReading.model_json_schema(),
            CalibratedReview.model_json_schema(),
        ],
        "calibrated_judge": [CalibratedJudgeSignature.instructions, EvidenceAssessment.model_json_schema()],
    }
    return hashlib.sha256(json.dumps(contract, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _new_modules() -> tuple[
    CalibratedBlueprintModule,
    BlueprintReviewerModule,
    CalibratedQuestionModule,
    CalibratedTaskReviewerModule,
    CalibratedJudgeModule,
]:
    return (
        CalibratedBlueprintModule(),
        BlueprintReviewerModule(),
        CalibratedQuestionModule(),
        CalibratedTaskReviewerModule(),
        CalibratedJudgeModule(),
    )


def load_all_compiled_modules(
    directory: str | Path,
) -> tuple[
    CalibratedBlueprintModule,
    BlueprintReviewerModule,
    CalibratedQuestionModule,
    CalibratedTaskReviewerModule,
    CalibratedJudgeModule,
]:
    """Load all 5 Calibrated V1 DSPy modules after verifying contract fingerprint & SHA-256 digests."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("version") != ARTIFACT_VERSION
        or manifest.get("contract_fingerprint") != contract_fingerprint()
        or manifest.get("digest_format") != "canonical-json-sha256"
    ):
        raise ValueError("Incompatible compiled artifacts; recompile for current Calibrated V1 contracts")
    modules = _new_modules()
    filenames = (BLUEPRINT_FILE, BLUEPRINT_REVIEW_FILE, QUESTION_FILE, TASK_REVIEW_FILE, JUDGE_FILE)
    files = manifest.get("files", {})
    for mod, filename in zip(modules, filenames):
        path = directory / filename
        if not path.exists() or _artifact_digest(path) != files.get(filename):
            raise ValueError(f"Compiled artifact checksum mismatch for {filename}")
        mod.load(str(path))
    return modules
