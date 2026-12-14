"""Exercise the same HTTP transitions as the grading worker, with no network provider."""
import json

import dspy
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from adaptive_questioning.evidence.errors import ProviderUnavailableError
from adaptive_questioning.evidence.provider import DSPyAssessmentProvider
from adaptive_questioning.evidence.routes import router
from adaptive_questioning.evidence.workflow import EvidenceWorkflow
from test_evidence_workflow import ScriptedProvider, skill


def unavailable(*args, **kwargs):
    raise ProviderUnavailableError(status=503)


class Outage(ScriptedProvider):
    blueprint = question = review_question = judge = staticmethod(unavailable)
    candidate_intent = opening_greeting = session_coaching = staticmethod(unavailable)


def client_for(provider):
    app = FastAPI()
    app.include_router(router)
    app.state.evidence_workflow = EvidenceWorkflow(provider)
    return TestClient(app)


def post(client, operation, payload, status=200):
    response = client.post("/api/v2/interview/" + operation, json=payload)
    assert response.status_code == status, response.text[:800]
    return response.json()


def advance(client, snapshot, operation, **fields):
    return post(client, operation, dict(snapshot=snapshot, expected_state_version=snapshot["state_version"], **fields))


@pytest.mark.parametrize("channel", ["TEXT", "VOICE"])
@pytest.mark.parametrize("prepared", [False, True])
def test_outage_to_completion_and_restart_recovery(channel, prepared):
    skills = [skill(name).model_dump(mode="json") for name in ("postgresql", "redis", "docker")]
    payload = dict(session_id="outage", skills=skills, opening={"role_title": "Developer"},
                   config=dict(max_questions=5, interaction_mode=channel))
    if prepared:
        with client_for(ScriptedProvider()) as healthy:
            payload["blueprint"] = post(healthy, "blueprint", {"skills": skills})
    with client_for(Outage()) as client:
        initial = post(client, "start", payload)["snapshot"]
        assert initial["question_reserve"]
        result = advance(client, initial, "conversation", action="SKIP_INTRODUCTION", defer_question=True,
                         message_id=initial["conversation"]["message"]["message_id"])
        for i in range(5):
            assert result["public"]["awaiting_question"]
            result = advance(client, result["snapshot"], "next-question")
            snapshot = result["snapshot"]
            turn = snapshot["pending_turn"]
            assert turn["local_reserve"]
            assert not result["public"].get("question_reserve")
            result = advance(client, snapshot, "respond", turn_id=turn["turn_id"], defer_question=True,
                             candidate_response=f"Em kiểm tra dữ kiện thứ {i} trong log.")
            assert result["public"]["pending_evaluations"] == i + 1
            assert all(not t["judgment"] for t in result["snapshot"]["turns"])
            assert not any(s["evidence_history"] for s in result["snapshot"]["objectives"].values())
        saved = result["snapshot"]
        assert saved["is_finished"] and saved["termination_reason"] == "QUESTION_BUDGET"
        assert len({t["question"]["text"] for t in saved["turns"]}) == 5
        assert len({t["objective_id"] for t in saved["turns"][:3]}) == 3
        post(client, "resume-evaluation", saved, 503)

    provider = ScriptedProvider()
    original = provider.judge
    seen = []

    def judge(context):
        data = json.loads(context)
        assert all(p["answer"] in seen for p in data["prior_turns"])
        seen.append(data["turn"]["answer"])
        return original(context)

    provider.judge = judge
    with client_for(provider) as restarted:
        for count in reversed(range(5)):
            result = post(restarted, "resume-evaluation", saved)
            assert result["public"].get("pending_evaluations", 0) == count
            assert result["snapshot"]["state_version"] == saved["state_version"] + 1
            saved = result["snapshot"]
            assert saved["is_finished"]
        assert seen == [t["answer"] for t in saved["turns"]]
        assert all(t["judgment"] and not t.get("evaluation_pending") for t in saved["turns"])
        assert sum(s["turns_spent"] for s in saved["objectives"].values()) == 5
        assert sum(len(s["evidence_history"]) for s in saved["objectives"].values()) == 5
        post(restarted, "resume-evaluation", saved, 422)


def test_http_503_in_dspy_after_a_valid_turn_keeps_previous_evidence(monkeypatch):
    provider = DSPyAssessmentProvider(lm=dspy.utils.DummyLM([]), compiled_dir=None)
    attempts = []

    def send(**kwargs):
        attempts.append(1)
        httpx.Response(503, request=httpx.Request("POST", "https://model.invalid")).raise_for_status()

    monkeypatch.setattr("adaptive_questioning.evidence.provider.sleep", lambda _: None)
    provider.judge_module = provider.candidate_intent_module = send
    with client_for(ScriptedProvider()) as up, client_for(provider) as down:
        payload = dict(session_id="mid-outage", skills=[skill(n).model_dump(mode="json") for n in ("sql", "redis")],
                       config=dict(max_questions=2, max_questions_per_objective=1))
        first = post(up, "start", payload)["snapshot"]
        second = advance(up, first, "respond", turn_id=first["pending_turn"]["turn_id"],
                         candidate_response="Em đọc log.")["snapshot"]
        intent = post(down, "candidate-intent", dict(session_id="mid-outage", question="Redis?",
                                                     candidate_response="Em kiểm tra TTL."))
        assert intent == {"intent": "ANSWER"}
        result = advance(down, second, "respond", turn_id=second["pending_turn"]["turn_id"],
                         candidate_response="Em kiểm tra TTL.", defer_question=True)
        assert len(attempts) >= 2
        assert result["public"]["is_finished"] and result["public"]["pending_evaluations"] == 1
        recovered = post(up, "resume-evaluation", result["snapshot"])
        assert recovered["snapshot"]["turns"][0] == second["turns"][0]
        assert recovered["snapshot"]["turns"][1]["judgment"]
        assert not recovered["public"].get("pending_evaluations")


def test_expiry_keeps_deferred_answers_for_later_grading():
    with client_for(Outage()) as down, client_for(ScriptedProvider()) as up:
        initial = post(down, "start", dict(session_id="expired", skills=[skill().model_dump(mode="json")]))["snapshot"]
        result = advance(down, initial, "respond", turn_id=initial["pending_turn"]["turn_id"],
                         candidate_response="Em kiểm tra chỉ mục.", defer_question=True)
        finished = post(down, "expire", result["snapshot"])
        assert finished["public"]["pending_evaluations"] == 1
        assert finished["snapshot"]["termination_reason"] == "TIME_BUDGET"
        assert not finished["snapshot"].get("question_reserve")
        recovered = post(up, "resume-evaluation", finished["snapshot"])
        assert recovered["snapshot"]["termination_reason"] == "TIME_BUDGET"
        assert recovered["snapshot"]["turns"][0]["judgment"]


def test_bad_judge_after_retries_defers_without_fabricating_evidence():
    provider = ScriptedProvider()
    provider.invalid_quote = True
    with client_for(provider) as client:
        payload = dict(session_id="invalid", skills=[skill().model_dump(mode="json")], config=dict(max_questions=1))
        snapshot = post(client, "start", payload)["snapshot"]
        result = advance(client, snapshot, "respond", turn_id=snapshot["pending_turn"]["turn_id"],
                         defer_question=True, candidate_response="Em sẽ đọc log.")
        assert result["public"]["pending_evaluations"] == 1
        assert result["public"]["is_finished"]
        assert result["snapshot"]["turns"][0]["judgment"] is None


if __name__ == "__main__":
    # Line-delimited test bridge used only by EvidencePersistenceTest with OUTAGE_TEST_PYTHON set.
    import sys

    with client_for(Outage()) as down, client_for(ScriptedProvider()) as up:
        for line in sys.stdin:
            operation, payload = json.loads(line)
            if operation == "start":
                payload["skills"] = [skill(name).model_dump(mode="json") for name in ("postgresql", "redis")]
            client = up if operation == "resume-evaluation" else down
            print(json.dumps(post(client, operation, payload)), flush=True)
