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
        self.assertIn(self.context["source"], call["messages"][1]["content"])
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
