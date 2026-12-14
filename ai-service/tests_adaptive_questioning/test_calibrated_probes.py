"""Deterministic server-generated variants keep every probe legal on L1-L4 x D1-D3."""
from itertools import product

import pytest
from pydantic import ValidationError

from adaptive_questioning.evidence.calibration import Variant, read_blueprint
from adaptive_questioning.evidence.rubric_calibration import deterministic_variants
from test_calibrated_blueprint import Provider, builder, java
from test_evidence_workflow import skill, skill_with_task


@pytest.mark.parametrize("depth,difficulty,enabled", list(product(range(1, 5), range(1, 4), [False, True])))
def test_deterministic_variants_follow_bounds_and_change_only_one_axis(depth, difficulty, enabled):
    ext = min(4, depth + 1) if enabled else None
    variants = deterministic_variants(
        depth=depth,
        difficulty=difficulty,
        extension_depth=ext,
        task_features="Dữ kiện mục tiêu.",
        at_target="Hoàn thành đúng mục tiêu.",
        above_target="Phân tích được đánh đổi và giới hạn.",
        allow_extension=enabled,
    )
    expected = 1 + int(difficulty > 1) + int(depth > 1) + int(enabled) * (1 + int(difficulty < 3))
    assert len(variants) == expected
    assert variants[0].variant_id == "target" and variants[0].evidence_role == "TARGET"
    assert len({v.variant_id for v in variants}) == len(variants)
    for item in variants:
        item.validate_target(depth, difficulty)
        assert item.difficulty_dimensions is None
        assert item.depth == depth or item.difficulty == difficulty
        if item.evidence_role == "EXTENSION":
            assert enabled
        if (item.depth, item.difficulty) == (depth, difficulty) and item.evidence_role == "EXTENSION":
            assert depth == 4


@pytest.mark.parametrize("level", ["Intern", "Senior"])
def test_explicit_basic_ceiling_has_no_probes_even_when_extension_enabled(level):
    provider = Provider()
    row = skill("docker", jd_skill_name="Docker", jd_evidence_spans=["Chỉ cần kiến thức cơ bản về Docker."])
    obj, = builder(level, provider).build([row]).objectives
    assert (obj.target_depth, obj.target_difficulty, obj.extension_depth) == (1, 1, None)
    assert [v["evidence_role"] for v in obj.criteria[0].variants] == ["TARGET"]


def test_published_blueprint_rejects_tampered_variant_axes():
    blueprint = builder("Senior", Provider()).build([java()])
    payload = blueprint.model_dump(mode="json")
    read_blueprint(payload)
    payload["objectives"][0]["criteria"][0]["variants"][1]["difficulty"] = 3
    with pytest.raises(ValidationError):
        read_blueprint(payload)


def test_l1_target_caps_difficulty_at_d2_even_for_senior():
    row = skill_with_task("java", "Giải thích nguyên lý Java Garbage Collector.")
    obj, = builder("Senior", Provider()).build([row]).objectives
    assert obj.target_depth == 1
    assert obj.target_difficulty == 2
    for raw in obj.criteria[0].variants:
        Variant.model_validate(raw).validate_target(obj.target_depth, obj.target_difficulty)
