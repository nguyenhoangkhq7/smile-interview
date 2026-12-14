"""Tests for 2-pass Calibrated V1 blueprint builder, API, caching, prewarm, and shared DB contract."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from adaptive_questioning.evidence.dspy_modules import ObjectiveBlueprintDraft
from adaptive_questioning.evidence.errors import ProviderUnavailableError
from adaptive_questioning.evidence.models import (
    Blueprint,
    BlueprintRequest,
    BlueprintReview,
    ConversationRequest,
    InterviewConfig,
    InterviewOpening,
    Snapshot,
    StartRequest,
)
from adaptive_questioning.evidence.planning import BlueprintBuilder
from adaptive_questioning.evidence.policy_config import InterviewPolicy
from adaptive_questioning.evidence.preparation_cache import PreparationCache
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.seniority import RoleSeniority, resolve_seniority
from adaptive_questioning.evidence.session_planning import plan, rubric_fingerprint
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_calibration_policy import THREE_TIER_LEVELS
from test_depth_difficulty_baseline import BASELINE, FIXTURE
from test_evidence_workflow import ScriptedProvider, skill, skill_with_task


class Provider(ScriptedProvider):
    gap_cause = "CONSTRAINTS"

    def __init__(self):
        super().__init__()
        self.gap_cause = "CONSTRAINTS"
        self.calls = []
        self.corrupt = None

    def blueprint(self, context):
        payload = json.loads(context)
        self.calls.append(deepcopy(payload))
        drafts = []
        for entry in payload["entries"]:
            features = {
                1: "Có sẵn dữ kiện rõ ràng",
                2: "Kết hợp hai quy tắc độc lập",
                3: "Nhiều trạng thái tương tác và xung đột",
            }[min(3, max(1, entry["target_difficulty"]))]
            locked = entry.get("locked_outcomes") or []
            criteria = [
                {
                    "below_target": "Chưa giải thích được nguyên nhân.",
                    "at_target": outcome if locked else f"{features}. Thực hiện đúng yêu cầu {entry['skill_id']}.",
                    "above_target": "Phân tích được giới hạn và đánh đổi.",
                    "task_features": features,
                    "essential": True,
                }
                for outcome in (locked or [entry["description"]])
            ]
            data = {
                "requirement_id": entry["requirement_id"],
                "target_depth": entry["target_depth"],
                "depth_rationale": "Đánh giá theo nhiệm vụ thực tế.",
                "extension_depth": None,
                "source_excerpt": (entry["jd_evidence_spans"][0] if entry.get("jd_evidence_spans") else entry["description"]),
                "criteria": criteria,
                "suitable_modes": [{"mode": entry["intent_modes"][0] if entry.get("intent_modes") else "DEBUGGING"}],
                "estimated_seconds": 160,
            }
            if self.corrupt:
                self.corrupt(data)
            drafts.append(data)
        return drafts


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
        assert criterion.variants[0].expected_evidence == criterion.at_target


def test_basic_scope_locks_both_axes_before_anchors():
    row = skill("java", jd_skill_name="Java", jd_evidence_spans=[BASELINE["jd"]["limited"]])
    provider = Provider()
    obj, = builder("Senior", provider).build([row]).objectives
    assert (obj.target_depth, obj.target_difficulty) == (1, 1)
    assert obj.difficulty_basis == "JD_CONSTRAINT"
    assert obj.difficulty_evidence_spans == [BASELINE["jd"]["limited"]]
    assert provider.calls[0]["entries"][0]["target_difficulty"] == 1


@pytest.mark.parametrize("corrupt", [
    lambda row: row.update(criteria=[]),
    lambda row: row.update(requirement_id="missing-id"),
    lambda row: row.update(suitable_modes=[{"mode": "INVALID_MODE"}]),
])
def test_invalid_draft_falls_back_deterministically_with_zero_failure(corrupt):
    provider = Provider()
    provider.corrupt = corrupt
    bp = builder("Senior", provider, PreparationCache()).build([java()])
    Blueprint.model_validate(bp.model_dump(mode="json"))
    assert bp.objectives[0].target_depth == 3
    assert bp.objectives[0].target_difficulty == 3
    assert len(provider.calls) == 2


def test_calibrated_blueprint_survives_provider_outage_with_zero_failure():
    class DownProvider(Provider):
        def blueprint(self, context):
            raise ProviderUnavailableError("offline", status=503)

    bp = builder("Senior", DownProvider()).build([java(), skill("sql")])
    validated = Blueprint.model_validate(bp.model_dump(mode="json"))
    assert len(validated.objectives) == 2
    assert validated.objectives[0].target_depth == 3
    assert validated.objectives[0].target_difficulty == 3


def test_intern_override_controls_review_extension_and_star_despite_senior_title():
    class ReviewProvider(Provider):
        def blueprint(self, context):
            drafts = super().blueprint(context)
            drafts[0]["extension_depth"] = 2
            return drafts

        def review_blueprint(self, context, keys):
            payload = json.loads(context)
            assert payload["target_seniority"] == "INTERN"
            assert payload["entries"][0]["target_difficulty"] == 1
            return BlueprintReview()

    provider = ReviewProvider()
    rows = [skill("java")]
    opening = InterviewOpening(role_title="Senior Java")
    bp = builder("Intern", provider).build(rows, opening)
    assert bp.objectives[0].target_depth == 1 and bp.objectives[0].target_difficulty == 1
    assert bp.objectives[0].extension_depth == 2
    states, _ = plan(bp, rows, InterviewConfig(include_behavioral_in_mixed=True), opening=opening)
    star = next(s.objective for s in states.values() if s.objective.skill_id == "behavioral_competency")
    assert "đồ án" in star.criteria[0].at_target and star.target_difficulty == 1


def test_dspy_blueprint_module_serializes_without_network():
    provider = Provider()
    builder("Junior", provider).build([java()])
    payload, = provider.calls
    adapter = object.__new__(DSPyAssessmentProvider)
    adapter.blueprint_lm = None
    adapter.blueprint_module = None

    def structured(operation, module, encoded, **kwargs):
        data = json.loads(encoded)
        assert operation == "blueprint"
        return SimpleNamespace(objectives=[ObjectiveBlueprintDraft.model_validate(item) for item in provider.blueprint(encoded)])

    adapter._structured = structured
    draft, = adapter.blueprint(json.dumps(payload, ensure_ascii=False))
    entry = payload["entries"][0]
    assert (entry["target_depth"], entry["target_difficulty"]) == (3, 2)
    assert draft["requirement_id"] == entry["requirement_id"] and draft["estimated_seconds"] == 160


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
    assert star.criteria[0].variants[0].evidence_role == "TARGET"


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
        Blueprint.model_validate(blueprint)
        for extra in [{}, {"blueprint": blueprint, "blueprint_revision": 2}]:
            response = client.post(base + "start", json={**data, **extra, "session_id": "calibrated"})
            assert response.status_code == 200, response.text
            snapshot = response.json()["snapshot"]
            Snapshot.model_validate(snapshot)
            assert snapshot["seniority"] == signal.json()
            state, = snapshot["objectives"].values()
            assert state["objective"] == blueprint["objectives"][0]
        assert len(provider.calls) == 1
        blueprint["objectives"][0]["criteria"][0]["variants"][0]["difficulty"] = 1
        bad = client.post(base + "start", json={**data, "session_id": "invalid", "blueprint": blueprint})
        assert bad.status_code == 422


@pytest.mark.parametrize("change", ["none", "level", "depth", "difficulty", "probe"])
def test_next_prewarm_bound_to_the_rubric_even_when_session_id_is_reused(change):
    engine = EvidenceWorkflow(Provider(), prewarm_next=True)
    request = StartRequest(
        skills=[java()],
        session_id="retry",
        opening=InterviewOpening(),
        calibration_version="v1",
        seniority=resolve_seniority("Senior"),
    )
    started = engine.start(request)
    deferred = engine.converse(ConversationRequest(
        snapshot=started.snapshot,
        message_id=started.snapshot.conversation.message.message_id,
        expected_state_version=started.snapshot.state_version,
        action="SKIP_INTRODUCTION",
        defer_question=True,
    ))
    snap = deferred.snapshot
    key = (snap.session_id, snap.state_version)
    assert engine._prewarmed_next[key].future.result(timeout=5)[0] is not None
    obj = snap.objectives[snap.queue[0]].objective
    if change == "level":
        snap.seniority = resolve_seniority("Junior")
    elif change == "depth":
        snap.objectives[snap.queue[0]].objective = obj.model_copy(update={"target_depth": 2})
    elif change == "difficulty":
        snap.objectives[snap.queue[0]].objective = obj.model_copy(update={"target_difficulty": 2})
    elif change == "probe":
        obj.criteria[0].variants[1] = obj.criteria[0].variants[1].model_copy(update={"task_features": "Một trường hợp mới."})
    turn, _ = engine._consume_prewarmed_next(snap)
    assert (turn is not None) == (change == "none")
    engine.close()


def test_db_fixture_and_version_guard():
    data = json.loads(FIXTURE.with_name("calibrated_v1.json").read_text(encoding="utf-8"))
    assert Blueprint.model_validate(data).objectives[0].target_difficulty == 5
    with pytest.raises(ValidationError):
        BlueprintRequest(skills=[java()], calibration_version=None)
    with pytest.raises(ValidationError):
        StartRequest(skills=[java()], session_id="null", blueprint={**data, "calibration_version": None})
    bp = builder("Intern").build([java()])
    with pytest.raises(ValueError, match="seniority"):
        StartRequest(
            skills=[java()],
            blueprint=bp,
            session_id="conflict",
            seniority=resolve_seniority("", confirmed=RoleSeniority.SENIOR),
            calibration_version="v1",
        )
