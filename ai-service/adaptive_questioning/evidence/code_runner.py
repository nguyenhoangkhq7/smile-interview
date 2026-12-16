"""Pluggable code execution abstraction using isolated HTTP/UDS sandbox in production."""
from __future__ import annotations

import logging
import os
import re
from typing import Literal, Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

SupportedLanguage = Literal["python", "javascript", "sql", "java", "cpp", "go"]
COMPILED_LANGUAGES = frozenset({"java", "cpp", "go"})
DEFAULT_TIMEOUT_SECONDS = 3.0
MAX_OUTPUT_CHARS = 8192
_FORBIDDEN_SQL = re.compile(r"\b(?:ATTACH|DETACH|PRAGMA|VACUUM|LOAD_EXTENSION)\b", re.IGNORECASE)
_SQL_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)
_SQL_LINE_COMMENT = re.compile(r"--[^\n]*")
_SQL_BLOCK_COMMENT = re.compile(r"/\*[\s\S]*?\*/")
_CODE_FENCE = re.compile(r"^```(?:[a-zA-Z0-9_+#.-]+)?[ \t]*\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
_TRAILING_PROSE = re.compile(r"(?m)^\s*\n(?:Em|Tôi|Mình|I|This)\s+[^\n]+")


class CodingTestCase(BaseModel):
    name: str = Field(default="case", min_length=1, max_length=80)
    input_data: str = Field(
        default="",
        max_length=4000,
        description="Python/JavaScript JSON args, SQL seed INSERT statements, or plain stdin for Java/C++/Go.",
    )
    expected_output: str = Field(
        default="",
        max_length=4000,
        description="Expected JSON result for Python/JavaScript/SQL, or expected stdout text for Java/C++/Go.",
    )


class PublicCodingSpec(BaseModel):
    language: SupportedLanguage = "python"
    entry_point: str = Field(
        default="",
        max_length=80,
        description="Function name for Python/JavaScript; empty string for SQL or standard-input programs.",
    )
    starter_code: str = Field(
        default="",
        max_length=4000,
        description="Starter function signature or SQL comment shown in the editor.",
    )
    setup_sql: str = Field(
        default="",
        max_length=8000,
        description="For language='sql' only: SQLite CREATE TABLE DDL executed before every test case.",
    )
    sample_tests: list[CodingTestCase] = Field(default_factory=list, max_length=3)


class CodingSpec(PublicCodingSpec):
    hidden_tests: list[CodingTestCase] = Field(default_factory=list, max_length=5)
    reference_solution: str = Field(default="", max_length=8000)

    def to_public(self) -> PublicCodingSpec:
        return PublicCodingSpec(
            language=self.language,
            entry_point=self.entry_point,
            starter_code=self.starter_code,
            setup_sql=self.setup_sql,
            sample_tests=list(self.sample_tests),
        )


class CodingCaseResult(BaseModel):
    name: str
    passed: bool
    actual_output: str = ""
    expected_output: str = ""
    error: str = ""
    elapsed_ms: int = 0


class ExecutionResult(BaseModel):
    language: SupportedLanguage
    passed: int = 0
    total: int = 0
    compile_error: str = ""
    stdout: str = ""
    results: list[CodingCaseResult] = Field(default_factory=list)
    environment_notice: str = ""


class PreviewJob(BaseModel):
    job_id: UUID
    status: Literal["queued", "running", "completed", "expired", "failed"]
    result: ExecutionResult | None = None


class CodeRunnerError(RuntimeError):
    def __init__(self, status: int = 503, message: str | None = None):
        super().__init__(message or "Sandbox đang bận hoặc tạm thời không khả dụng. Vui lòng thử lại.")
        self.status = status


class CodeExecutionProvider(Protocol):
    def execute(
        self,
        *,
        language: SupportedLanguage,
        code: str,
        entry_point: str = "",
        setup_sql: str = "",
        cases: list[CodingTestCase] | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> ExecutionResult: ...


def extract_code_snippet(raw: str) -> str:
    """Strip fenced markdown blocks or trailing plain-text explanation paragraphs."""
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    blocks = list(_CODE_FENCE.finditer(normalized))
    if len(blocks) == 1:
        return blocks[0].group(1)
    prose = _TRAILING_PROSE.search(normalized)
    if prose and not re.search(r"(?m)^(?:def |function |class |SELECT |```)", normalized[prose.end():], re.IGNORECASE):
        return normalized[:prose.start()]
    return normalized


class HttpCodeRunner:
    """Calls the dedicated runner through a Unix socket or a development HTTP endpoint."""

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 95.0, *, socket_path: str = ""):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.socket_path = socket_path

    def execute(
        self,
        *,
        language: SupportedLanguage,
        code: str,
        entry_point: str = "",
        setup_sql: str = "",
        cases: list[CodingTestCase] | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        purpose: Literal["submission", "reference", "preview"] = "preview",
        scope: str | None = None,
    ) -> ExecutionResult:
        payload = self._execution_payload(language, code, entry_point, setup_sql, cases, timeout_seconds)
        payload["purpose"] = purpose
        if scope:
            payload["scope"] = scope
        return ExecutionResult.model_validate(self._request("POST", "/execute", json=payload, timeout=self.timeout))

    @staticmethod
    def _execution_payload(language, code, entry_point, setup_sql, cases, timeout_seconds) -> dict:
        return {
            "language": language,
            "code": code,
            "entry_point": entry_point,
            "setup_sql": setup_sql,
            "cases": [c.model_dump(mode="json") for c in (cases or [])],
            "timeout_seconds": timeout_seconds,
        }

    def enqueue_preview(self, scope: str, request_id: UUID, **execution) -> PreviewJob:
        payload = self._execution_payload(**execution, timeout_seconds=DEFAULT_TIMEOUT_SECONDS)
        payload.update(scope=scope, request_id=str(request_id))
        return PreviewJob.model_validate(self._request("POST", "/jobs", json=payload))

    def read_preview(self, scope: str, job_id: UUID) -> PreviewJob:
        return PreviewJob.model_validate(self._request("GET", f"/jobs/{job_id}", params={"scope": scope}))

    def _request(self, method: str, path: str, *, timeout: float = 5.0, **kwargs):
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            url = f"{self.base_url}{path}"
            if self.socket_path:
                with httpx.Client(transport=httpx.HTTPTransport(uds=self.socket_path), trust_env=False) as client:
                    response = client.request(method, url, headers=headers, timeout=timeout, **kwargs)
            else:
                response = httpx.request(method, url, headers=headers, timeout=timeout, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            try:
                detail = error.response.json().get("detail", {})
            except ValueError:
                detail = {}
            if isinstance(detail, dict) and detail.get("code") == "SANDBOX_LANGUAGE_UNAVAILABLE":
                raise CodeRunnerError(503, "Ngôn ngữ này chưa được cấu hình trong sandbox. Cần cập nhật dịch vụ chạy mã trước khi thử lại.") from error
            raise CodeRunnerError(status if status in {404, 429} else 503) from error
        except (httpx.RequestError, ValueError) as error:
            raise CodeRunnerError() from error


def default_code_runner() -> CodeExecutionProvider:
    url = os.environ.get("CODE_RUNNER_URL", "").strip()
    socket_path = os.environ.get("CODE_RUNNER_SOCKET", "").strip()
    if socket_path or url:
        return HttpCodeRunner(
            "http://code-runner" if socket_path else url,
            api_key=os.environ.get("CODE_RUNNER_API_KEY", "").strip(),
            socket_path=socket_path,
        )
    try:
        from tests_adaptive_questioning.local_code_runner import LocalSubprocessCodeRunner
        return LocalSubprocessCodeRunner()
    except ImportError:
        try:
            from local_code_runner import LocalSubprocessCodeRunner  # type: ignore[import-not-found]
            return LocalSubprocessCodeRunner()
        except ImportError as exc:
            raise CodeRunnerError(503) from exc
