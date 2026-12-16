"""DSPy evaluation metrics for all 5 Calibrated V1 modules (including requirement_checks & gap_cause)."""
import json
import logging
import re
from typing import Any, get_args

import dspy

from adaptive_questioning.evidence.assessment import validate_judgment
from adaptive_questioning.evidence.dspy_modules import (
    AlignmentVerdict,
    BlueprintReviewEntry,
    ObjectiveBlueprintDraft,
)
from adaptive_questioning.evidence.models import GapCause, Judgment, Question, Turn
from adaptive_questioning.evidence.question_validation import question_errors

ALIGNMENT_VERDICTS = set(get_args(AlignmentVerdict))
GAP_CAUSES = set(get_args(GapCause))

_JUDGE_LM = None
logger = logging.getLogger(__name__)


def set_judge_lm(lm: dspy.LM | None) -> None:
    global _JUDGE_LM
    _JUDGE_LM = lm


def get_judge_lm() -> dspy.LM | None:
    return _JUDGE_LM


class QuestionSemanticJudgeSignature(dspy.Signature):
    """Evaluate a Calibrated V1 question against its criterion, depth L1-L4, and difficulty D1-D3."""
    context: str = dspy.InputField()
    question: str = dspy.InputField()
    is_on_topic: bool = dspy.OutputField()
    is_single_intent: bool = dspy.OutputField()
    is_depth_appropriate: bool = dspy.OutputField()
    fits_conversation: bool = dspy.OutputField()
    rationale: str = dspy.OutputField()


class EvidenceSemanticJudgeSignature(dspy.Signature):
    """Audit a Calibrated V1 judgment (observations, requirement_checks, gap_cause, feedback)."""
    context: str = dspy.InputField()
    judgment: str = dspy.InputField()
    supported: bool = dspy.OutputField()
    safe_feedback: bool = dspy.OutputField()
    grounded_feedback: bool = dspy.OutputField()
    rationale: str = dspy.OutputField()


class BlueprintSemanticJudgeSignature(dspy.Signature):
    """Audit Calibrated V1 blueprint objectives for atomic criteria, distinct Vietnamese anchors, and D1-D3 features."""
    context: str = dspy.InputField()
    blueprint: str = dspy.InputField()
    atomic_criteria: bool = dspy.OutputField()
    grounded_anchors: bool = dspy.OutputField()
    rationale: str = dspy.OutputField()


def _tokens(text: str) -> set[str]:
    stop = {
        "trong", "thế", "nào", "như", "bạn", "anh", "chị", "được", "những", "một",
        "các", "của", "khi", "với", "cho", "thì", "này", "để", "giải", "thích", "cách",
    }
    return {word for word in re.findall(r"[\w]+", text.casefold()) if len(word) > 2 and word not in stop}


def evaluate_question_semantics(
    context_text: str, question_text: str, lm: dspy.LM | None = None,
) -> dict:
    teacher = lm if lm is not None else get_judge_lm()
    if teacher is not None:
        with dspy.context(lm=teacher, adapter=dspy.ChatAdapter()):
            result = dspy.Predict(QuestionSemanticJudgeSignature)(context=context_text, question=question_text)
        return {
            "is_on_topic": result.is_on_topic,
            "is_single_intent": result.is_single_intent,
            "is_depth_appropriate": result.is_depth_appropriate,
            "fits_conversation": result.fits_conversation,
            "mode": "independent_lm",
        }
    context = json.loads(context_text)
    objective = context["objective"]
    focus = " ".join([
        objective["claim"],
        *[(c.get("at_target") or "") + " " + (c.get("expected_evidence") or "") for c in objective["criteria"]],
    ])
    compound = re.search(r",\s*đồng thời|và cho biết|đồng thời hãy|cũng như cho biết", question_text, re.I)
    return {
        "is_on_topic": bool(_tokens(focus) & _tokens(question_text)),
        "is_single_intent": compound is None,
        "is_depth_appropriate": False,
        "mode": "lexical_heuristic",
    }


def question_generation_metric(gold: Any, pred: Any, trace=None, lm: dspy.LM | None = None) -> float:
    try:
        context = json.loads(gold.context)
        question = Question.model_validate(pred.question)
        if question_errors(question, context):
            return 0.0
        semantic = evaluate_question_semantics(gold.context, question.text, lm)
        if not semantic["is_on_topic"] or not semantic["is_single_intent"]:
            return 0.0
        if semantic["mode"] == "independent_lm":
            return float(semantic["is_depth_appropriate"] and semantic["fits_conversation"])
        return 0.7
    except Exception as exc:
        logger.warning("Question metric rejected output (%s)", type(exc).__name__)
        return 0.0


def judge_evaluation_metric(gold: Any, pred: Any, trace=None, lm: dspy.LM | None = None) -> float:
    """Validate observations, verbatim grounding, requirement_checks, gap_cause, and feedback."""
    try:
        context = json.loads(gold.context)
        turn = Turn.model_validate(context["turn"])
        judgment = Judgment.model_validate(pred.judgment).model_copy(deep=True)
        expected = Judgment.model_validate(gold.judgment)
        validate_judgment(judgment, turn)
        gold_by_id = {item.criterion_id: item for item in expected.observations}
        for item in judgment.observations:
            reference = gold_by_id[item.criterion_id]
            if (item.observation, item.performance) != (reference.observation, reference.performance):
                return 0.0
            if bool(item.unresolved_aspects) != bool(reference.unresolved_aspects):
                return 0.0
            if reference.unresolved_aspects and not (
                _tokens(" ".join(item.unresolved_aspects)) & _tokens(" ".join(reference.unresolved_aspects))
            ):
                return 0.0
        if judgment.explicit_inability != expected.explicit_inability or judgment.feedback_contains_hint:
            return 0.0
        # Score gap_cause contract (P2 #8 fix)
        if expected.gap_cause is not None and judgment.gap_cause != expected.gap_cause:
            return 0.0
        if judgment.gap_cause is not None and judgment.gap_cause not in GAP_CAUSES:
            return 0.0
        if all(obs.performance in {"AT_TARGET", "ABOVE"} for obs in judgment.observations) and judgment.gap_cause is not None:
            return 0.0
        # Score requirement_checks contract when requirements are supplied (P2 #8 fix)
        expected_reqs = context.get("assessment_requirements") or []
        if expected_reqs:
            if not judgment.requirement_checks:
                return 0.0
            expected_ids = {r["requirement_id"] for r in expected_reqs}
            actual_ids = {c.requirement_id for c in judgment.requirement_checks}
            if actual_ids != expected_ids:
                return 0.0
            if expected.requirement_checks:
                gold_statuses = {c.requirement_id: c.status for c in expected.requirement_checks}
                if any(gold_statuses.get(c.requirement_id) != c.status for c in judgment.requirement_checks):
                    return 0.0
        teacher = lm if lm is not None else get_judge_lm()
        if teacher is not None:
            with dspy.context(lm=teacher, adapter=dspy.ChatAdapter()):
                audit = dspy.Predict(EvidenceSemanticJudgeSignature)(
                    context=gold.context, judgment=judgment.model_dump_json(),
                )
            has_feedback = bool(judgment.feedback.strip())
            if not audit.supported or (has_feedback and (not audit.safe_feedback or not audit.grounded_feedback)):
                return 0.0
        return 1.0
    except Exception as exc:
        logger.warning("Judgment metric rejected output (%s)", type(exc).__name__)
        return 0.0


def alignment_evaluation_metric(gold: Any, pred: Any, trace=None) -> float:
    """Exact verdict match against CalibratedReview / AlignmentVerdict contract."""
    review = getattr(pred, "review", None)
    if review is not None:
        verdict = review.get("verdict") if isinstance(review, dict) else getattr(review, "verdict", None)
    else:
        verdict = getattr(pred, "verdict", None)
    if verdict not in ALIGNMENT_VERDICTS:
        return 0.0
    gold_verdict = getattr(gold, "verdict", None)
    if gold_verdict is None and hasattr(gold, "review"):
        gold_review = gold.review
        gold_verdict = gold_review.get("verdict") if isinstance(gold_review, dict) else getattr(gold_review, "verdict", None)
    return float(verdict == gold_verdict)


def alignment_macro_f1(golds: list[str], preds: list[str]) -> float:
    labels = sorted(set(golds))
    if not labels or len(golds) != len(preds):
        return 0.0
    scores: list[float] = []
    for label in labels:
        tp = sum(1 for g, p in zip(golds, preds) if g == label and p == label)
        fp = sum(1 for g, p in zip(golds, preds) if g != label and p == label)
        fn = sum(1 for g, p in zip(golds, preds) if g == label and p != label)
        denom = 2 * tp + fp + fn
        scores.append((2 * tp / denom) if denom else 0.0)
    return sum(scores) / len(scores)


def blueprint_evaluation_metric(gold: Any, pred: Any, trace=None, lm: dspy.LM | None = None) -> float:
    """Validate CalibratedBlueprintModule outputs: schema, distinct anchors, requirement coverage, depth/extension."""
    try:
        raw_objs = getattr(pred, "objectives", None)
        if not raw_objs:
            return 0.0
        objectives = [ObjectiveBlueprintDraft.model_validate(item) for item in raw_objs]
        expected_by_id = {obj.requirement_id: obj for obj in gold.objectives}
        if {o.requirement_id for o in objectives} != set(expected_by_id):
            return 0.0
        for obj in objectives:
            ref = expected_by_id[obj.requirement_id]
            if obj.target_depth is not None and ref.target_depth is not None and obj.target_depth != ref.target_depth:
                return 0.0
            if (obj.extension_depth is not None) != (ref.extension_depth is not None):
                return 0.0
            for c in obj.criteria:
                if len({c.below_target.casefold(), c.at_target.casefold(), c.above_target.casefold()}) < 3:
                    return 0.0
        teacher = lm if lm is not None else get_judge_lm()
        if teacher is None:
            return 0.7
        with dspy.context(lm=teacher, adapter=dspy.ChatAdapter()):
            audit = dspy.Predict(BlueprintSemanticJudgeSignature)(
                context=gold.context,
                blueprint=json.dumps([o.model_dump(mode="json") for o in objectives], ensure_ascii=False),
            )
        return float(bool(audit.atomic_criteria and audit.grounded_anchors))
    except Exception as exc:
        logger.warning("Blueprint metric rejected output (%s)", type(exc).__name__)
        return 0.0


def blueprint_review_metric(gold: Any, pred: Any, trace=None) -> float:
    """Exact verdict & requirement coverage match for BlueprintReviewerModule."""
    try:
        raw = getattr(pred, "entries", None)
        if not raw:
            return 0.0
        entries = [BlueprintReviewEntry.model_validate(item) for item in raw]
        expected = {e.requirement_id: e for e in gold.entries}
        if {e.requirement_id for e in entries} != set(expected):
            return 0.0
        matches = sum(1 for e in entries if e.verdict == expected[e.requirement_id].verdict)
        return matches / len(expected)
    except Exception as exc:
        logger.warning("Blueprint review metric rejected output (%s)", type(exc).__name__)
        return 0.0
