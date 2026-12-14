"""Regressions for the task-conditioned Module 1 score."""
import json
import os
from urllib.request import Request, urlopen

import numpy as np
import pytest
import torch
from torch_geometric.data import HeteroData

from matching_cv.app.services.task_similarity import Task, TaskGraph, _matched_roles, _tasks, score_tasks


NAMES = [(0, ["Python"]), (1, ["SQL"])]
JOINT_JD = "Responsibilities:\nUse Python to automate scheduled SQL queries."
LIST_JD = "Requirements:\nRequired skills: Python, SQL."
CV_A = "Skills: Python, SQL.\nProject: Wrote a Python script to execute scheduled SQL queries every night."
CV_B = ("Skills: Python, SQL.\nProject: Wrote a Python script to rename files every night."
        "\nProject: Wrote SQL queries for a monthly report.")


@pytest.mark.parametrize("text", [
    LIST_JD,
    CV_B,
    "Used Python for automated file renaming and SQL for reporting.",
    "Used Python to automate file cleanup and wrote SQL reports.",
    "Dùng Python để xử lý tệp và SQL để tạo báo cáo.",
    "Use either Python or SQL to automate reports.",
    "Never used Python to automate SQL queries.",
    "Technical skills: test automation in Python, SQL.",
])
def test_independent_or_unverified_mentions_do_not_create_joint_tasks(text):
    assert _tasks(text, NAMES) == []


@pytest.mark.parametrize("text", [JOINT_JD, CV_A, "Dùng Python để tự động hóa truy vấn SQL."])
def test_joint_tasks_have_both_incident_skills(text):
    assert [task.skills for task in _tasks(text, NAMES)] == [frozenset({0, 1})]


STACK_NAMES = [(0, ["Node.js", "NestJS"]), (1, ["React"]), (2, ["Next.js"]), (3, ["WebSocket"])]
STACK_JD = "Design and build features spanning our Node.js/NestJS backend and React/Next.js frontend."


def test_fullstack_task_binds_the_two_roles_to_one_wrapped_project_bullet():
    text = ("Experience\n• Built a tracking feature end to end (NestJS + WebSocket backend,\n"
            "React frontend), adopted by\n1,200 drivers.\n• Used SQL for reporting.")
    req, = _tasks(STACK_JD, STACK_NAMES)
    ev, = _tasks(text, STACK_NAMES)
    assert ev.text in text
    assert ev.text.endswith("1,200 drivers")
    assert _matched_roles(req, ev) == {"backend": ["nestjs"], "frontend": ["react"]}


@pytest.mark.parametrize("text, supported", [
    ("Built an application using NestJS and React.", True),
    ("Built an application with React backend and NestJS frontend.", False),
    ("Built the NestJS backend. Built a separate React frontend.", False),
    ("Skills: NestJS, React.", False),
    ("Never built features spanning a NestJS backend and React frontend.", False),
])
def test_stack_task_requires_grounded_evidence_in_one_action(text, supported):
    req, = _tasks(STACK_JD, STACK_NAMES)
    assert any(_matched_roles(req, ev) is not None for ev in _tasks(text, STACK_NAMES)) == supported


def test_duplicate_requirement_and_nested_alias():
    text = "Use Python to query SQL Server.\nUse Python to query SQL Server."
    tasks = _tasks(text, [*NAMES, (2, ["SQL Server"])])
    assert [task.skills for task in tasks] == [frozenset({0, 2})]


def test_shared_skill_importance_is_distributed_across_joint_requirements(monkeypatch):
    graph = HeteroData()
    graph["skill"].x = torch.eye(3)
    graph["skill"].canonical_ids = ["python", "sql", "git"]
    graph["resume", "has_skill", "skill"].edge_index = torch.tensor([[0, 0], [0, 1]])
    job_edges = graph["job", "requires_skill", "skill"]
    job_edges.edge_index = torch.tensor([[0, 0, 0], [0, 1, 2]])
    job_edges.edge_attr = torch.tensor([1.0, 1.0, 2.0])
    req1 = Task("Use Python to run SQL queries", frozenset({0, 1}))
    req2 = Task("Generate SQL reports using Python", frozenset({0, 1}))
    monkeypatch.setattr("matching_cv.app.services.task_similarity.semantic_embedding_service.encode_unique_texts",
                        lambda texts: {text: np.array([1, 0, 0], dtype=np.float32) for text in texts})
    for evidence, expected in [([], 0.725), ([req1], 0.85)]:
        score, rows = score_tasks(TaskGraph([req1, req2], evidence), graph, torch.eye(3), 0.8)
        assert score == pytest.approx(expected)
        assert [row.importance_share for row in rows] == [0.25, 0.25]


@pytest.mark.skipif(os.getenv("RUN_MODULE1_LIVE") != "1", reason="requires running configured Module 1 API")
def test_real_api_ranks_joint_evidence_only_when_required():
    from app.ai_runtime import TOKEN_HEADER, key_bytes, machine_token

    headers = {"Content-Type": "application/json", TOKEN_HEADER: machine_token(key_bytes())}

    def match(cv, jd):
        body = json.dumps({"cv_text": cv, "jd_text": jd}).encode()
        request = Request("http://localhost:8000/api/v1/match", data=body,
                          headers=headers)
        with urlopen(request, timeout=360) as response:
            result = json.load(response)
        assert {s["skill_id"] for s in result["cv_skills"]} == {"python", "sql"}
        assert {s["skill_id"] for s in result["jd_skills"]} == {"python", "sql"}
        return result

    a, b = match(CV_A, JOINT_JD), match(CV_B, JOINT_JD)
    assert a["semantic_similarity"] > b["semantic_similarity"]
    assert a["task_matches"][0]["evidence"] in CV_A
    assert b["task_matches"][0]["evidence"] is None
    assert a["task_matches"][0]["skill_similarity"] == pytest.approx(b["task_matches"][0]["skill_similarity"])
    a, b = match(CV_A, LIST_JD), match(CV_B, LIST_JD)
    assert a["task_matches"] == b["task_matches"] == []
    assert a["semantic_similarity"] == pytest.approx(b["semantic_similarity"], abs=0.0001)
