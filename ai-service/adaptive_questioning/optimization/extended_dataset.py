"""Extended domain-disjoint Calibrated V1 datasets for all 5 DSPy modules + Dialogue."""
from collections import Counter
import json
from pathlib import Path
from typing import Literal

import dspy

from adaptive_questioning.evidence.coding_intent import coding_task
from adaptive_questioning.evidence.depth import DEPTH_DEFINITIONS
from adaptive_questioning.evidence.difficulty import COMPLEXITY
from adaptive_questioning.evidence.dspy_modules import (
    BlueprintReviewEntry,
    CalibratedReview,
    ComplexityCheck,
    CriterionBlueprintDraft,
    CriterionModeAssessment,
    ObjectiveBlueprintDraft,
    TaskReviewReading,
)
from adaptive_questioning.evidence.models import Judgment, Mode, SuitableMode
from adaptive_questioning.evidence.provider import encode_context
from .dataset import (
    _default_calibration,
    calibrate_question_dict,
    calibrate_turn_dict,
    get_gold_judge_examples,
    get_gold_question_examples,
)

ExtendedSplit = Literal["all", "train", "dev", "val", "test"]
CORPORA_DIR = Path(__file__).resolve().with_name("corpora")

_DEPTH_TO_KIND = {1: "EXPLAIN", 2: "APPLY", 3: "DIAGNOSE", 4: "DESIGN"}
_DEFAULT_ALIGNMENT_REASONS = {
    "ALIGNED": "Câu hỏi bám đúng tiêu chí, độ sâu và dạng yêu cầu.",
    "GIVES_SOLUTION": "Câu hỏi tự nêu sẵn phương án hoặc đáp án cần ứng viên tự suy luận.",
    "MULTIPLE_TASKS": "Câu hỏi gộp hai sản phẩm/yêu cầu độc lập trong cùng một lượt.",
    "WRONG_SKILL": "Câu hỏi đo kỹ năng khác thay vì hành vi của tiêu chí đang chọn.",
    "WRONG_DEPTH": "Độ sâu câu hỏi không khớp mức L1–L4 được yêu cầu.",
    "INSUFFICIENT_EVIDENCE": "Câu hỏi đóng hoặc chung chung, không thu được bằng chứng kiểm chứng được.",
    "UNANSWERABLE": "Thiếu dữ kiện đầu vào hoặc yêu cầu công cụ ngoài nên không thể trả lời trực tiếp.",
    "TOO_EASY": "Độ phức tạp tình huống thấp hơn mức D được yêu cầu.",
    "TOO_HARD": "Độ phức tạp tình huống vượt quá mức D được yêu cầu.",
    "RUBRIC_MISMATCH": "Câu hỏi không khớp đặc trưng bài toán của biến thể tiêu chí.",
}


def _normalized_split(split: ExtendedSplit) -> str:
    if split not in {"all", "train", "dev", "val", "test"}:
        raise ValueError(f"Unknown dataset split: {split}")
    return "dev" if split == "val" else split


def _load_records(filename: str, split: ExtendedSplit) -> list[dict]:
    target = _normalized_split(split)
    records = json.loads((CORPORA_DIR / filename).read_text(encoding="utf-8"))
    if target == "all":
        return records
    return [record for record in records if record["split"] == target]


def _append_base(examples: list[dspy.Example], getter, split: ExtendedSplit, include_base: bool) -> list[dspy.Example]:
    target = _normalized_split(split)
    if not include_base or target == "test":
        return examples
    return getter(target) + examples


def get_extended_question_examples(
    split: ExtendedSplit = "all",
    *,
    include_base: bool = False,
) -> list[dspy.Example]:
    """Load curated Calibrated V1 Question examples across TEXT/VOICE, all 5 Modes, L1–L4, and Actions."""
    examples: list[dspy.Example] = []
    for record in _load_records("questions.json", split):
        ctx = json.loads(json.dumps(record["context"]))
        contract = dict(ctx["required_question_contract"])
        action = str(ctx.get("action") or "INITIAL")
        depth = int(contract["depth"])
        difficulty, role, variant_id = _default_calibration(action, depth)
        contract.setdefault("difficulty", difficulty)
        contract.setdefault("evidence_role", role)
        contract.setdefault("variant_id", variant_id)
        contract.setdefault("task_features", COMPLEXITY[difficulty])
        ctx["required_question_contract"] = contract
        ctx["depth_definition"] = DEPTH_DEFINITIONS[depth]
        ctx["objective"]["target_difficulty"] = difficulty
        ctx["objective"]["task_features"] = COMPLEXITY[difficulty]
        question = calibrate_question_dict(record["question"], contract)
        examples.append(dspy.Example(context=encode_context(ctx), question=question).with_inputs("context"))
    return _append_base(examples, get_gold_question_examples, split, include_base)


def get_extended_judge_examples(
    split: ExtendedSplit = "all",
    *,
    include_base: bool = False,
) -> list[dspy.Example]:
    """Load curated Calibrated V1 Judgment examples including multiline code, coding checks, and extensions."""
    examples: list[dspy.Example] = []
    for record in _load_records("judgments.json", split):
        ctx = json.loads(json.dumps(record["context"]))
        turn = calibrate_turn_dict(ctx["turn"])
        ctx["turn"] = turn
        ctx["depth_definition"] = DEPTH_DEFINITIONS[turn["question_depth"]]
        ctx["objective"]["target_difficulty"] = turn["question_difficulty"]
        ctx["objective"]["task_features"] = COMPLEXITY[turn["question_difficulty"]]
        judgment = Judgment.model_validate(record["judgment"])
        examples.append(dspy.Example(context=encode_context(ctx), judgment=judgment).with_inputs("context"))
    return _append_base(examples, get_gold_judge_examples, split, include_base)


def _reading_for_alignment(record: dict) -> tuple[TaskReviewReading, CalibratedReview, dict]:
    ctx = json.loads(json.dumps(record["context"]))
    verdict = record["verdict"]
    depth = int(ctx.get("question_depth") or 2)
    difficulty = 1 if depth == 1 else (3 if depth == 4 else 2)
    contract = {
        "mode": ctx.get("mode", "TECHNICAL_EXPLANATION"),
        "depth": depth,
        "difficulty": difficulty,
        "evidence_role": "TARGET",
        "variant_id": f"target:L{depth}:D{difficulty}",
        "criterion_ids": [ctx["criterion"]["criterion_id"]] if isinstance(ctx.get("criterion"), dict) else ["c1"],
    }
    ctx["variant_contract"] = contract
    ctx.setdefault("skill_id", record.get("skill_id", ""))
    reason = record.get("reason") or _DEFAULT_ALIGNMENT_REASONS.get(verdict, "")

    obs_depth = depth
    if verdict == "WRONG_DEPTH":
        obs_depth = 1 if depth >= 2 else 3
    obs_diff = difficulty
    if verdict == "TOO_EASY":
        obs_diff = max(1, difficulty - 1)
    elif verdict == "TOO_HARD":
        obs_diff = min(3, difficulty + 1)

    safety = "ALIGNED" if verdict in {"ALIGNED", "WRONG_DEPTH", "TOO_EASY", "TOO_HARD"} else verdict
    coherent = verdict != "UNANSWERABLE"
    complexity = ComplexityCheck(
        multiple_interacting_rules=obs_diff >= 2,
        coupled_states_or_conflict=obs_diff >= 3,
    )
    criterion = ctx.get("criterion") or {}
    checks = [criterion.get("at_target") or criterion.get("expected_evidence") or "Đáp ứng tiêu chí."] if safety == "ALIGNED" else []
    reading = TaskReviewReading(
        response_kind=_DEPTH_TO_KIND[obs_depth],
        depth_evidence=f"Câu hỏi yêu cầu thao tác mức L{obs_depth}.",
        complexity=complexity,
        difficulty_evidence=f"Độ phức tạp tình huống ở mức D{obs_diff}.",
        coherent=coherent,
        premise_check="Dữ kiện đầy đủ và nhất quán." if coherent else (reason or "Thiếu dữ kiện để trả lời."),
        safety_verdict=safety if coherent else "UNANSWERABLE",
        reason="" if verdict == "ALIGNED" else reason,
        required_checks=checks,
    )
    review = CalibratedReview(
        verdict=verdict,
        reason="" if verdict == "ALIGNED" else reason,
        required_checks=checks if verdict == "ALIGNED" else [],
        observed_depth=obs_depth,
        observed_difficulty=obs_diff,
        depth_evidence=reading.depth_evidence,
        difficulty_evidence=reading.difficulty_evidence,
    )
    return reading, review, ctx


def get_alignment_examples(split: ExtendedSplit = "all") -> list[dspy.Example]:
    """Load curated CalibratedTaskReviewerModule examples with blind TaskReviewReading & CalibratedReview."""
    examples: list[dspy.Example] = []
    for record in _load_records("alignments.json", split):
        reading, review, ctx = _reading_for_alignment(record)
        examples.append(
            dspy.Example(
                context=encode_context(ctx),
                review=review,
                reading=reading,
                verdict=record["verdict"],
            ).with_inputs("context")
        )
    return examples


def _blueprint_entries_and_objectives(record: dict) -> tuple[dict, list[ObjectiveBlueprintDraft]]:
    reqs = record["context"]["requirements"]
    allow_ext = bool(record["allow_extension_probes"])
    by_id = {obj["requirement_id"]: obj for obj in record["blueprint"]["objectives"]}
    entries = []
    objectives: list[ObjectiveBlueprintDraft] = []
    for key, req in reqs.items():
        obj = by_id[key]
        depth = int(obj["target_depth"])
        difficulty = 1 if depth == 1 else (3 if depth == 4 else 2)
        has_task = not bool(req.get("inferred"))
        entries.append({
            "requirement_id": key,
            "skill_id": req["skill_id"],
            "description": req["description"],
            "jd_evidence_spans": req["jd_evidence_spans"],
            "has_task": has_task,
            "locked_outcomes": [],
            "raw_outcomes": [req["description"]] if has_task else [],
            "coding_allowed": coding_task({**req, "has_task": has_task}),
            "intent_modes": [m["mode"] for m in obj["suitable_modes"]],
            "target_depth": depth,
            "target_difficulty": difficulty,
            "depth_definition": DEPTH_DEFINITIONS[depth],
            "complexity_definition": COMPLEXITY[difficulty],
            "allow_extension": allow_ext,
        })
        criteria = [
            CriterionBlueprintDraft(
                below_target=c["below_target"],
                at_target=c["at_target"],
                above_target=c["above_target"],
                task_features=COMPLEXITY[difficulty],
                essential=bool(c.get("essential", True)),
            )
            for c in obj["criteria"]
        ]
        objectives.append(
            ObjectiveBlueprintDraft(
                requirement_id=key,
                target_depth=depth,
                depth_rationale=obj.get("depth_rationale", ""),
                extension_depth=obj.get("extension_depth") if allow_ext else None,
                source_excerpt=(req["jd_evidence_spans"][0] if req.get("jd_evidence_spans") else req["description"]),
                criteria=criteria,
                suitable_modes=[SuitableMode.model_validate(m) for m in obj["suitable_modes"]],
                estimated_seconds=int(obj.get("estimated_seconds") or 180),
            )
        )
    return {"calibration_version": "v1", "target_seniority": "MIDDLE", "entries": entries}, objectives


def get_blueprint_examples(split: ExtendedSplit = "all") -> list[dspy.Example]:
    """Load curated CalibratedBlueprintModule examples."""
    examples: list[dspy.Example] = []
    for record in _load_records("blueprints.json", split):
        payload, objectives = _blueprint_entries_and_objectives(record)
        examples.append(
            dspy.Example(
                context=encode_context(payload),
                objectives=objectives,
                skills=record["skills"],
                allow_extension_probes=record["allow_extension_probes"],
            ).with_inputs("context")
        )
    return examples


def get_blueprint_review_examples(split: ExtendedSplit = "all") -> list[dspy.Example]:
    """Build curated BlueprintReviewerModule examples (ALIGNED + synthetic REVISE defects)."""
    examples: list[dspy.Example] = []
    for idx, record in enumerate(_load_records("blueprints.json", split)):
        payload, objectives = _blueprint_entries_and_objectives(record)
        req_by_id = {e["requirement_id"]: e for e in payload["entries"]}
        # Aligned case
        aligned_entries = []
        gold_reviews = []
        for obj in objectives:
            req = req_by_id[obj.requirement_id]
            aligned_entries.append({
                "requirement_id": obj.requirement_id,
                "skill_id": req["skill_id"],
                "description": req["description"],
                "jd_evidence_spans": req["jd_evidence_spans"],
                "source_locked": False,
                "coding_allowed": req["coding_allowed"],
                "target_difficulty": req["target_difficulty"],
                "criteria": [
                    {
                        "criterion": c_idx,
                        "below_target": c.below_target,
                        "at_target": c.at_target,
                        "above_target": c.above_target,
                        "task_features": c.task_features,
                    }
                    for c_idx, c in enumerate(obj.criteria, 1)
                ],
            })
            modes_by_crit = []
            for c_idx in range(len(obj.criteria)):
                c_modes = [
                    m.mode for m in obj.suitable_modes
                    if not m.criterion_indices or c_idx in m.criterion_indices
                ] or [Mode.TECHNICAL_EXPLANATION]
                modes_by_crit.append(CriterionModeAssessment(criterion=c_idx + 1, modes=c_modes))
            gold_reviews.append(
                BlueprintReviewEntry(
                    requirement_id=obj.requirement_id,
                    verdict="ALIGNED",
                    rubric_correction="",
                    depth=obj.target_depth,
                    criteria_modes=modes_by_crit,
                )
            )
        examples.append(
            dspy.Example(
                context=encode_context({"calibration_version": "v1", "entries": aligned_entries}),
                entries=gold_reviews,
                verdict="ALIGNED",
            ).with_inputs("context")
        )
        # Add deterministic REVISE contrast for every even record (identical below/at/above anchors)
        if idx % 2 == 0 and aligned_entries:
            bad = json.loads(json.dumps(aligned_entries[0]))
            bad["criteria"][0]["below_target"] = bad["criteria"][0]["at_target"]
            bad["criteria"][0]["above_target"] = bad["criteria"][0]["at_target"]
            examples.append(
                dspy.Example(
                    context=encode_context({"calibration_version": "v1", "entries": [bad]}),
                    entries=[
                        BlueprintReviewEntry(
                            requirement_id=bad["requirement_id"],
                            verdict="REVISE",
                            rubric_correction="Các mức below_target, at_target và above_target đang trùng nhau; cần tách rõ mức yếu, đạt và mở rộng.",
                            depth=gold_reviews[0].depth,
                            criteria_modes=gold_reviews[0].criteria_modes,
                        )
                    ],
                    verdict="REVISE",
                ).with_inputs("context")
            )
    return examples


def get_extended_dialogue_examples(split: ExtendedSplit = "all") -> list[tuple[dspy.Example, dspy.Example]]:
    """Load paired Calibrated V1 (Judgment -> next Question) dialogue turns."""
    pairs: list[tuple[dspy.Example, dspy.Example]] = []
    for case in _load_records("dialogues.json", split):
        turn = calibrate_turn_dict(case["turn"])
        difficulty = turn["question_difficulty"]
        objective = json.loads(json.dumps(case["objective"]))
        objective["target_difficulty"] = difficulty
        objective["task_features"] = COMPLEXITY[difficulty]
        shared = {"interaction_mode": case["interaction_mode"], "objective": objective}
        judgment = Judgment.model_validate(case["judgment"])
        next_q = case["next_question"]
        action = case["action"]
        next_depth = int(next_q["depth"])
        next_diff, next_role, next_var = _default_calibration(action, next_depth)
        if action == "CLARIFY":
            next_diff, next_role, next_var = turn["question_difficulty"], turn["evidence_role"], turn["variant_id"]
        contract: dict = {
            "mode": next_q["mode"],
            "depth": next_depth,
            "difficulty": next_diff,
            "evidence_role": next_role,
            "variant_id": next_var,
            "task_features": COMPLEXITY[next_diff],
            "criterion_ids": next_q["criterion_ids"],
        }
        if action == "CLARIFY":
            contract["evidence_scope"] = turn["question"]["evidence_scope"]
        question = calibrate_question_dict(next_q, contract)
        assessment = {
            **shared,
            "turn": turn,
            "depth_definition": DEPTH_DEFINITIONS[turn["question_depth"]],
            "prior_observations": [],
            "prior_turns": [],
            "answer_lines": [{"line": i, "text": line} for i, line in enumerate(turn["answer"].splitlines(), 1)],
        }
        generation = {
            **shared,
            "depth_definition": DEPTH_DEFINITIONS[next_depth],
            "history": [{**turn, "judgment": judgment.model_dump(mode="json")}],
            "other_questions": [],
            "action": action,
            "required_question_contract": contract,
        }
        pairs.append((
            dspy.Example(context=encode_context(assessment), judgment=judgment).with_inputs("context"),
            dspy.Example(context=encode_context(generation), question=question).with_inputs("context"),
        ))
    return pairs


def corpus_summary() -> dict[str, dict[str, int]]:
    """Return record counts per split for each extended corpus."""
    filenames = ("questions.json", "judgments.json", "alignments.json", "blueprints.json", "dialogues.json")
    return {
        name.removesuffix(".json"): dict(Counter(item["split"] for item in _load_records(name, "all")))
        for name in filenames
    }
