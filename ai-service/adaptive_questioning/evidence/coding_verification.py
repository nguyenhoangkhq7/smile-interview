"""Generic server-side code verification driven by Question.coding_spec and CodeExecutionProvider."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import logging
import os
import re
import sqlite3
import sys

from .code_runner import (
    COMPILED_LANGUAGES, CodeRunnerError, HttpCodeRunner,
    CodeExecutionProvider,
    CodingCaseResult,
    CodingSpec,
    CodingTestCase,
    ExecutionResult,
    SupportedLanguage,
    default_code_runner,
    extract_code_snippet,
)
from .models import CodingCheckResult, Judgment, Mode, Observation, Turn
from .telemetry import event

logger = logging.getLogger(__name__)
_FENCE_SPAN = re.compile(r"^```(?:[a-zA-Z0-9_+#.-]+)?[ \t]*\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)
_FORBIDDEN_SQL = re.compile(r"\b(?:ATTACH|DETACH|PRAGMA|VACUUM|LOAD_EXTENSION)\b", re.IGNORECASE)
_PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([a-zA-Z_][\w]*)|import\s+([a-zA-Z_][\w]*))", re.MULTILINE)
_JS_IMPORT_RE = re.compile(
    r"""(?:require\s*\(\s*['"]([^'"]+)['"]\s*\)|import\s+(?:[^'"]+\s+from\s+)?['"]([^'"]+)['"])"""
)
_SANDBOX_ENV_ERROR_RE = re.compile(
    r"(?:ModuleNotFoundError:\s*No module named '(?!solution')[^']+'|"
    r"Cannot find module\s+['\"]|ERR_MODULE_NOT_FOUND|"
    r"Node\.js runtime không khả dụng|"
    r"ConnectionRefusedError|ECONNREFUSED|"
    r"redis\.exceptions\.ConnectionError|ServerSelectionTimeoutError|"
    r"Temporary failure in name resolution|Name or service not known|socket\.gaierror)",
    re.IGNORECASE,
)
ORACLE_TIMEOUT_SECONDS = 2.0

SANDBOX_PYTHON_CURATED_PACKAGES = frozenset({
    "redis",
    "fakeredis",
    "pymongo",
    "mongomock",
    "pydantic",
    "httpx",
    "fastapi",
    "sortedcontainers",
})
SANDBOX_PYTHON_ALLOWED_MODULES = SANDBOX_PYTHON_CURATED_PACKAGES | frozenset(sys.stdlib_module_names)
SANDBOX_NODE_BUILTINS = frozenset({
    "assert", "buffer", "crypto", "events", "fs", "http", "https", "os", "path",
    "querystring", "stream", "string_decoder", "timers", "url", "util", "zlib",
})
SANDBOX_ENV_NOTICE = (
    "Môi trường chạy thử cô lập không cài sẵn thư viện hoặc dịch vụ mạng mà đoạn mã đang dùng "
    "(hỗ trợ Python chuẩn, Redis/MongoDB giả lập trong RAM, FastAPI/Pydantic, Node.js chuẩn và SQLite). "
    "Bạn vẫn có thể bấm Gửi câu trả lời — hệ thống sẽ chấm điểm theo logic mã nguồn của bạn."
)
_SQL_MISSING_TABLE_RE = re.compile(r"\bno such table\s*:", re.IGNORECASE)
SQL_FREE_RUN_NO_SCHEMA_NOTICE = (
    "Câu hỏi SQL này đang ở chế độ chạy tự do (sandbox SQLite trống, chưa tạo sẵn bảng dữ liệu mẫu nên báo thiếu bảng). "
    "Bạn có thể thêm lệnh CREATE TABLE / INSERT ở đầu để tự chạy thử, hoặc bấm Gửi câu trả lời ngay — "
    "AI sẽ chấm điểm trực tiếp theo logic truy vấn SQL của bạn."
)


def _extract_python_imports(source: str) -> set[str]:
    if not source.strip():
        return set()
    try:
        tree = ast.parse(source)
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".", 1)[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".", 1)[0])
        return found
    except SyntaxError:
        found = set()
        for m in _PY_IMPORT_RE.finditer(source):
            name = m.group(1) or m.group(2)
            if name:
                found.add(name)
        return found


def _extract_js_imports(source: str) -> set[str]:
    modules: set[str] = set()
    for match in _JS_IMPORT_RE.finditer(source):
        raw = (match.group(1) or match.group(2) or "").strip()
        if not raw or raw.startswith("."):
            continue
        cleaned = raw[5:] if raw.startswith("node:") else raw
        modules.add(cleaned.split("/", 1)[0])
    return modules


def _python_declares_entry_point(source: str, entry_point: str) -> bool:
    if not source.strip() or not entry_point.strip():
        return True
    try:
        tree = ast.parse(source)
        return any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == entry_point
            for node in tree.body
        )
    except SyntaxError:
        return bool(re.search(rf"^\s*(?:async\s+)?def\s+{re.escape(entry_point)}\s*\(", source, re.MULTILINE))


def _js_declares_entry_point(source: str, entry_point: str) -> bool:
    if not source.strip() or not entry_point.strip():
        return True
    escaped = re.escape(entry_point)
    pattern = rf"\b(?:(?:async\s+)?function\s+{escaped}\s*\(|(?:const|let|var)\s+{escaped}\s*=)"
    return bool(re.search(pattern, source))


def _sqlite_setup_valid(setup_sql: str, extra_sql: str = "", *, require_schema: bool = False) -> bool:
    if require_schema and not setup_sql.strip():
        return False
    combined = "\n".join(part for part in (setup_sql, extra_sql) if part and part.strip())
    if not combined.strip():
        return True
    if _FORBIDDEN_SQL.search(combined):
        return False
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(combined)
        if require_schema:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' LIMIT 1"
            ).fetchone()
            return has_table is not None
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def _validate_static_coding_spec(spec: CodingSpec, all_cases: list[CodingTestCase]) -> str:
    if spec.language in COMPILED_LANGUAGES:
        if os.getenv("CODE_RUNNER_COMPILED") != "true":
            return "compiled_language_disabled"
        if spec.entry_point or spec.setup_sql or not spec.starter_code.strip():
            return "invalid_compiled_program_contract"
        if not spec.sample_tests or not spec.hidden_tests:
            return "missing_compiled_program_tests"
    if not all_cases or any(not case.expected_output.strip() for case in all_cases):
        return "invalid_or_empty_test_cases"
    if spec.language == "python":
        disallowed = sorted(
            mod for mod in _extract_python_imports(spec.starter_code)
            if mod not in SANDBOX_PYTHON_ALLOWED_MODULES
        )
        if disallowed:
            return f"unsupported_python_imports:{','.join(disallowed[:3])}"
        if not _python_declares_entry_point(spec.starter_code, spec.entry_point):
            return f"missing_python_entry_point:{spec.entry_point}"
    elif spec.language == "javascript":
        disallowed = sorted(
            mod for mod in _extract_js_imports(spec.starter_code)
            if mod not in SANDBOX_NODE_BUILTINS
        )
        if disallowed:
            return f"unsupported_js_imports:{','.join(disallowed[:3])}"
        if not _js_declares_entry_point(spec.starter_code, spec.entry_point):
            return f"missing_js_entry_point:{spec.entry_point}"
    elif spec.language == "sql":
        if not _sqlite_setup_valid(spec.setup_sql, require_schema=True):
            return "invalid_sqlite_setup_sql"
        if any(not _sqlite_setup_valid(spec.setup_sql, case.input_data) for case in all_cases):
            return "invalid_sqlite_case_input"
    return ""


def _sql_coverage_probes(query: str):
    """Mutate simple ordered reports only. Complex joins and expressions are left alone."""
    order = re.search(
        r"\bORDER\s+BY\s+(?:[\w.]+|(?:SUM|COUNT|AVG|MIN|MAX)\([^()]*\))"
        r"(?:\s+(?:ASC|DESC))?\s*,\s*[\w.]+(?:\s+(ASC|DESC))?(?=\s*(?:;?$|LIMIT\b|,))",
        query, re.I,
    )
    if order:
        reverse = " ASC" if (order[1] or "").upper() == "DESC" else " DESC"
        end = order.start(1) if order[1] else order.end()
        yield "sql_tests_miss_tie_order", query[:end] + reverse + query[order.end():]

    if len(re.findall(r"\bJOIN\b", query, re.I)) != 1:
        return
    join = re.search(
        r"\bFROM\s+(\w+)(?:\s+(?:AS\s+)?(?!LEFT\b|RIGHT\b|FULL\b|CROSS\b|INNER\b)(\w+))?"
        r"\s+(?:INNER\s+)?JOIN\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?"
        r"\s+ON\s+(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)"
        r"(?=\s*(?:WHERE\b|GROUP\b|ORDER\b|;?$))", query, re.I,
    )
    if not join:
        return
    a, b = join[2] or join[1], join[4] or join[3]
    keys = {join[5]: join[6], join[7]: join[8]}
    if a not in keys or b not in keys:
        return
    for table, keep, drop in ((join[1], a, b), (join[3], b, a)):
        single = query[:join.start()] + f"FROM {table} AS {keep}" + query[join.end():]
        single = re.sub(rf"\b{drop}\.{keys[drop]}\b", f"{keep}.{keys[keep]}", single, flags=re.I)
        if not re.search(rf"\b{drop}\.", single, re.I):
            yield "sql_tests_miss_join", single


def _verify_reference_solution(
    spec: CodingSpec,
    all_cases: list[CodingTestCase],
    runner: CodeExecutionProvider | None,
    *,
    strict: bool = False,
) -> str:
    """When reference_solution is provided, verify it passes every sample and hidden test."""
    cleaned = extract_code_snippet(spec.reference_solution).strip()
    if not cleaned:
        return "missing_reference_solution" if spec.language in COMPILED_LANGUAGES else ""
    if spec.language == "python":
        disallowed = sorted(
            mod for mod in _extract_python_imports(cleaned)
            if mod not in SANDBOX_PYTHON_ALLOWED_MODULES
        )
        if disallowed:
            return f"unsupported_reference_python_imports:{','.join(disallowed[:3])}"
    elif spec.language == "javascript":
        disallowed = sorted(
            mod for mod in _extract_js_imports(cleaned)
            if mod not in SANDBOX_NODE_BUILTINS
        )
        if disallowed:
            return f"unsupported_reference_js_imports:{','.join(disallowed[:3])}"
    active_runner = runner or default_code_runner()
    execution = {
        "language": spec.language,
        "code": cleaned,
        "entry_point": spec.entry_point,
        "setup_sql": spec.setup_sql,
        "cases": all_cases,
        "timeout_seconds": ORACLE_TIMEOUT_SECONDS,
    }
    try:
        outcome = active_runner.execute(
            **execution,
            **({"purpose": "reference"} if isinstance(active_runner, HttpCodeRunner) else {}),
        )
        if outcome.language != spec.language or (
            outcome.passed < len(all_cases) and is_sandbox_environment_error(outcome)
        ):
            raise CodeRunnerError()
        if outcome.compile_error:
            return f"reference_solution_compile_error:{outcome.compile_error[:300]}"
        if outcome.passed != len(all_cases) or outcome.total not in (0, len(all_cases)):
            failed_idx, failed = next(
                ((idx, r) for idx, r in enumerate(outcome.results) if not r.passed),
                (None, None),
            )
            if failed is not None:
                if failed_idx < len(spec.sample_tests):
                    detail = (
                        f" ({failed.name}: got={failed.actual_output} "
                        f"expected={failed.expected_output} err={failed.error[:120]})"
                    )
                else:
                    err_part = f" err={failed.error[:120]}" if failed.error else ""
                    detail = f" ({failed.name}: hidden_test_mismatch{err_part})"
            else:
                detail = ""
            return f"reference_solution_failed_tests:{outcome.passed}/{len(all_cases)}{detail}"
        if spec.language == "sql":
            for reason, probe in _sql_coverage_probes(cleaned):
                result = active_runner.execute(
                    **{**execution, "code": probe},
                    **({"purpose": "reference"} if isinstance(active_runner, HttpCodeRunner) else {}),
                )
                if is_sandbox_environment_error(result):
                    raise CodeRunnerError()
                if result.passed == len(all_cases) and not result.compile_error:
                    return reason
        return ""
    except Exception as exc:
        logger.warning(
            "Reference solution oracle runner error (language=%s, %s): %s",
            spec.language, type(exc).__name__, exc,
        )
        if strict or spec.language in COMPILED_LANGUAGES:
            raise CodeRunnerError() from exc
        return ""


def coding_spec_error(
    spec: CodingSpec, *, runner: CodeExecutionProvider | None = None, strict_reference: bool = True,
) -> str:
    cases = [*spec.sample_tests, *spec.hidden_tests]
    reason = _validate_static_coding_spec(spec, cases)
    if not reason:
        reason = _verify_reference_solution(spec, cases, runner, strict=strict_reference)
    if reason:
        logger.info("Non-runnable coding_spec (%s) for language=%s", reason, spec.language)
        event("coding_spec.invalid", language=spec.language, reason=reason)
    return reason


def is_sandbox_environment_error(outcome: ExecutionResult) -> bool:
    """Return True when execution failed due to missing third-party packages or isolated network limits."""
    if outcome.compile_error and _SANDBOX_ENV_ERROR_RE.search(outcome.compile_error):
        return True
    return any(
        (not item.passed) and bool(item.error) and bool(_SANDBOX_ENV_ERROR_RE.search(item.error))
        for item in outcome.results
    )


@dataclass(frozen=True)
class CodingCheck:
    line_range: tuple[int, int]
    language: str
    total: int
    passed: int
    compile_error: str = ""
    sample_results: tuple[CodingCaseResult, ...] = ()
    hidden_failed_summaries: tuple[str, ...] = ()

    def to_result(self) -> CodingCheckResult:
        return CodingCheckResult(
            passed=self.passed,
            total=self.total,
            language=self.language,
            compile_error=self.compile_error,
            sample_results=list(self.sample_results),
            hidden_failed_summaries=list(self.hidden_failed_summaries),
        )

    def to_judge_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "passed": self.passed,
            "total": self.total,
            "language": self.language,
        }
        if self.compile_error:
            payload["compile_error"] = self.compile_error[:300]
        if self.sample_results:
            payload["sample_results"] = [
                {
                    "name": item.name,
                    "passed": item.passed,
                    "actual_output": item.actual_output[:160],
                    "expected_output": item.expected_output[:160],
                    "error": item.error[:200],
                }
                for item in self.sample_results
            ]
        if self.hidden_failed_summaries:
            payload["hidden_failed_summaries"] = list(self.hidden_failed_summaries)
        return payload

    def failure_judgment(self, turn: Turn) -> Judgment:
        if self.compile_error:
            detail = f"Mã nguồn {self.language} bị lỗi biên dịch/thực thi: {self.compile_error[:240]}"
        else:
            failed_count = self.total - self.passed
            first_fail = next((item for item in self.sample_results if not item.passed), None)
            hint = ""
            if first_fail and first_fail.error:
                hint = f" Lỗi ở ca `{first_fail.name}`: {first_fail.error[:180]}."
            elif first_fail:
                hint = (
                    f" Ở ca `{first_fail.name}`, kết quả thực tế là `{first_fail.actual_output[:100]}` "
                    f"khác kỳ vọng `{first_fail.expected_output[:100]}`."
                )
            elif self.hidden_failed_summaries:
                hint = f" {self.hidden_failed_summaries[0]}"
            detail = f"Mã nguồn chưa đạt {failed_count}/{self.total} ca kiểm thử tự động.{hint}"
        return Judgment(
            feedback="",
            observations=[Observation(
                criterion_id=turn.question.criterion_ids[0],
                response_line_range=self.line_range,
                observation="CONTRADICTS",
                performance="BELOW",
                rationale=detail,
            )],
        )


def _summarize_hidden_failure(item: CodingCaseResult) -> str:
    if item.error:
        return f"Ca kiểm thử ẩn '{item.name}' gặp lỗi thực thi ({item.error[:120]})."
    return f"Ca kiểm thử ẩn '{item.name}' trả về kết quả khác kỳ vọng (cần kiểm tra logic/ca biên)."


def _code_line_range(answer: str) -> tuple[int, int]:
    normalized = answer.replace("\r\n", "\n").replace("\r", "\n")
    blocks = list(_FENCE_SPAN.finditer(normalized))
    if len(blocks) == 1:
        start_line = normalized.count("\n", 0, blocks[0].start(1)) + 1
        body_lines = max(1, len(blocks[0].group(1).rstrip("\n").splitlines()))
        return (start_line, start_line + body_lines - 1)
    extracted = extract_code_snippet(normalized)
    lines = extracted.splitlines()
    non_empty = [idx for idx, line in enumerate(lines, start=1) if line.strip()]
    if not non_empty:
        return (1, 1)
    return (non_empty[0], non_empty[-1])


def check_coding_answer(
    turn: Turn,
    interaction_mode: str,
    runner: CodeExecutionProvider | None = None,
    *,
    scope: str | None = None,
) -> CodingCheck | None:
    """Execute generic test cases from Turn.question.coding_spec via the configured sandbox runner."""
    if turn.coding_checks is not None:
        # A grading retry must reuse the original sandbox outcome, including hidden-test summaries.
        saved = turn.coding_checks
        return CodingCheck(
            line_range=_code_line_range(turn.submitted_code or turn.answer or ""),
            language=saved.language, passed=saved.passed, total=saved.total, compile_error=saved.compile_error,
            sample_results=tuple(saved.sample_results), hidden_failed_summaries=tuple(saved.hidden_failed_summaries),
        )
    spec: CodingSpec | None = turn.question.coding_spec
    if spec is None or len(turn.question.criterion_ids) != 1:
        return None
    if interaction_mode != "TEXT" and not turn.submitted_code:
        return None
    if turn.mode not in {Mode.CODING, Mode.DEBUGGING} and not turn.question.requires_code:
        return None
    all_cases = [*spec.sample_tests, *spec.hidden_tests]
    if not all_cases:
        return None
    raw_source = turn.submitted_code if turn.submitted_code else (turn.answer or "")
    code = extract_code_snippet(raw_source)
    if spec.language not in COMPILED_LANGUAGES:
        code = code.strip()
    if not code.strip():
        return None
    active_runner = runner or default_code_runner()
    try:
        outcome = active_runner.execute(
            language=spec.language,
            code=code,
            entry_point=spec.entry_point,
            setup_sql=spec.setup_sql,
            cases=all_cases,
            **({"purpose": "submission", "scope": scope} if isinstance(active_runner, HttpCodeRunner) else {}),
        )
    except Exception as exc:
        logger.warning("Code runner execution failed for turn %s (%s): %s", turn.turn_id, type(exc).__name__, exc)
        if spec.language in COMPILED_LANGUAGES:
            raise CodeRunnerError() from exc
        return None
    total = outcome.total or len(all_cases)
    if outcome.passed < total and is_sandbox_environment_error(outcome):
        if spec.language in COMPILED_LANGUAGES:
            raise CodeRunnerError()
        logger.warning(
            "Code runner hit sandbox environment limit for turn %s (language=%s); delegating to semantic judge.",
            turn.turn_id,
            outcome.language,
        )
        event("coding.sandbox_env_fallback", turn_id=turn.turn_id, language=outcome.language)
        return None
    sample_count = len(spec.sample_tests)
    hidden_failed = tuple(
        _summarize_hidden_failure(item)
        for item in outcome.results[sample_count:]
        if not item.passed
    )
    return CodingCheck(
        line_range=_code_line_range(raw_source),
        language=outcome.language,
        total=total,
        passed=outcome.passed,
        compile_error=outcome.compile_error,
        sample_results=tuple(outcome.results[:sample_count]),
        hidden_failed_summaries=hidden_failed,
    )


def run_sample_code(
    *,
    code: str,
    spec: CodingSpec | None,
    language_override: SupportedLanguage | None = None,
    runner: CodeExecutionProvider | None = None,
    scope: str | None = None,
) -> ExecutionResult:
    """Dry-run candidate code against public sample_tests only (or free-run if no sample tests exist)."""
    active_runner = runner or default_code_runner()
    execution = preview_execution(code, spec, language_override)
    result = active_runner.execute(**execution, **({"scope": scope} if isinstance(active_runner, HttpCodeRunner) else {}))
    return with_preview_notice(result, execution["setup_sql"], execution["cases"])


def preview_execution(code: str, spec: CodingSpec | None, language_override: SupportedLanguage | None) -> dict:
    if spec and language_override not in (None, spec.language):
        raise ValueError("Hãy chạy thử bằng ngôn ngữ đã chỉ định trong đề.")
    language: SupportedLanguage = language_override or (spec.language if spec else "python")
    match = spec if spec and spec.language == language else None
    return {
        "language": language,
        "code": extract_code_snippet(code),
        "entry_point": match.entry_point if match else "",
        "setup_sql": match.setup_sql if match else "",
        "cases": list(match.sample_tests) if match else [],
    }


def with_preview_notice(result: ExecutionResult, setup_sql: str, cases: list) -> ExecutionResult:
    if is_sandbox_environment_error(result):
        return result.model_copy(update={"environment_notice": SANDBOX_ENV_NOTICE})
    if (
        result.language == "sql"
        and not setup_sql.strip()
        and not cases
        and _SQL_MISSING_TABLE_RE.search(result.compile_error or "")
    ):
        return result.model_copy(update={"environment_notice": SQL_FREE_RUN_NO_SCHEMA_NOTICE})
    return result
