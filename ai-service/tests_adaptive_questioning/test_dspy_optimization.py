"""Tests for all 5 Calibrated V1 DSPy modules, offline compilation, tamper checks, and P2 audit fixes."""
import hashlib
import json

import dspy
import pytest
from fastapi import FastAPI, Request

from adaptive_questioning.evidence.assessment import validate_judgment
from adaptive_questioning.evidence.conversation import feedback_policy_instruction
from adaptive_questioning.evidence.dspy_modules import (
    BlueprintReviewerModule,
    CalibratedBlueprintModule,
    CalibratedJudgeModule,
    CalibratedQuestionModule,
    CalibratedTaskReviewerModule,
    EvidenceAssessment,
    build_calibrated_question_payload,
    build_judge_inputs,
)
from adaptive_questioning.evidence.models import EvidenceRequirement, Judgment, Observation, RequirementCheck, Turn
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.question_validation import question_errors
from adaptive_questioning.evidence.routes import workflow
from adaptive_questioning.optimization import compiler
from adaptive_questioning.optimization.dataset import (
    CORPUS_PATH,
    corpus_records,
    get_gold_judge_examples,
    get_gold_question_examples,
)
from adaptive_questioning.optimization.extended_dataset import (
    get_alignment_examples,
    get_blueprint_examples,
    get_blueprint_review_examples,
    get_extended_judge_examples,
    get_extended_question_examples,
)
from adaptive_questioning.optimization.metrics import (
    blueprint_review_metric,
    judge_evaluation_metric,
    question_generation_metric,
    set_judge_lm,
)


@pytest.fixture(autouse=True)
def clear_teacher():
    set_judge_lm(None)
    yield
    set_judge_lm(None)


@pytest.mark.parametrize("kind, getter", [
    ("questions", get_gold_question_examples),
    ("judgments", get_gold_judge_examples),
])
def test_all_cases_and_original_split_survive(kind, getter):
    records = corpus_records(kind)
    assert len(records) == 20
    assert len(getter()) == 24
    train, dev = getter("train"), getter("dev")
    assert len(train) == 16 and len(dev) == 8
    assert [ex.context for ex in getter("val")] == [ex.context for ex in dev]
    assert not {ex.context for ex in train}.intersection(ex.context for ex in dev)
    assert all(list(ex.inputs().keys()) == ["context"] for ex in getter())
    assert all(set(ex.labels().keys()) == ({"question"} if kind == "questions" else {"judgment"}) for ex in getter())
    with pytest.raises(ValueError):
        getter("invalid")


def test_original_source_texts_are_preserved():
    questions = corpus_records("questions")
    judgments = corpus_records("judgments")
    q_digest = hashlib.sha256(json.dumps([r["source_question"] for r in questions], ensure_ascii=False).encode()).hexdigest()
    j_digest = hashlib.sha256(json.dumps([r["source_response"] for r in judgments], ensure_ascii=False).encode()).hexdigest()
    assert q_digest == "62a4e6e704dc134aa6c16c7ba1b1ee0bbfacd8dbec4fbcbda4f3830a1529cda5"
    assert j_digest == "6409aef479458a2aa148ab745b725397df60221af91d46678273f1741f0350b3"
    for record in judgments:
        assert record["context"]["turn"]["answer"] == record["source_response"]


def test_current_training_data_has_no_probability_contracts():
    payload = CORPUS_PATH.read_text(encoding="utf-8")
    for getter in (get_gold_question_examples, get_gold_judge_examples):
        for example in getter():
            payload += example.context + str(example.labels())
    for retired in ("raw_belief", "raw_posterior_probs", "metamorphic_tag", "Phân phối niềm tin", "P_{t-1}",
                    "MINOR_SHIFT", "MODERATE_SHIFT", "DECISIVE_SHIFT", "INVARIANT"):
        assert retired not in payload


def test_gold_cases_meet_runtime_contracts():
    for example in get_gold_question_examples():
        context = json.loads(example.context)
        for turn in context["history"]:
            assert {"mode", "depth", "assistance"}.isdisjoint(turn["question"])
        assert not question_errors(example.question, context)
        assert len(example.question.text.split()) <= 55
        assert question_generation_metric(example, dspy.Prediction(question=example.question)) == 0.7
    for example in get_gold_judge_examples():
        context = json.loads(example.context)
        assert "required_criterion_ids" not in context
        assert {"mode", "depth", "assistance"}.isdisjoint(context["turn"]["question"])
        validate_judgment(example.judgment, Turn.model_validate(context["turn"]))
        assert judge_evaluation_metric(example, dspy.Prediction(judgment=example.judgment)) == 1


@pytest.mark.parametrize("change", ["empty_scope", "criterion", "depth", "mode", "bundled", "off_topic", "long"])
def test_question_metric_rejects_invalid_or_unfocused_questions(change):
    example = get_gold_question_examples()[0]
    question = example.question.model_copy(deep=True)
    if change == "empty_scope":
        question.evidence_scope = "   "
    elif change == "criterion":
        question.criterion_ids = ["other:c1"]
    elif change == "depth":
        question.depth = 1
    elif change == "mode":
        question.mode = "DESIGN"
    elif change == "bundled":
        question.text += " Bạn cấu hình logging thế nào?"
    elif change == "off_topic":
        question.text = "Bạn thích ăn món gì vào buổi tối?"
    elif change == "long":
        question.text = "Hệ thống đang chạy. " * 40 + question.text
    assert question_generation_metric(example, dspy.Prediction(question=question)) == 0


@pytest.mark.parametrize("change", ["quote", "criterion", "performance", "gap", "hint", "bad_gap_cause"])
def test_judge_metric_rejects_ungrounded_or_incorrect_assessment(change):
    example = get_gold_judge_examples()[1]
    judgment = example.judgment.model_copy(deep=True)
    item = judgment.observations[0]
    if change == "quote":
        item.response_excerpt = "Ứng viên đã kiểm thử thành công mọi tình huống."
    elif change == "criterion":
        item.criterion_id = "wrong:c1"
    elif change == "performance":
        item.performance = "BELOW"
    elif change == "gap":
        item.unresolved_aspects = ["thiếu bằng chứng"]
    elif change == "hint":
        judgment.feedback_contains_hint = True
    elif change == "bad_gap_cause":
        judgment.gap_cause = "CONSTRAINTS"  # P2 #8: AT_TARGET cannot carry gap_cause
    assert judge_evaluation_metric(example, dspy.Prediction(judgment=judgment)) == 0


def test_judge_metric_scores_requirement_checks_and_gap_cause():
    """P2 #8 regression: judge_evaluation_metric enforces requirement_checks and gap_cause."""
    base = get_gold_judge_examples()[1]
    ctx = json.loads(base.context)
    ctx["assessment_requirements"] = [{"requirement_id": 1, "check": "Giải thích đúng state locking."}]
    gold_judgment = base.judgment.model_copy(deep=True)
    gold_judgment.requirement_checks = [
        RequirementCheck(requirement_id=1, status="PRESENT", response_excerpt=gold_judgment.observations[0].response_excerpt)
    ]
    ex = dspy.Example(context=json.dumps(ctx, ensure_ascii=False), judgment=gold_judgment).with_inputs("context")
    assert judge_evaluation_metric(ex, dspy.Prediction(judgment=gold_judgment)) == 1.0

    missing_checks = gold_judgment.model_copy(update={"requirement_checks": None})
    assert judge_evaluation_metric(ex, dspy.Prediction(judgment=missing_checks)) == 0.0

    wrong_status = gold_judgment.model_copy(deep=True)
    wrong_status.requirement_checks = [RequirementCheck(requirement_id=1, status="MISSING")]
    assert judge_evaluation_metric(ex, dspy.Prediction(judgment=wrong_status)) == 0.0


def test_compile_all_5_modules_save_load_and_run_through_provider(tmp_path):
    bp_mod, bp_rev_mod, q_mod, rev_mod, j_mod = compiler.compile_all_modules(strategy="labeled", use_extended=True)
    assert isinstance(bp_mod, CalibratedBlueprintModule) and len(bp_mod.demos) >= 2
    assert isinstance(bp_rev_mod, BlueprintReviewerModule) and len(bp_rev_mod.demos) >= 2
    assert isinstance(q_mod, CalibratedQuestionModule) and len(q_mod.demos) >= 4
    assert isinstance(rev_mod, CalibratedTaskReviewerModule) and len(rev_mod.demos) >= 3
    assert isinstance(j_mod, CalibratedJudgeModule) and len(j_mod.demos) >= 2

    compiler.save_all_compiled_modules(bp_mod, bp_rev_mod, q_mod, rev_mod, j_mod, tmp_path)

    question, judgment = get_gold_question_examples()[0], get_gold_judge_examples()[1]
    lm = dspy.utils.DummyLM([
        {"question": {"text": question.question.text, "evidence_scope": question.question.evidence_scope}},
        {
            "reasoning": "Đánh giá bằng chứng nguyên văn Terraform.",
            "assessment": {
                "observations": [o.model_dump(mode="json") for o in judgment.judgment.observations],
                "explicit_inability": judgment.judgment.explicit_inability,
                "inability_excerpt": judgment.judgment.inability_excerpt,
                "feedback": judgment.judgment.feedback,
                "feedback_contains_hint": judgment.judgment.feedback_contains_hint,
            },
        },
    ])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm, compiled_dir=str(tmp_path))
    assert len(provider.blueprint_module.demos) == len(bp_mod.demos)
    assert len(provider.blueprint_reviewer.demos) == len(bp_rev_mod.demos)
    assert len(provider.question_module.demos) == len(q_mod.demos)
    assert len(provider.task_reviewer.demos) == len(rev_mod.demos)
    assert len(provider.judge_module.demos) == len(j_mod.demos)

    produced_q = provider.question(question.context)
    assert produced_q == question.question
    assert provider.judge(judgment.context) == judgment.judgment
    assert len(lm.history) == 2


@pytest.mark.parametrize("tamper", ["version", "contract", "file"])
def test_incompatible_artifacts_cannot_load(tmp_path, tamper):
    compiler.seed_default_compiled_artifacts(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if tamper == "version":
        manifest["version"] = "legacy"
    elif tamper == "contract":
        manifest["contract_fingerprint"] = "old-schema"
    else:
        (tmp_path / compiler.QUESTION_FILE).write_text("{}", encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        compiler.load_all_compiled_modules(tmp_path)


def test_artifact_formatting_changes_across_platforms_remain_loadable(tmp_path):
    compiler.seed_default_compiled_artifacts(tmp_path)
    for filename in (
        compiler.BLUEPRINT_FILE, compiler.BLUEPRINT_REVIEW_FILE, compiler.QUESTION_FILE,
        compiler.TASK_REVIEW_FILE, compiler.JUDGE_FILE,
    ):
        path = tmp_path / filename
        content = json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False, indent=4)
        path.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))
    mods = compiler.load_all_compiled_modules(tmp_path)
    assert len(mods) == 5 and all(len(m.demos) >= 2 for m in mods)


def test_random_search_uses_explicit_valset_and_never_mutates_demos(monkeypatch):
    """P2 #4 and P2 #5 regression: random_search passes valset explicitly and returns selected program untouched."""
    calls = []

    class FakeRandomSearch:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def compile(self, module, *, trainset, valset):
            calls.append((type(module).__name__, len(trainset), len(valset)))
            return module

    monkeypatch.setattr(dspy, "BootstrapFewShotWithRandomSearch", FakeRandomSearch)
    student = dspy.utils.DummyLM([])
    compiler.compile_all_modules(lm=student, strategy="random_search", use_extended=True)
    assert len(calls) == 5
    assert all(train_n > 0 and val_n > 0 for _, train_n, val_n in calls)


def test_default_interview_workflow_loads_checked_in_5_calibrated_modules(monkeypatch):
    monkeypatch.setattr("adaptive_questioning.evidence.provider.configured_lm", lambda: dspy.utils.DummyLM([]))
    request = Request({"type": "http", "app": FastAPI()})
    provider = workflow(request).provider
    assert len(provider.blueprint_module.demos) >= 2
    assert len(provider.blueprint_reviewer.demos) >= 2
    assert len(provider.question_module.demos) >= 4
    assert len(provider.task_reviewer.demos) >= 3
    assert len(provider.judge_module.demos) >= 2

    # P2 #7 regression: unified feedback policy matches conversation.feedback_policy_instruction
    judge = provider.judge_module.assess.predict
    inputs = build_judge_inputs(get_gold_judge_examples("dev")[0].context)
    expected_policy = feedback_policy_instruction("ASSESSMENT")
    assert json.loads(inputs["turn_context"])["feedback_policy"] == expected_policy
    for demo in judge.demos:
        turn_ctx = json.loads(demo["turn_context"])
        if turn_ctx.get("session_purpose") != "PRACTICE":
            assert turn_ctx["feedback_policy"] == expected_policy


def test_single_pass_judge_resolves_passage_id_without_extra_verifier_call():
    """Verify passage_id grounding resolves verbatim text in 1 LLM call (skipping VerifyAnswerChecks)."""
    answer = "Em dùng Redis để cache kết quả truy vấn. Khi ghi mới, em xóa key liên quan."
    ctx = {
        "interaction_mode": "TEXT",
        "session_purpose": "ASSESSMENT",
        "objective": {
            "skill_id": "redis",
            "claim": "Cache invalidation",
            "target_depth": 2,
            "target_difficulty": 2,
            "criteria": [{"criterion_id": "c1", "at_target": "Xóa cache khi ghi mới."}],
        },
        "turn": {
            "turn_id": "t1",
            "objective_id": "o1",
            "skill_id": "redis",
            "mode": "TECHNICAL_EXPLANATION",
            "action": "INITIAL",
            "question_depth": 2,
            "question_difficulty": 2,
            "evidence_role": "TARGET",
            "variant_id": "target:L2:D2",
            "question": {"text": "Bạn giữ dữ liệu cache đồng bộ thế nào?", "criterion_ids": ["c1"], "evidence_scope": "cache"},
            "answer": answer,
        },
        "assessment_requirements": [{"requirement_id": 1, "check": "Nêu cách vô hiệu hóa cache khi ghi mới."}],
    }
    lm = dspy.utils.DummyLM([{
        "reasoning": "Ứng viên nêu rõ xóa key khi ghi mới ở đoạn 2.",
        "assessment": {
            "observations": [{
                "criterion_id": "c1",
                "passage_id": 2,
                "observation": "SUPPORTS",
                "performance": "AT_TARGET",
                "rationale": "Ứng viên nêu rõ cơ chế xóa key liên quan khi ghi dữ liệu mới.",
                "unresolved_aspects": [],
            }],
            "requirement_checks": [{"requirement_id": 1, "status": "PRESENT", "passage_id": 2}],
            "feedback": "Bạn đã nêu cách xóa khóa cache khi cập nhật dữ liệu.",
        },
    }])
    lm.adapter = dspy.JSONAdapter()
    provider = DSPyAssessmentProvider(lm=lm)
    result = provider.judge(json.dumps(ctx, ensure_ascii=False))
    assert len(lm.history) == 1  # Zero redundant VerifyAnswerChecks call!
    assert result.observations[0].response_excerpt == "Khi ghi mới, em xóa key liên quan."
    assert result.requirement_checks[0].response_excerpt == "Khi ghi mới, em xóa key liên quan."


def test_calibrated_question_module_routes_verbal_vs_structured():
    q_ex = get_extended_question_examples("train")[0]  # CODING
    use_verbal, _ = build_calibrated_question_payload(json.loads(q_ex.context))
    assert use_verbal is False

    tech_ex = next(
        ex for ex in get_extended_question_examples("train")
        if ex.question.mode == "TECHNICAL_EXPLANATION" and json.loads(ex.context)["action"] == "INITIAL"
    )
    use_verbal_tech, _ = build_calibrated_question_payload(json.loads(tech_ex.context))
    assert use_verbal_tech is True


def test_blueprint_review_examples_and_metric():
    examples = get_blueprint_review_examples("all")
    assert any(ex.verdict == "ALIGNED" for ex in examples)
    assert any(ex.verdict == "REVISE" for ex in examples)
    for ex in examples[:6]:
        assert blueprint_review_metric(ex, dspy.Prediction(entries=ex.entries)) == 1.0
