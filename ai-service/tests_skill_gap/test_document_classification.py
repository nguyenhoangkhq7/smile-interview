import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai_runtime import TOKEN_HEADER, machine_token, runtime_middleware
from app.document_classification import router


class DocumentClassificationTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        key = os.urandom(32)
        path = Path(work.name) / "runtime.key"
        path.write_bytes(key)
        environ = patch.dict(os.environ, {
            "AI_RUNTIME_KEY_FILE": str(path),
            "AI_RUNTIME_BACKEND_URL": "",
            "OPENROUTER_API_KEY": "test-only",
            "OPENROUTER_BACKGROUND_API_KEY": "",
            "OPENROUTER_FAST_MODEL": "openrouter/example/fast",
        })
        environ.start()
        self.addCleanup(environ.stop)
        self.headers = {TOKEN_HEADER: machine_token(key)}
        self.url = "/api/v1/documents/classify"
        self.document = {"text": "Kinh nghiệm: Chấp nhận sinh viên năm cuối có dự án cá nhân."}
        app = FastAPI()
        app.include_router(router)
        app.middleware("http")(runtime_middleware)
        self.http = TestClient(app)
        self.addCleanup(self.http.close)
        self.create = AsyncMock()
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=self.create)))
        client_patch = patch("app.document_classification.get_shared_async_openai_client", return_value=client)
        client_patch.start()
        self.addCleanup(client_patch.stop)

    def test_requires_runtime_token(self):
        self.assertEqual(self.http.post(self.url, json=self.document).status_code, 401)
        self.create.assert_not_awaited()

    def test_returns_only_supported_labels_and_passes_document_as_data(self):
        for kind in ("JD", "CV", "OTHER", "UNCERTAIN"):
            with self.subTest(kind=kind):
                self.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps({"kind": kind})))])
                response = self.http.post(self.url, headers=self.headers, json=self.document)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {"kind": kind})
        request = self.create.call_args.kwargs
        self.assertEqual(request["model"], "example/fast")
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertEqual(request["messages"][1], {"role": "user", "content": self.document["text"]})

    def test_invalid_provider_output_is_unavailable(self):
        self.create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"kind":"INVOICE"}'))])
        response = self.http.post(self.url, headers=self.headers, json=self.document)
        self.assertEqual(response.status_code, 503)
