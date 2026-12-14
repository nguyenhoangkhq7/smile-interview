"""Tests for simplified 3-tier calibrated blueprint builder, API and shared DB contract."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from adaptive_questioning.evidence.calibration import read_blueprint, read_snapshot
from adaptive_questioning.evidence.dspy_modules import CalibratedQuestion
from adaptive_questioning.evidence.errors import ProviderUnavailableError
from adaptive_questioning.evidence.models import (
    BlueprintRequest, InterviewConfig, InterviewOpening, StartRequest, TaskMinimum,
)
from adaptive_questioning.evidence.planning import BlueprintBuilder, plan, rubric_fingerprint
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.preparation_cache import PreparationCache
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.rubric_calibration import Rubric
from adaptive_questioning.evidence.seniority import RoleSeniority, resolve_seniority
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_calibration_policy import THREE_TIER_LEVELS
from test_depth_difficulty_baseline import BASELINE, FIXTURE
from test_evidence_workflow import ScriptedProvider, skill, skill_with_task


class Provider(ScriptedProvider):
    gap_cause = "CONSTRAINTS"

    def judge(self, context):
        judgment = super().judge(context)
        if self.performance == "BELOW":
            judgment.gap_cause = self.gap_cause
        return judgment

    def __init__(self):
        super().__init__()
        self.calls = []
        self.corrupt = None

    def question(self, context):
        question = super().question(context)
        contract = json.loads(context)["required_question_contract"]
        return CalibratedQuestion(
            **question.model_dump(),
            difficulty=contract["difficulty"],
            evidence_role=contract["evidence_role"],
            variant_id=contract["variant_id"],
        )

    def review_question(self, context):
        contract = json.loads(context)["variant_contract"]
        return dict(
            verdict="ALIGNED",
            observed_depth=contract["depth"],
            observed_difficulty=min(3, max(1, contract["difficulty"])),
            depth_evidence="Phân tích lỗi",
            difficulty_evidence=contract["task_features"],
            required_checks=[contract["expected_evidence"]],
        )

    def calibrate_rubrics(self, context):
        self.calls.append(deepcopy(context))
        return [self.draft(row) for row in context["entries"].values()]

    def draft(self, row):
        obj = row["scaffold"]
        depth, difficulty = obj["target_depth"], obj["target_difficulty"]
        features = {
            1: "Có sẵn dữ kiện rõ ràng",
            2: "Kết hợp hai quy tắc độc lập",
            3: "Nhiều trạng thái tương tác và xung đột",
        }[min(3, max(1, difficulty))]
        anchors = []
        for criterion in obj["criteria"]:
            target = criterion["at_target"] if row["locked_minimum"] else f'{features}. {criterion["at_target"]}'
            anchors.append(dict(
                criterion_id=criterion["criterion_id"],
                task_features=features,
                at_target=target,
                below_target="Chưa giải thích được nguyên nhân.",
                above_target="Phân tích được giới hạn và đánh đổi.",
            ))
        data = dict(
            requirement_id=obj["requirement_id"],
            anchors=anchors,
            estimated_seconds=160,
        )
        if self.corrupt:
            self.corrupt(data)
        return Rubric.model_validate(data)


def builder(level, provider=None, cache=None):
    return BlueprintBuilder(provider or Provider(), cache=cache, seniority=resolve_seniority(level))


def java():
    return skill_with_task("java", BASELINE["jd"]["task"])


@pytest.mark.parametrize("row", THREE_TIER_LEVELS)
def test_fixed_task_and_ambiguous_skill_across_levels(row):
    target = builder(row["title"])
    explicit, = target.build([java()]).objectives
    generic, = target.build([skill("java")]).objectives
    assert (explicit.target_depth, explicit.target_difficulty) == (3, row["difficulty"])
    assert (generic.target_depth, generic.target_difficulty) == (row["fallback_depth"], row["difficulty"])
    for obj in [explicit, generic]:
        assert obj.estimated_seconds == 160
        criterion, = obj.criteria
        assert criterion.variants[0]["expected_evidence"] == criterion.at_target
        assert all("difficulty_dimensions" not in v for v in criterion.variants)


def test_basic_scope_locks_both_axes_before_anchors():
    row = skill("java", jd_skill_name="Java", jd_evidence_spans=[BASELINE["jd"]["limited"]])
    provider = Provider()
    obj, = builder("Senior", provider).build([row]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (1, 1)
    assert obj.difficulty_basis == "JD_CONSTRAINT"
    assert obj.difficulty_evidence_spans == [BASELINE["jd"]["limited"]]
    assert provider.calls[0]["entries"]["java:inferred"]["scaffold"]["target_difficulty"] == 1


@pytest.mark.parametrize("corrupt", [
    lambda row: row.update(depth=1),
    lambda row: row.update(difficulty=1),
    lambda row: row["anchors"][0].update(criterion_id="other"),
    lambda row: row.update(anchors=[]),
    lambda row: row["anchors"][0].update(below_target=row["anchors"][0]["at_target"]),
])
def test_invalid_calibration_falls_back_deterministically_with_zero_failure(corrupt):
    provider = Provider()
    provider.corrupt = corrupt
    bp = builder("Senior", provider, PreparationCache()).build([java()])
    read_blueprint(bp.model_dump(mode="json"))
    assert bp.objectives[0].target_depth == 3
    assert bp.objectives[0].target_difficulty == 3
    assert len(provider.calls) == 2


def test_calibrated_blueprint_survives_provider_outage_with_zero_failure():
    class DownProvider(Provider):
        def blueprint(self, context):
            raise ProviderUnavailableError("offline", status=503)

        def calibrate_rubrics(self, context):
            raise ProviderUnavailableError("offline", status=503)

    bp = builder("Senior", DownProvider()).build([java(), skill("sql")])
    validated = read_blueprint(bp.model_dump(mode="json"))
    assert len(validated.objectives) == 2
    assert validated.objectives[0].target_depth == 3
    assert validated.objectives[0].target_difficulty == 3


def test_verified_task_minimum_survives_repair_and_fallback():
    provider = Provider()
    minimum = "Chỉ ra nguyên nhân lỗi của Java Collections."

    def minima(context):
        key, = json.loads(context)["requirements"]
        return [TaskMinimum(
            requirement_id=key,
            depth=3,
            depth_rationale="Phân tích lỗi.",
            outcomes=[dict(action=BASELINE["jd"]["task"], source=BASELINE["jd"]["task"],
                           evidence=minimum, modes=["DEBUGGING"])],
        )]

    provider.prepare_task_minima = minima
    provider.corrupt = lambda row: row["anchors"][0].update(at_target="Yêu cầu thêm kiến thức SQL.")
    fallback_obj, = builder("Senior", provider).build([java()]).objectives
    assert fallback_obj.criteria[0].at_target == minimum
    assert fallback_obj.criteria[0].variants[0]["expected_evidence"] == minimum
    assert "locked JD minimum" in next(iter(provider.calls[-1]["corrections"].values()))
    provider.corrupt = None
    obj, = builder("Senior", provider).build([java()]).objectives
    assert obj.criteria[0].at_target == minimum
    assert obj.criteria[0].variants[0]["expected_evidence"] == minimum


def test_intern_override_controls_review_extension_and_star_despite_senior_title():
    class ReviewProvider(Provider):
        def blueprint(self, context):
            result = super().blueprint(context)
            result.objectives[0].extension_depth = 2
            return result

        def review_blueprint(self, context, keys):
            payload = json.loads(context)
            assert payload["fallback_depth"] == 1
            assert payload["calibration_targets"][keys[0]]["target_depth"] == 1
            return {}

    provider = ReviewProvider()
    rows = [skill("java")]
    opening = InterviewOpening(role_title="Senior Java")
    bp = builder("Intern", provider).build(rows, opening)
    assert bp.objectives[0].target_depth == 1 and bp.objectives[0].target_difficulty == 1
    assert bp.objectives[0].extension_depth == 2
    states, _ = plan(bp, rows, InterviewConfig(include_behavioral_in_mixed=True), opening=opening)
    star = next(s.objective for s in states.values() if s.objective.skill_id == "behavioral_competency")
    assert "đồ án" in star.criteria[0].at_target and star.target_difficulty == 1


def test_dspy_calibration_contract_serializes_both_axes_without_network():
    provider = Provider()
    builder("Junior", provider).build([java()])
    context, = provider.calls
    adapter = object.__new__(DSPyAssessmentProvider)
    adapter.blueprint_lm = None

    def structured(operation, module, encoded, **kwargs):
        data = json.loads(encoded)
        assert operation == "blueprint.calibrate"
        assert "rubrics" in module.signature.output_fields
        return SimpleNamespace(rubrics=[row.model_dump() for row in provider.calibrate_rubrics(data)])

    adapter._structured = structured
    draft, = adapter.calibrate_rubrics(context)
    key, entry = next(iter(context["entries"].items()))
    assert (entry["scaffold"]["target_depth"], entry["scaffold"]["target_difficulty"]) == (3, 2)
    assert draft.requirement_id == key and draft.estimated_seconds == 160


def test_cache_bound_to_level_and_standard_not_candidate_history():
    cache, provider = PreparationCache(), Provider()
    target = builder("Senior", provider, cache)
    first = target.build([java()])
    second = target.build([java().model_copy(update={"cv_evidence_spans": ["Intern"], "context_job": "Intern"})])
    assert second == first and len(provider.calls) == 1
    junior = builder("Junior", provider, cache).build([java()])
    assert len(provider.calls) == 2
    assert rubric_fingerprint(junior.objectives[0]) != rubric_fingerprint(first.objectives[0])
    changed = first.objectives[0].model_copy(update={"target_difficulty": 2})
    assert rubric_fingerprint(changed) != rubric_fingerprint(first.objectives[0])


def test_multi_batch_matches_singles_and_star_fallback_has_own_pair():
    target = builder("Senior")
    rows = [skill(f"skill{i}") for i in range(5)]
    blueprint = target.build(rows)
    assert blueprint.objectives == [target.build([row]).objectives[0] for row in rows]
    states, _ = plan(blueprint, rows, InterviewConfig(include_behavioral_in_mixed=True), InterviewPolicy())
    star = next(s.objective for s in states.values() if s.objective.skill_id == "behavioral_competency")
    assert (star.target_depth, star.target_difficulty) == (2, 3)
    assert all("difficulty_dimensions" not in item for item in star.criteria[0].variants)
    assert star.criteria[0].variants[0]["evidence_role"] == "TARGET"


@pytest.mark.parametrize("jd", ["Vị trí: Senior Java Developer", "Yêu cầu: 5 năm kinh nghiệm lập trình Java"])
def test_api_prewarm_start_and_published_reuse(jd):
    provider = Provider()
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(provider, preparation_cache=PreparationCache())
    base = "/api/v2/interview/"
    with TestClient(app) as client:
        signal = client.post(base + "seniority", json={"role_title": "Backend", "jd": jd})
        assert signal.json()["target_seniority"] == "SENIOR"
        data = dict(skills=[java().model_dump(mode="json")], calibration_version="v1", seniority=signal.json())
        response = client.post(base + "blueprint", json=data)
        assert response.status_code == 200, response.text
        blueprint = response.json()
        read_blueprint(blueprint)
        for extra in [{}, {"blueprint": blueprint, "blueprint_revision": 2}]:
            response = client.post(base + "start", json={**data, **extra, "session_id": "calibrated"})
            assert response.status_code == 200, response.text
            snapshot = response.json()["snapshot"]
            read_snapshot(snapshot)
            assert snapshot["blueprint_seniority"] == signal.json()
            state, = snapshot["objectives"].values()
            assert state["objective"] == blueprint["objectives"][0]
        assert len(provider.calls) == 1
        blueprint["objectives"][0]["criteria"][0]["variants"][0]["difficulty"] = 1
        bad = client.post(base + "start", json={**data, "session_id": "invalid", "blueprint": blueprint})
        assert bad.status_code == 422


@pytest.mark.parametrize("change", ["none", "level", "depth", "difficulty", "probe"])
def test_question_prewarm_bound_to_the_rubric_even_when_session_id_is_reused(change):
    engine = EvidenceWorkflow(Provider(), prewarm_q1=True)
    request = StartRequest(
        skills=[java()],
        session_id="retry",
        opening=InterviewOpening(),
        calibration_version="v1",
        seniority=resolve_seniority("Senior"),
    )
    snapshot = engine.start(request).snapshot
    assert engine._prewarmed_q1["retry"].future.result(timeout=5) is not None
    obj = snapshot.objectives[snapshot.queue[0]].objective
    if change == "level":
        snapshot.blueprint_seniority = resolve_seniority("Junior")
    elif change == "depth":
        obj.target_depth = 2
    elif change == "difficulty":
        obj.target_difficulty = 2
    elif change == "probe":
        obj.criteria[0].variants[1]["task_features"] = "Một trường hợp mới."
    assert (engine._consume_prewarmed_q1(snapshot) is not None) == (change == "none")


def test_db_fixture_and_version_guard():
    data = json.loads(FIXTURE.with_name("calibrated_v1.json").read_text(encoding="utf-8"))
    assert read_blueprint(data).objectives[0].target_difficulty == 5
    with pytest.raises(ValidationError):
        BlueprintRequest(skills=[java()], calibration_version="v1")
    with pytest.raises(ValidationError):
        BlueprintRequest(skills=[java()], calibration_version=None)
    with pytest.raises(ValidationError):
        StartRequest(skills=[java()], session_id="null", blueprint={**data, "calibration_version": None})
    bp = builder("Intern").build([java()])
    request = StartRequest(
        skills=[java()],
        blueprint=bp,
        session_id="conflict",
        seniority=resolve_seniority("", confirmed=RoleSeniority.SENIOR),
        calibration_version="v1",
    )
    with pytest.raises(ValueError, match="seniority"):
        EvidenceWorkflow(Provider()).start(request)
