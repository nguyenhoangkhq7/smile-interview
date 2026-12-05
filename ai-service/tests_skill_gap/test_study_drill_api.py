"""Exercise the real FastAPI route and JSON transport contract with a local provider double."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.ai_runtime import TOKEN_HEADER, machine_token
from app.main import create_app


class DrillApiTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        key = os.urandom(32)
        path = Path(work.name) / "runtime.key"
        path.write_bytes(key)
        environ = patch.dict(os.environ, {
            "AI_RUNTIME_KEY_FILE": str(path), "AI_RUNTIME_BACKEND_URL": "",
            "OPENROUTER_API_KEY": "test-only", "OPENROUTER_BACKGROUND_API_KEY": "",
            "OPENROUTER_FAST_MODEL": "qwen/qwen3.7-flash",
        })
        environ.start()
        self.addCleanup(environ.stop)
        self.headers = {TOKEN_HEADER: machine_token(key)}
        self.url = "/api/v1/study-drills/generate"
        self.context = {"skill":"airflow","kind":"LOG","objective":"Chẩn đoán lỗi",
                        "source":"Monitor Airflow pipeline failures"}
        self.http = TestClient(create_app())
        self.addCleanup(self.http.close)

    def reply(self, output):
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(output)))])
        create = AsyncMock(return_value=response)
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with patch("app.study_drills.get_shared_async_openai_client", return_value=client):
            result = self.http.post(self.url, headers=self.headers, json=self.context)
        call = create.call_args.kwargs
        self.assertEqual(call["model"], "qwen/qwen3.7-flash")
        self.assertEqual(call["response_format"], {"type":"json_object"})
        sent = json.loads(call["messages"][1]["content"])["context"]
        self.assertEqual(sent["source"], self.context["source"])
        if "criterion" in self.context:
            self.assertEqual(sent["criterion"], self.context["criterion"])
            self.assertIn("criterion.feedback", call["messages"][0]["content"])
        return result

    def test_checks_machine_token_before_generation(self):
        self.assertEqual(self.http.post(self.url, json=self.context).status_code, 401)

    def test_generates_verified_questions_and_rejects_bad_data(self):
        data = dict(steps=["extract","validate","load"], failed_index=1, error="missing id")
        response = self.reply(data)
        self.assertEqual(response.status_code, 200, response.text)
        q = response.json()["questions"][0]
        self.assertEqual(q["choices"][q["correct"]], "validate")
        self.assertEqual(self.reply({**data, "failed_index":9}).status_code, 422)

    def test_guided_exercises_have_no_scored_questions(self):
        self.context["kind"] = "GUIDED"
        result = self.reply(dict(scenario="Đọc yêu cầu",instructions="Thực hành",checklist=["So sánh", "Ghi kết quả"]))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["questions"], [])

    def test_criterion_can_use_rubric_and_feedback_without_jd_excerpt(self):
        self.context.update(kind="GUIDED", source="", criterion={
            "description": "Validate IDs", "goal": "Detect duplicate IDs", "depth": 3,
            "feedback": ["Did not check if the ID was already loaded"],
        })
        result = self.reply(dict(scenario="Hai lô có cùng mã", instructions="Kiểm tra trùng trước khi nạp",
                                 checklist=["Phát hiện mã trùng", "Nêu cách ngăn tải lại"]))
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["kind"], "GUIDED")

    def test_suggest_quiz_returns_validated_question_and_rejects_duplicates(self):
        valid = {
            "question": "Trong SQL, mệnh đề nào dùng để lọc kết quả sau GROUP BY?",
            "choices": ["HAVING", "WHERE", "ORDER BY", "DISTINCT"],
            "correct_index": 0,
            "explanation": "HAVING lọc theo điều kiện trên các nhóm đã tổng hợp bởi GROUP BY.",
        }
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(valid)))])
        create = AsyncMock(return_value=response)
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with patch("app.study_drills.get_shared_async_openai_client", return_value=client):
            result = self.http.post(
                "/api/v1/study-drills/suggest-quiz",
                headers=self.headers,
                json={"skill": "sql", "topic": "GROUP BY"},
            )
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["correctIndex"], 0)
        self.assertEqual(len(body["choices"]), 4)

        dup = {**valid, "choices": ["HAVING", "having", "ORDER BY", "DISTINCT"]}
        dup_resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(dup)))])
        dup_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(return_value=dup_resp))))
        with patch("app.study_drills.get_shared_async_openai_client", return_value=dup_client):
            bad = self.http.post(
                "/api/v1/study-drills/suggest-quiz",
                headers=self.headers,
                json={"skill": "sql"},
            )
        self.assertEqual(bad.status_code, 422)
