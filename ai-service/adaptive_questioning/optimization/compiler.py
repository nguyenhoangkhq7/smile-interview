"""Offline LabeledFewShot seeding and online Bootstrap/RandomSearch/MIPROv2 compiler for all 5 Calibrated V1 modules."""
import argparse
import hashlib
import json
from pathlib import Path
from typing import Literal

import dspy

from adaptive_questioning.evidence.dspy_modules import (
    BlueprintReviewEntry,
    BlueprintReviewerModule,
    BlueprintReviewSignature,
    CalibratedBlueprintModule,
    CalibratedJudgeModule,
    CalibratedJudgeSignature,
    CalibratedQuestionDraft,
    CalibratedQuestionModule,
    CalibratedReview,
    CalibratedTaskReviewerModule,
    DraftCalibratedVerbal,
    EvidenceAssessment,
    GenerateCalibratedQuestion,
    LockedTaskRubricSignature,
    ObjectiveBlueprintDraft,
    RequestedAnswerCheck,
    ReviewCalibratedTask,
    SkillRubricSignature,
    TaskReviewReading,
    VerbalDraft,
    build_calibrated_question_payload,
    build_judge_inputs,
)
from adaptive_questioning.evidence.excerpts import evidence_passages
from adaptive_questioning.evidence.models import Judgment, Question
from adaptive_questioning.evidence.question_calibration import visible_task
from adaptive_questioning.evidence.requirements import visible_answer_request
from .dataset import get_gold_judge_examples, get_gold_question_examples
from .extended_dataset import (
    get_alignment_examples,
    get_blueprint_examples,
    get_blueprint_review_examples,
    get_extended_judge_examples,
    get_extended_question_examples,
)
from .metrics import (
    alignment_evaluation_metric,
    blueprint_evaluation_metric,
    blueprint_review_metric,
    judge_evaluation_metric,
    question_generation_metric,
)

DEFAULT_COMPILED_DIR = Path(__file__).resolve().parent.parent / "compiled_modules"
ARTIFACT_VERSION = "calibrated-v1-dspy-1"

BLUEPRINT_FILE = "calibrated_blueprint.json"
BLUEPRINT_REVIEW_FILE = "blueprint_reviewer.json"
QUESTION_FILE = "calibrated_question.json"
TASK_REVIEW_FILE = "task_reviewer.json"
JUDGE_FILE = "calibrated_judge.json"

CompileStrategy = Literal["labeled", "bootstrap", "random_search", "mipro"]
MAX_REASONING_CHARS = 120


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


def _artifact_digest(path: Path) -> str:
    value = json.loads(path.read_text(encoding="utf-8"))
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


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


def _stratify_examples(examples: list[dspy.Example], key_fn) -> list[dspy.Example]:
    buckets: dict[str, list[dspy.Example]] = {}
    for ex in examples:
        buckets.setdefault(str(key_fn(ex)), []).append(ex)
    ordered: list[dspy.Example] = []
    while any(buckets.values()):
        for key in list(buckets):
            if buckets[key]:
                ordered.append(buckets[key].pop(0))
    return ordered


def _clip_vietnamese(text: str, limit: int = MAX_REASONING_CHARS) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 1].rstrip(" ,;:") + "."


def _project_question_demos(examples: list[dspy.Example]) -> tuple[list[dspy.Example], list[dspy.Example]]:
    verbal_demos: list[dspy.Example] = []
    structured_demos: list[dspy.Example] = []
    for ex in examples:
        data = json.loads(ex.context)
        use_verbal, payload = build_calibrated_question_payload(data)
        encoded = json.dumps(payload, ensure_ascii=False)
        q = Question.model_validate(ex.question)
        if use_verbal:
            verbal_demos.append(
                dspy.Example(
                    context=encoded,
                    question=VerbalDraft(text=q.text, evidence_scope=q.evidence_scope),
                ).with_inputs("context")
            )
        else:
            structured_demos.append(
                dspy.Example(
                    context=encoded,
                    question=CalibratedQuestionDraft(
                        text=q.text,
                        evidence_scope=q.evidence_scope,
                        requires_code=q.requires_code,
                        coding_spec=q.coding_spec,
                    ),
                ).with_inputs("context")
            )
    return verbal_demos, structured_demos


def _project_judge_demos(examples: list[dspy.Example]) -> list[dspy.Example]:
    projected: list[dspy.Example] = []
    for ex in examples:
        data = json.loads(ex.context)
        answer = (data.get("turn") or {}).get("answer") or ""
        passages = evidence_passages(answer)
        judgment = Judgment.model_validate(ex.judgment)
        observations = []
        for obs in judgment.observations:
            copy = obs.model_copy(deep=True)
            if copy.response_excerpt and copy.response_excerpt in passages:
                copy.passage_id = passages.index(copy.response_excerpt) + 1
            observations.append(copy)
        assessment = EvidenceAssessment(
            gap_cause=judgment.gap_cause,
            observations=observations,
            explicit_inability=judgment.explicit_inability,
            inability_excerpt=judgment.inability_excerpt,
            requirement_checks=judgment.requirement_checks,
            feedback=judgment.feedback,
            feedback_contains_hint=judgment.feedback_contains_hint,
        )
        fields = build_judge_inputs(ex.context)
        summary = "; ".join(f"{o.criterion_id}: {o.observation}/{o.performance}" for o in observations)
        projected.append(
            dspy.Example(
                **fields,
                reasoning=_clip_vietnamese(f"Đánh giá theo bằng chứng nguyên văn: {summary}"),
                assessment=assessment,
            ).with_inputs(*fields.keys())
        )
    return projected


def _project_task_review_demos(examples: list[dspy.Example]) -> list[dspy.Example]:
    return [
        dspy.Example(
            context=json.dumps(visible_task(json.loads(ex.context)), ensure_ascii=False),
            review=TaskReviewReading.model_validate(ex.reading).model_copy(update={
                "required_checks": [],
                "requested_checks": [RequestedAnswerCheck(
                    prompt_excerpt=visible_answer_request(json.loads(ex.context)["question"]),
                    check="Trả lời đúng yêu cầu được nêu trong câu hỏi, chấp nhận các cách làm tương đương.",
                )] if ex.reading.safety_verdict == "ALIGNED" else [],
            }),
        ).with_inputs("context")
        for ex in examples
    ]


def _project_blueprint_demos(examples: list[dspy.Example]) -> tuple[list[dspy.Example], list[dspy.Example]]:
    locked, open_skills = [], []
    for ex in examples:
        data = json.loads(ex.context)
        projected = dspy.Example(context=ex.context, objectives=ex.objectives).with_inputs("context")
        if any(e.get("has_task") for e in data.get("entries", [])):
            locked.append(projected)
        else:
            open_skills.append(projected)
    return locked, open_skills


def _compile_random_search(
    module: dspy.Module,
    metric,
    trainset: list[dspy.Example],
    valset: list[dspy.Example],
    lm: dspy.LM,
    *,
    max_bootstrapped_demos: int = 2,
    max_labeled_demos: int = 2,
    num_candidate_programs: int = 6,
    metric_threshold: float = 0.8,
):
    """P2 #4 fix: pass explicit valset to BootstrapFewShotWithRandomSearch (never score on trainset)."""
    optimizer = dspy.BootstrapFewShotWithRandomSearch(
        metric=metric,
        max_bootstrapped_demos=max_bootstrapped_demos,
        max_labeled_demos=max_labeled_demos,
        num_candidate_programs=num_candidate_programs,
        num_threads=1,
        metric_threshold=metric_threshold,
    )
    with dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
        return optimizer.compile(module, trainset=trainset, valset=valset)


def _compile_mipro(
    module: dspy.Module,
    metric,
    trainset: list[dspy.Example],
    valset: list[dspy.Example],
    lm: dspy.LM,
    *,
    prompt_lm: dspy.LM,
    auto: Literal["light", "medium", "heavy"] = "light",
    max_bootstrapped_demos: int = 2,
    max_labeled_demos: int = 0,
):
    try:
        import optuna  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("MIPROv2 requires `optuna` (`pip install dspy[optuna]`).") from exc
    optimizer = dspy.MIPROv2(
        metric=metric,
        prompt_model=prompt_lm,
        task_model=lm,
        auto=auto,
        max_bootstrapped_demos=max_bootstrapped_demos,
        max_labeled_demos=max_labeled_demos,
        num_threads=4,
    )
    with dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
        return optimizer.compile(
            module, trainset=trainset, valset=valset, minibatch=False, requires_permission_to_run=False,
        )


def compile_all_modules(
    lm: dspy.LM | None = None,
    *,
    strategy: CompileStrategy = "labeled",
    judge_lm: dspy.LM | None = None,
    use_extended: bool = True,
    metric_threshold: float = 0.8,
    max_bootstrapped_demos: int = 2,
    max_labeled_demos: int = 2,
) -> tuple[
    CalibratedBlueprintModule,
    BlueprintReviewerModule,
    CalibratedQuestionModule,
    CalibratedTaskReviewerModule,
    CalibratedJudgeModule,
]:
    """Compile all 5 first-class Calibrated V1 DSPy modules with zero post-optimizer demo mutation."""
    bp_mod, bp_rev_mod, q_mod, rev_mod, j_mod = _new_modules()

    train_bp = get_blueprint_examples("train")
    dev_bp = get_blueprint_examples("dev")
    train_bp_rev = get_blueprint_review_examples("train")
    dev_bp_rev = get_blueprint_review_examples("dev")
    train_q = (
        get_extended_question_examples("train", include_base=False) + get_gold_question_examples("train")
        if use_extended else get_gold_question_examples("train")
    )
    dev_q = (
        get_extended_question_examples("dev", include_base=True)
        if use_extended else get_gold_question_examples("dev")
    )
    train_rev = get_alignment_examples("train")
    dev_rev = get_alignment_examples("dev")
    train_j = (
        get_extended_judge_examples("train", include_base=False) + get_gold_judge_examples("train")
        if use_extended else get_gold_judge_examples("train")
    )
    dev_j = (
        get_extended_judge_examples("dev", include_base=True)
        if use_extended else get_gold_judge_examples("dev")
    )

    if strategy == "labeled":
        locked_bp, open_bp = _project_blueprint_demos(train_bp)
        if locked_bp:
            bp_mod.locked_task = dspy.LabeledFewShot(k=min(2, len(locked_bp))).compile(
                bp_mod.locked_task, trainset=locked_bp, sample=False,
            )
        if open_bp:
            bp_mod.open_skill = dspy.LabeledFewShot(k=min(2, len(open_bp))).compile(
                bp_mod.open_skill, trainset=open_bp, sample=False,
            )

        strat_bp_rev = _stratify_examples(train_bp_rev, lambda ex: ex.verdict)
        if strat_bp_rev:
            bp_rev_mod.review = dspy.LabeledFewShot(k=min(2, len(strat_bp_rev))).compile(
                bp_rev_mod.review,
                trainset=[dspy.Example(context=e.context, entries=e.entries).with_inputs("context") for e in strat_bp_rev],
                sample=False,
            )

        verbal_q, structured_q = _project_question_demos(train_q)
        if verbal_q:
            q_mod.verbal = dspy.LabeledFewShot(k=min(3, len(verbal_q))).compile(
                q_mod.verbal, trainset=verbal_q, sample=False,
            )
        if structured_q:
            q_mod.structured = dspy.LabeledFewShot(k=min(3, len(structured_q))).compile(
                q_mod.structured, trainset=structured_q, sample=False,
            )

        strat_rev = _project_task_review_demos(_stratify_examples(train_rev, lambda ex: ex.verdict))
        if strat_rev:
            rev_mod.review = dspy.LabeledFewShot(k=min(4, len(strat_rev))).compile(
                rev_mod.review, trainset=strat_rev, sample=False,
            )

        judge_demos = _project_judge_demos(_stratify_examples(
            train_j,
            lambda ex: (
                "INABILITY" if ex.judgment.explicit_inability
                else ex.judgment.observations[0].observation
            ),
        ))
        if judge_demos:
            j_mod.assess = dspy.LabeledFewShot(k=min(3, len(judge_demos))).compile(
                j_mod.assess, trainset=judge_demos, sample=False,
            )
        return bp_mod, bp_rev_mod, q_mod, rev_mod, j_mod

    if lm is None:
        raise ValueError("Online compilation requires a configured student LM")
    teacher = judge_lm if judge_lm is not None else lm

    specs = [
        (bp_mod, lambda g, p, t=None: blueprint_evaluation_metric(g, p, t, lm=teacher), train_bp, dev_bp),
        (bp_rev_mod, blueprint_review_metric, train_bp_rev, dev_bp_rev),
        (q_mod, lambda g, p, t=None: question_generation_metric(g, p, t, lm=teacher), train_q, dev_q),
        (rev_mod, alignment_evaluation_metric, train_rev, dev_rev),
        (j_mod, lambda g, p, t=None: judge_evaluation_metric(g, p, t, lm=teacher), train_j, dev_j),
    ]

    compiled = []
    for mod, metric, trainset, valset in specs:
        if strategy == "bootstrap":
            with dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                out = dspy.BootstrapFewShot(
                    metric=metric,
                    metric_threshold=metric_threshold,
                    max_bootstrapped_demos=max_bootstrapped_demos,
                    max_labeled_demos=max_labeled_demos,
                ).compile(mod, trainset=trainset)
        elif strategy == "random_search":
            out = _compile_random_search(
                mod, metric, trainset, valset, lm,
                max_bootstrapped_demos=max_bootstrapped_demos,
                max_labeled_demos=max_labeled_demos,
                metric_threshold=metric_threshold,
            )
        else:
            out = _compile_mipro(
                mod, metric, trainset, valset, lm, prompt_lm=teacher,
                max_bootstrapped_demos=max_bootstrapped_demos, max_labeled_demos=0,
            )
        compiled.append(out)
    return tuple(compiled)  # type: ignore[return-value]


def save_all_compiled_modules(
    bp_mod: CalibratedBlueprintModule,
    bp_rev_mod: BlueprintReviewerModule,
    q_mod: CalibratedQuestionModule,
    rev_mod: CalibratedTaskReviewerModule,
    j_mod: CalibratedJudgeModule,
    target_dir: str | Path | None = None,
) -> tuple[Path, Path, Path, Path, Path]:
    directory = Path(target_dir or DEFAULT_COMPILED_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    filenames = (BLUEPRINT_FILE, BLUEPRINT_REVIEW_FILE, QUESTION_FILE, TASK_REVIEW_FILE, JUDGE_FILE)
    modules = (bp_mod, bp_rev_mod, q_mod, rev_mod, j_mod)
    paths = tuple(directory / name for name in filenames)
    for mod, path in zip(modules, paths):
        mod.save(str(path))
    manifest = {
        "version": ARTIFACT_VERSION,
        "contract_fingerprint": contract_fingerprint(),
        "train_split": "train",
        "digest_format": "canonical-json-sha256",
        "files": {path.name: _artifact_digest(path) for path in paths},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return paths  # type: ignore[return-value]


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


def seed_default_compiled_artifacts(target_dir: str | Path | None = None, *, use_extended: bool = True):
    return save_all_compiled_modules(*compile_all_modules(strategy="labeled", use_extended=use_extended), target_dir=target_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Calibrated V1 DSPy interview modules.")
    parser.add_argument("--strategy", choices=["labeled", "bootstrap", "random_search", "mipro"], default="labeled")
    parser.add_argument("--output-dir", default=str(DEFAULT_COMPILED_DIR))
    args = parser.parse_args(argv)
    lm = None
    if args.strategy != "labeled":
        from adaptive_questioning.evidence.provider import configured_lm
        lm = configured_lm()
    compiled = compile_all_modules(lm=lm, strategy=args.strategy, use_extended=True)
    paths = save_all_compiled_modules(*compiled, target_dir=args.output_dir)
    print(f"Compiled 5 Calibrated V1 modules ({args.strategy}) -> {[p.name for p in paths]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
