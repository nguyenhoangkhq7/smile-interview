"""Contracts for the opt-in calibration reader, including invalid and legacy records."""
from copy import deepcopy
from itertools import product
import json

import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.calibration import (
    CalibratedBlueprint, CalibratedSnapshot, Variant, read_blueprint, read_snapshot,
)
from adaptive_questioning.evidence.models import Blueprint, Snapshot
from test_depth_difficulty_baseline import BASELINE


def variant(role="TARGET", depth=3, difficulty=5, anchor="Phân tích trình tự thực thi."):
    return dict(variant_id=role.lower(), depth=depth, difficulty=difficulty, evidence_role=role,
                task_features="Hai luồng tăng bộ đếm.", expected_evidence=anchor)


def metadata():
    return dict(calibration_version="v1", seniority=dict(target_seniority="SENIOR", source="USER_CONFIRMED"))


@pytest.fixture
def blueprint():
    data = deepcopy(BASELINE["legacy_snapshot"]["objectives"]["java-task"]["objective"])
    data.update(target_difficulty=5, difficulty_basis="ROLE_SENIORITY", difficulty_rationale="Senior",
                difficulty_profile=dict(scope="Java", constraints=["Đồng thời"], ambiguity="Thứ tự chưa rõ",
                                        autonomy="Tự xác định", technical_complexity="Truy cập đồng thời"))
    criterion, = data["criteria"]
    criterion["variants"] = [
        variant(anchor=criterion["at_target"]),
        variant("DIAGNOSTIC", difficulty=4),
        variant("EXTENSION", depth=4, anchor=criterion["above_target"]),
    ]
    return dict(**metadata(), objectives=[data])


@pytest.fixture
def snapshot(blueprint):
    data = deepcopy(BASELINE["legacy_snapshot"])
    data.update(metadata())
    state = data["objectives"]["java-task"]
    state["objective"] = blueprint["objectives"][0]
    for item in [data["turns"][0], state["evidence_history"][0], state["criterion_results"]["java-c1"]]:
        item.update(question_difficulty=5, evidence_role="TARGET", variant_id="target")
    return data


@pytest.mark.parametrize(("depth", "difficulty"), list(product(range(1, 5), range(1, 6))))
def test_all_twenty_target_pairs_are_legal(depth, difficulty):
    Variant(**variant(depth=depth, difficulty=difficulty)).validate_target(depth, difficulty)


@pytest.mark.parametrize(("key", "value"), [
    ("depth", 0), ("depth", 5), ("depth", True), ("difficulty", 0), ("difficulty", 6),
    ("difficulty", "4"), ("difficulty", False), ("difficulty", 1.5), ("task_features", " "),
])
def test_reject_invalid_coordinates_and_empty_features(key, value):
    with pytest.raises(ValidationError):
        Variant.model_validate(variant() | {key: value})


@pytest.mark.parametrize("case", BASELINE["cases"])
def test_role_must_match_both_axes(case):
    for role in ("TARGET", "DIAGNOSTIC", "EXTENSION"):
        candidate = Variant(**variant(role, case["depth"], case["difficulty"]))
        if role == case["role"]:
            candidate.validate_target(**BASELINE["target"])
        else:
            with pytest.raises(ValueError):
                candidate.validate_target(**BASELINE["target"])


def test_extension_can_change_only_complexity_or_use_l4_stretch():
    Variant(**variant("EXTENSION", 3, 5)).validate_target(3, 4)
    Variant(**variant("EXTENSION", 4, 5)).validate_target(4, 5)
    with pytest.raises(ValueError):
        Variant(**variant("EXTENSION", 3, 5)).validate_target(3, 5)


def test_legacy_shape_and_defaults_are_preserved():
    legacy = BASELINE["legacy_snapshot"]
    loaded = read_snapshot(legacy)
    assert type(loaded) is Snapshot
    assert loaded.model_dump() == Snapshot.model_validate(legacy).model_dump()
    payload = {"objectives": [legacy["objectives"]["java-task"]["objective"]]}
    assert type(read_blueprint(payload)) is Blueprint
    assert "target_difficulty" not in read_blueprint(payload).model_dump()["objectives"][0]


def test_round_trip_and_frozen_targets(blueprint, snapshot):
    bp = read_blueprint(blueprint)
    restored = read_snapshot(snapshot)
    assert isinstance(bp, CalibratedBlueprint)
    assert isinstance(restored, CalibratedSnapshot)
    assert restored.schema_version == 2
    assert restored.objectives["java-task"].objective == bp.objectives[0]
    assert read_blueprint(json.loads(bp.model_dump_json())) == bp
    assert read_snapshot(json.loads(restored.model_dump_json())) == restored
    with pytest.raises(ValidationError):
        bp.objectives[0].target_depth = 1
    with pytest.raises(ValidationError):
        bp.objectives[0].target_difficulty = 1


@pytest.mark.parametrize("key", ["target_depth", "target_difficulty", "difficulty_profile"])
def test_missing_target_metadata(blueprint, key):
    del blueprint["objectives"][0][key]
    with pytest.raises(ValidationError):
        read_blueprint(blueprint)


@pytest.mark.parametrize("version", ["v2", 1, None, ""])
def test_unknown_versions_cannot_fall_back(version, blueprint, snapshot):
    for payload, reader in [(blueprint, read_blueprint), (snapshot, read_snapshot)]:
        payload["calibration_version"] = version
        with pytest.raises(ValidationError):
            reader(payload)
        del payload["calibration_version"]
        with pytest.raises(ValueError):
            reader(payload)


@pytest.mark.parametrize("mutation", ["no_target", "duplicate", "wrong_pair", "wrong_anchor", "not_harder"])
def test_bad_variants_rejected(blueprint, mutation):
    criterion = blueprint["objectives"][0]["criteria"][0]
    variants = criterion["variants"]
    if mutation == "no_target":
        variants.pop(0)
    elif mutation == "duplicate":
        variants.append(variants[-1])
    elif mutation == "wrong_pair":
        variants[1]["difficulty"] = 5
    elif mutation == "wrong_anchor":
        variants[0]["expected_evidence"] = "Định nghĩa một khái niệm."
    else:
        criterion["above_target"] = variants[2]["expected_evidence"] = criterion["at_target"]
    with pytest.raises(ValidationError):
        read_blueprint(blueprint)


@pytest.mark.parametrize("key", ["question_depth", "question_difficulty", "variant_id", "evidence_role"])
@pytest.mark.parametrize("location", ["turn", "history", "result"])
def test_partial_or_corrupt_snapshots_are_not_accepted(snapshot, key, location):
    state = snapshot["objectives"]["java-task"]
    item = {"turn": snapshot["turns"][0], "history": state["evidence_history"][0],
            "result": state["criterion_results"]["java-c1"]}[location]
    del item[key]
    with pytest.raises(ValidationError):
        read_snapshot(snapshot)
    item[key] = {"question_depth": 2, "question_difficulty": 4, "variant_id": "missing",
                 "evidence_role": "DIAGNOSTIC"}[key]
    with pytest.raises(ValidationError):
        read_snapshot(snapshot)


def test_diagnostic_pass_cannot_be_restored_as_a_target_result(snapshot):
    state = snapshot["objectives"]["java-task"]
    turn = snapshot["turns"][0]
    turn["action"] = "SIMPLIFY"
    for item in [turn, state["evidence_history"][0], state["criterion_results"]["java-c1"]]:
        item.update(question_difficulty=4, variant_id="diagnostic", evidence_role="DIAGNOSTIC")
    with pytest.raises(ValidationError, match="independent target"):
        read_snapshot(snapshot)
    state["criterion_results"].clear()
    state["assessment"] = "INSUFFICIENT_EVIDENCE"
    restored = read_snapshot(snapshot)
    assert restored.turns[0].question_difficulty == 4
    assert restored.objectives["java-task"].objective.target_difficulty == 5


def test_jd_limits_need_a_quote_in_the_objective(blueprint):
    objective = blueprint["objectives"][0]
    objective.update(difficulty_basis="JD_CONSTRAINT", difficulty_evidence_spans=["tự xử lý"])
    with pytest.raises(ValidationError):
        read_blueprint(blueprint)
    objective["jd_evidence_spans"] = ["Ứng viên tự xử lý nhiều thành phần tương tác."]
    read_blueprint(blueprint)


def test_legacy_reader_cannot_silently_drop_variants():
    data = deepcopy(BASELINE["legacy_snapshot"])
    obj = data["objectives"]["java-task"]["objective"]
    obj["criteria"][0]["variants"] = [variant()]
    with pytest.raises(ValueError, match="version"):
        read_blueprint({"objectives": [obj]})
    with pytest.raises(ValueError, match="version"):
        read_snapshot(data)


def test_above_requires_independent_extension_in_addition_to_target(snapshot):
    state = snapshot["objectives"]["java-task"]
    state["assessment"] = "DEMONSTRATED_ABOVE_TARGET"
    with pytest.raises(ValidationError, match="extension support"):
        read_snapshot(snapshot)
    extension = dict(turn_id="t2", question_depth=4, evidence_role="EXTENSION", variant_id="extension")
    snapshot["turns"].append(deepcopy(snapshot["turns"][0]) | extension | {"action": "PROBE_DEEPER"})
    snapshot["turns"][-1]["question"]["evidence_scope"] = "separate-case"
    state["evidence_history"].append(state["evidence_history"][0] | extension | {
        "is_extension": True, "performance": "ABOVE", "evidence_scope": "separate-case",
    })
    state["turns_spent"] = 2
    read_snapshot(snapshot)
    snapshot["policy"] = {"allow_extension_probes": False}
    with pytest.raises(ValidationError, match="disabled"):
        read_snapshot(snapshot)


@pytest.mark.parametrize("action", ["ASK_EASIER", "SIMPLIFY", "INCREASE_COMPLEXITY", "PROBE_DEEPER"])
def test_action_must_agree_with_the_frozen_variant(snapshot, action):
    snapshot["turns"][0]["action"] = action
    with pytest.raises(ValidationError):
        read_snapshot(snapshot)


@pytest.mark.parametrize("corruption", [
    "unknown_turn", "duplicate_turn", "wrong_skill", "assisted", "retry",
    "empty_results", "misleading_extension", "unapproved_variant", "duplicate_pending",
])
def test_corrupt_ledger_cannot_be_restored(snapshot, corruption):
    state = snapshot["objectives"]["java-task"]
    turn = snapshot["turns"][0]
    if corruption == "unknown_turn":
        turn["turn_id"] = "other"
    elif corruption == "duplicate_turn":
        snapshot["turns"].append(turn)
    elif corruption == "wrong_skill":
        turn["skill_id"] = "sql"
    elif corruption == "assisted":
        turn["clarifications"] = [{"kind": "HINT", "answer": "Gợi ý"}]
    elif corruption == "retry":
        turn["practice_step"] = "RETRY"
    elif corruption == "empty_results":
        state["criterion_results"].clear()
    elif corruption == "misleading_extension":
        state["objective"]["extension_depth"] = 3
    elif corruption == "unapproved_variant":
        turn["variant_id"] = "another"
    else:
        snapshot["pending_turn"] = turn
    with pytest.raises(ValidationError):
        read_snapshot(snapshot)
