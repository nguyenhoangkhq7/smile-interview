"""Curated interview examples adapted to Pure Calibrated V1 DSPy contracts."""
import json
from pathlib import Path
from typing import Literal

import dspy

from adaptive_questioning.evidence.depth import DEPTH_DEFINITIONS
from adaptive_questioning.evidence.difficulty import COMPLEXITY, deterministic_profile, deterministic_variants
from adaptive_questioning.evidence.models import Criterion, Judgment, Objective, Question, SuitableMode, Turn
from adaptive_questioning.evidence.provider import encode_context

Split = Literal["all", "train", "dev", "val"]
CORPUS_PATH = Path(__file__).with_name("examples.json")


def _default_calibration(action: str, depth: int) -> tuple[int, str, str]:
    role = "DIAGNOSTIC" if action in {"ASK_EASIER", "SIMPLIFY"} else (
        "EXTENSION" if action in {"PROBE_DEEPER", "INCREASE_COMPLEXITY"} else "TARGET"
    )
    difficulty = 1 if (depth == 1 or role == "DIAGNOSTIC") else (3 if (depth == 4 or role == "EXTENSION") else 2)
    return difficulty, role, f"{role.lower()}:L{depth}:D{difficulty}"


def corpus_records(kind: str, split: Split = "all") -> list[dict]:
    if kind not in {"questions", "judgments"}:
        raise ValueError("Unknown example kind")
    if split not in {"all", "train", "dev", "val"}:
        raise ValueError("Unknown dataset split")
    records = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))[kind]
    if split == "train":
        return records[:14]
    return records[14:] if split in {"dev", "val"} else records


def calibrate_turn_dict(turn: dict) -> dict:
    cleaned = {k: v for k, v in turn.items() if k != "difficulty"}
    depth = int(cleaned.get("question_depth") or 2)
    action = str(cleaned.get("action") or "INITIAL")
    difficulty, role, variant_id = _default_calibration(action, depth)
    cleaned.setdefault("question_difficulty", difficulty)
    cleaned.setdefault("evidence_role", role)
    cleaned.setdefault("variant_id", variant_id)
    question = cleaned.get("question")
    if isinstance(question, dict):
        cleaned["question"] = {k: v for k, v in question.items() if k not in {"mode", "depth"}}
    return Turn.model_validate(cleaned).model_dump(mode="json")


def calibrate_question_dict(q: dict, contract: dict) -> Question:
    return Question.model_validate({
        **q,
        "mode": contract["mode"],
        "depth": contract["depth"],
        "difficulty": contract["difficulty"],
        "evidence_role": contract["evidence_role"],
        "variant_id": contract["variant_id"],
        "criterion_ids": contract["criterion_ids"],
    })


def _calibrated_objective_prompt(obj: dict, mode: str, difficulty: int) -> dict:
    target_depth = int(obj.get("target_depth") or 2)
    raw_criteria = []
    for c in obj.get("criteria", []):
        at_text = c.get("at_target") or c.get("expected_evidence") or c.get("description") or "Đạt mục tiêu"
        above_text = c.get("above_target") or f"Mở rộng nâng cao cho: {at_text}"
        variants = deterministic_variants(
            depth=target_depth,
            difficulty=difficulty,
            extension_depth=obj.get("extension_depth"),
            at_target=at_text,
            above_target=above_text,
            task_features=COMPLEXITY[difficulty],
            allow_extension=obj.get("extension_depth") is not None,
        )
        raw_criteria.append(Criterion(
            criterion_id=c["criterion_id"],
            expected_evidence=c.get("expected_evidence") or at_text,
            below_target=c.get("below_target") or f"Chưa đạt: {at_text}",
            at_target=at_text,
            above_target=above_text,
            essential=bool(c.get("essential", True)),
            variants=variants,
        ))
    built = Objective(
        objective_id=obj.get("objective_id") or f"{obj['skill_id']}-obj",
        requirement_id=(obj.get("objective_id") or obj["skill_id"]) + "-requirement",
        skill_id=obj["skill_id"],
        claim=obj["claim"],
        target_depth=target_depth,
        depth_basis="CURATED_TASK",
        depth_rationale="Depth assigned from the task, not CV proficiency",
        extension_depth=obj.get("extension_depth"),
        target_difficulty=difficulty,
        difficulty_basis="UNKNOWN_FALLBACK",
        difficulty_rationale="Curated dataset difficulty calibration",
        difficulty_profile=deterministic_profile(obj["claim"], difficulty),
        criteria=raw_criteria,
        suitable_modes=[SuitableMode(mode=mode)],
    )
    dumped = built.model_dump(
        mode="json",
        exclude={
            "requirement_id", "objective_id", "depth_basis", "depth_rationale",
            "depth_evidence_spans", "requirement_kind", "jd_evidence_spans",
            "suitable_modes", "estimated_seconds", "difficulty_basis", "difficulty_rationale",
            "difficulty_evidence_spans", "difficulty_profile",
        },
    )
    for c in dumped["criteria"]:
        c.pop("variants", None)
    dumped["task_features"] = COMPLEXITY[difficulty]
    return dumped


def _context(record: dict) -> tuple[str, dict]:
    context = json.loads(json.dumps(record["context"]))
    if "turn" in context:
        turn = calibrate_turn_dict(context["turn"])
        context["turn"] = turn
        mode = turn["mode"]
        difficulty = turn["question_difficulty"]
        context["depth_definition"] = DEPTH_DEFINITIONS[turn["question_depth"]]
        context["answer_lines"] = [
            {"line": index, "text": line}
            for index, line in enumerate((turn.get("answer") or "").splitlines(), start=1)
        ]
    else:
        contract = dict(context["required_question_contract"])
        action = str(context.get("action") or "INITIAL")
        depth = int(contract["depth"])
        difficulty, role, variant_id = _default_calibration(action, depth)
        contract.setdefault("difficulty", difficulty)
        contract.setdefault("evidence_role", role)
        contract.setdefault("variant_id", variant_id)
        contract.setdefault("task_features", COMPLEXITY[difficulty])
        context["required_question_contract"] = contract
        context["depth_definition"] = DEPTH_DEFINITIONS[depth]
        mode = contract["mode"]
    context["objective"] = _calibrated_objective_prompt(context["objective"], mode, difficulty)
    if "cv_evidence" in context and "source_context" in record:
        source_lines = record["source_context"].replace("\\n", "\n").splitlines()
        prefix = "- Bằng chứng nguyên văn từ CV:"
        context["cv_evidence"] = [
            line.split(prefix, 1)[1].strip().strip('"')
            for line in source_lines if prefix in line
        ]
    return encode_context(context), context


def get_gold_question_examples(split: Split = "all") -> list[dspy.Example]:
    examples: list[dspy.Example] = []
    for record in corpus_records("questions", split):
        encoded, ctx = _context(record)
        question = calibrate_question_dict(record["question"], ctx["required_question_contract"])
        examples.append(dspy.Example(context=encoded, question=question).with_inputs("context"))
    examples.extend(question for _, question in dialogue_examples(split))
    return examples


def get_gold_judge_examples(split: Split = "all") -> list[dspy.Example]:
    examples: list[dspy.Example] = []
    for record in corpus_records("judgments", split):
        encoded, _ = _context(record)
        judgment = Judgment.model_validate(record["judgment"])
        examples.append(dspy.Example(context=encoded, judgment=judgment).with_inputs("context"))
    examples.extend(judge for judge, _ in dialogue_examples(split))
    return examples


def dialogue_examples(split: Split) -> list[tuple[dspy.Example, dspy.Example]]:
    """Keep paired Judge -> next Question responses on the same side of the split."""
    records = json.loads(CORPUS_PATH.with_name("dialogue_examples.json").read_text(encoding="utf-8"))
    pairs: list[tuple[dspy.Example, dspy.Example]] = []
    for case in records:
        if split != "all" and case["split"] != ("dev" if split == "val" else split):
            continue
        turn = calibrate_turn_dict(case["turn"])
        difficulty = turn["question_difficulty"]
        objective = _calibrated_objective_prompt(case["objective"], turn["mode"], difficulty)
        shared = dict(interaction_mode=case["interaction_mode"], objective=objective)
        judge = Judgment.model_validate(case["judgment"])
        next_q_raw = case["next_question"]
        action = case["action"]
        next_depth = int(next_q_raw["depth"])
        next_diff, next_role, next_var = _default_calibration(action, next_depth)
        if action == "CLARIFY":
            next_diff, next_role, next_var = turn["question_difficulty"], turn["evidence_role"], turn["variant_id"]
        contract = dict(
            mode=next_q_raw["mode"],
            depth=next_depth,
            difficulty=next_diff,
            evidence_role=next_role,
            variant_id=next_var,
            task_features=COMPLEXITY[next_diff],
            criterion_ids=next_q_raw["criterion_ids"],
        )
        if action == "CLARIFY":
            contract["evidence_scope"] = turn["question"]["evidence_scope"]
        question = calibrate_question_dict(next_q_raw, contract)
        assessment = dict(
            shared,
            turn=turn,
            depth_definition=DEPTH_DEFINITIONS[turn["question_depth"]],
            prior_observations=[],
            prior_turns=[],
            answer_lines=[{"line": 1, "text": turn["answer"]}],
        )
        generation = dict(
            shared,
            depth_definition=DEPTH_DEFINITIONS[next_depth],
            history=[dict(turn, judgment=judge.model_dump(mode="json"))],
            other_questions=[],
            action=action,
            required_question_contract=contract,
        )
        pairs.append((
            dspy.Example(context=encode_context(assessment), judgment=judge).with_inputs("context"),
            dspy.Example(context=encode_context(generation), question=question).with_inputs("context"),
        ))
    return pairs
