"""Isolated HTTP sandbox service executing bounded Python, JavaScript, and SQL snippets."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
import os
import re
import signal
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException
from pathlib import Path
from uuid import UUID, uuid4

from compilation_cache import CacheKey, CompilationCache, cache_key, pack_artifact, unpack_artifact
from compiled import COMPILED_LANGUAGES, COMPILE_TIMEOUT, CompiledLanguage, Program, prepare
from execution_queue import DEFAULT_ASYNC_PREVIEWS, ExecutionQueue, Job, JobExpired, Purpose, QueueBusy
from isolated_execution import IsolationUnavailable, JobLimitExceeded, docker_job
from job_privileges import candidate_process_options, give_to_candidate
from pydantic import BaseModel, Field

from sandbox_shims import active_shims

APP_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_CODE_CHARS = 16000
MAX_OUTPUT_CHARS = 8192
DEFAULT_TIMEOUT_SECONDS = 3.0
MAX_TIMEOUT_SECONDS = 5.0
_FORBIDDEN_SQL = re.compile(r"\b(?:ATTACH|DETACH|PRAGMA|VACUUM|LOAD_EXTENSION)\b", re.IGNORECASE)
_SQL_ORDER_BY = re.compile(r"\border\s+by\b", re.IGNORECASE)
_SQL_LINE_COMMENT = re.compile(r"--[^\n]*")
_SQL_BLOCK_COMMENT = re.compile(r"/\*[\s\S]*?\*/")

app = FastAPI(title="Smile Code Runner", version="1.0.0")
Language = Literal["python", "javascript", "sql", "java", "cpp", "go"]
EXECUTION_LIMIT_SECONDS = 55


class TestCaseInput(BaseModel):
    name: str = Field(default="case", min_length=1, max_length=80)
    input_data: str = Field(default="", max_length=4000)
    expected_output: str = Field(default="", max_length=4000)


class ExecuteRequest(BaseModel):
    language: Language
    code: str = Field(min_length=1, max_length=MAX_CODE_CHARS)
    entry_point: str = Field(default="", max_length=80)
    setup_sql: str = Field(default="", max_length=8000)
    cases: list[TestCaseInput] = Field(default_factory=list, max_length=10)
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0.1, le=MAX_TIMEOUT_SECONDS)
    purpose: Purpose = "preview"
    scope: str | None = Field(default=None, min_length=3, max_length=256)


class CaseResult(BaseModel):
    name: str
    passed: bool
    actual_output: str = ""
    expected_output: str = ""
    error: str = ""
    elapsed_ms: int = 0


class ExecuteResponse(BaseModel):
    language: Language
    passed: int = 0
    total: int = 0
    compile_error: str = ""
    stdout: str = ""
    results: list[CaseResult] = Field(default_factory=list)
    compile_cache_hit: bool | None = None
    compile_ms: int | None = None


class PreviewRequest(ExecuteRequest):
    scope: str = Field(min_length=3, max_length=256)
    request_id: UUID


class PreviewResult(BaseModel):
    job_id: UUID
    status: Literal["queued", "running", "completed", "expired", "failed"]
    result: ExecuteResponse | None = None


EXECUTION_WORKERS = int(os.getenv("CODE_RUNNER_EXECUTION_WORKERS", "1"))
execution_queue = ExecutionQueue[ExecuteResponse](
    async_preview_capacity=int(os.getenv("CODE_RUNNER_ASYNC_PREVIEWS", str(DEFAULT_ASYNC_PREVIEWS))),
    worker_count=EXECUTION_WORKERS,
)
compilation_cache = CompilationCache()


def _clip(text: str) -> str:
    return text[:MAX_OUTPUT_CHARS]


def _values_equal(a: object, b: object) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-9)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_values_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_values_equal(a[k], b[k]) for k in a)
    return a == b


def _unordered_rows_equal(actual_rows: list[object], expected_rows: list[object]) -> bool:
    if len(actual_rows) != len(expected_rows):
        return False
    if len(actual_rows) > 200:
        a_counts = Counter(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in actual_rows)
        e_counts = Counter(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in expected_rows)
        return a_counts == e_counts
    used = [False] * len(actual_rows)
    for exp in expected_rows:
        matched = False
        for idx, act in enumerate(actual_rows):
            if not used[idx] and _values_equal(act, exp):
                used[idx] = True
                matched = True
                break
        if not matched:
            return False
    return True


def _normalize_compare(actual: str, expected: str, *, unordered_rows: bool = False) -> bool:
    a_clean = actual.strip()
    e_clean = expected.strip()
    if a_clean == e_clean:
        return True
    try:
        a_val = json.loads(a_clean)
        e_val = json.loads(e_clean)
    except (ValueError, TypeError):
        return False
    if _values_equal(a_val, e_val):
        return True
    if unordered_rows and isinstance(a_val, list) and isinstance(e_val, list):
        return _unordered_rows_equal(a_val, e_val)
    return False


def _sandbox_env() -> dict[str, str]:
    path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    env = {"PATH": path, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    if os.name == "nt" and "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return env


def _run_subprocess(cmd: list[str], cwd: str, stdin_text: str, timeout: float,
                    env: dict[str, str] | None = None) -> tuple[int, str, str, int]:
    started = perf_counter()
    with tempfile.TemporaryFile(dir=cwd) as stdout, tempfile.TemporaryFile(dir=cwd) as stderr:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                              cwd=cwd, env=_sandbox_env() | (env or {}),
                              start_new_session=os.name != "nt", **candidate_process_options()) as process:
            try:
                process.communicate(input=stdin_text.encode("utf-8"), timeout=timeout)
            except subprocess.TimeoutExpired:
                return -1, "", f"Hết thời gian thực thi ({timeout:.1f}s).", int((perf_counter() - started) * 1000)
            finally:
                _stop_process_group(process)
            elapsed = int((perf_counter() - started) * 1000)
            return process.returncode, _read_output(stdout), _read_output(stderr), elapsed


def _read_output(stream) -> str:
    stream.seek(0)
    return _clip(stream.read(4 * (MAX_OUTPUT_CHARS + 1)).decode("utf-8", errors="replace"))


def _stop_process_group(process: subprocess.Popen) -> None:
    if os.name == "nt":
        if process.poll() is None:
            process.kill()
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _python_harness(entry_point: str, tmpdir: str) -> str:
    return (
        "import sys\n"
        f"_app_dir = {APP_DIR!r}\n"
        f"_tmp_dir = {tmpdir!r}\n"
        "sys.path.insert(0, _app_dir)\n"
        "from sandbox_shims import install_shims, invoke_entry_point, resolve_entry_point\n"
        "install_shims()\n"
        "sys.path = [p for p in sys.path if p != _app_dir]\n"
        "sys.path.insert(0, _tmp_dir)\n"
        "import solution\n"
        f"fn, err = resolve_entry_point(solution, {entry_point!r})\n"
        "if not callable(fn):\n"
        "    sys.stderr.write(err)\n"
        "    sys.exit(2)\n"
        "sys.stdout.write(invoke_entry_point(fn, sys.stdin.read()))\n"
    )


def _python_free_runner(sol_path: str, tmpdir: str) -> str:
    return (
        "import runpy, sys\n"
        f"_app_dir = {APP_DIR!r}\n"
        f"_tmp_dir = {tmpdir!r}\n"
        "sys.path.insert(0, _app_dir)\n"
        "from sandbox_shims import install_shims\n"
        "install_shims()\n"
        "sys.path = [p for p in sys.path if p != _app_dir]\n"
        "sys.path.insert(0, _tmp_dir)\n"
        f"runpy.run_path({sol_path!r}, run_name='__main__')\n"
    )


def _node_harness(entry_point: str, solution: Path, local_entry: str) -> str:
    is_esm = solution.suffix == ".mjs"
    load = "await import" if is_esm else "require"
    return (
        "const fs = require('fs');\n"
        "(async () => {\n"
        f"const mod = {load}('./{solution.name}');\n"
        f"const name = {json.dumps(entry_point)};\n"
        f"const localEntry = {json.dumps(local_entry)};\n"
        f"const defaultExport = {'mod.default' if is_esm else 'undefined'};\n"
        "let fn = typeof mod === 'function' ? mod : (mod && mod[name]);\n"
        "if (typeof fn !== 'function' && typeof defaultExport === 'function') fn = defaultExport;\n"
        "if (typeof fn !== 'function' && defaultExport) fn = defaultExport[name];\n"
        "if (typeof fn !== 'function' && localEntry && mod) fn = mod[localEntry];\n"
        "function onlyFunction(value) {\n"
        "  if (!value || typeof value !== 'object') return undefined;\n"
        "  const fns = Object.values(value).filter(item => typeof item === 'function');\n"
        "  return fns.length === 1 ? fns[0] : undefined;\n"
        "}\n"
        "if (typeof fn !== 'function') fn = onlyFunction(mod) ?? onlyFunction(defaultExport);\n"
        "if (typeof fn !== 'function') {\n"
        "  process.stderr.write('Không tìm thấy hàm ' + name);\n"
        "  process.exit(2);\n"
        "}\n"
        "function parseParams(target) {\n"
        "  const src = Function.prototype.toString.call(target)\n"
        "    .replace(/\\/\\*[\\s\\S]*?\\*\\//g, '')\n"
        "    .replace(/\\/\\/[^\\n]*/g, '')\n"
        "    .trim();\n"
        "  const singleArrow = /^(?:async\\s+)?([A-Za-z_$][\\w$]*)\\s*=>/.exec(src);\n"
        "  if (singleArrow) {\n"
        "    return { names: [singleArrow[1]], requiredNames: [singleArrow[1]], requiredCount: 1, destructured: false, hasRest: false };\n"
        "  }\n"
        "  const start = src.indexOf('(');\n"
        "  if (start === -1) return { names: [], requiredNames: [], requiredCount: target.length, destructured: false, hasRest: false };\n"
        "  let depth = 0, quote = '', escaped = false, end = -1;\n"
        "  for (let i = start; i < src.length; i++) {\n"
        "    const ch = src[i];\n"
        "    if (quote) {\n"
        "      if (escaped) escaped = false;\n"
        "      else if (ch === '\\\\') escaped = true;\n"
        "      else if (ch === quote) quote = '';\n"
        "      continue;\n"
        "    }\n"
        "    if (ch === '\\'' || ch === '\"' || ch === '`') { quote = ch; continue; }\n"
        "    if (ch === '(' || ch === '[' || ch === '{') depth++;\n"
        "    else if (ch === ')' || ch === ']' || ch === '}') {\n"
        "      depth--;\n"
        "      if (depth === 0 && ch === ')') { end = i; break; }\n"
        "    }\n"
        "  }\n"
        "  if (end === -1) return { names: [], requiredNames: [], requiredCount: target.length, destructured: false, hasRest: false };\n"
        "  const body = src.slice(start + 1, end).trim();\n"
        "  if (!body) return { names: [], requiredNames: [], requiredCount: 0, destructured: false, hasRest: false };\n"
        "  const parts = [];\n"
        "  let cur = '', d = 0; quote = ''; escaped = false;\n"
        "  for (let i = 0; i < body.length; i++) {\n"
        "    const ch = body[i];\n"
        "    if (quote) {\n"
        "      cur += ch;\n"
        "      if (escaped) escaped = false;\n"
        "      else if (ch === '\\\\') escaped = true;\n"
        "      else if (ch === quote) quote = '';\n"
        "      continue;\n"
        "    }\n"
        "    if (ch === '\\'' || ch === '\"' || ch === '`') { quote = ch; cur += ch; continue; }\n"
        "    if (ch === '(' || ch === '[' || ch === '{') { d++; cur += ch; continue; }\n"
        "    if (ch === ')' || ch === ']' || ch === '}') { d--; cur += ch; continue; }\n"
        "    if (ch === ',' && d === 0) { parts.push(cur.trim()); cur = ''; continue; }\n"
        "    cur += ch;\n"
        "  }\n"
        "  if (cur.trim()) parts.push(cur.trim());\n"
        "  const names = [], requiredNames = [];\n"
        "  let requiredCount = 0, destructured = false, hasRest = false;\n"
        "  for (const p of parts) {\n"
        "    let eqIdx = -1, pd = 0; quote = ''; escaped = false;\n"
        "    for (let i = 0; i < p.length; i++) {\n"
        "      const ch = p[i];\n"
        "      if (quote) {\n"
        "        if (escaped) escaped = false;\n"
        "        else if (ch === '\\\\') escaped = true;\n"
        "        else if (ch === quote) quote = '';\n"
        "        continue;\n"
        "      }\n"
        "      if (ch === '\\'' || ch === '\"' || ch === '`') { quote = ch; continue; }\n"
        "      if (ch === '(' || ch === '[' || ch === '{') pd++;\n"
        "      else if (ch === ')' || ch === ']' || ch === '}') pd--;\n"
        "      else if (ch === '=' && pd === 0 && p[i + 1] !== '>') { eqIdx = i; break; }\n"
        "    }\n"
        "    const lhs = (eqIdx >= 0 ? p.slice(0, eqIdx) : p).trim();\n"
        "    const isRest = lhs.startsWith('...');\n"
        "    if (isRest) hasRest = true;\n"
        "    if (lhs.startsWith('{') || lhs.startsWith('[')) {\n"
        "      destructured = true;\n"
        "      names.push('');\n"
        "      if (eqIdx === -1 && !isRest) requiredCount++;\n"
        "    } else {\n"
        "      const paramName = lhs.replace(/^\\.\\.\\./, '').trim();\n"
        "      names.push(paramName);\n"
        "      if (eqIdx === -1 && !isRest) {\n"
        "        requiredCount++;\n"
        "        requiredNames.push(paramName);\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "  return { names, requiredNames, requiredCount, destructured, hasRest };\n"
        "}\n"
        "const raw = fs.readFileSync(0, 'utf8');\n"
        "let arg;\n"
        "if (raw.trim()) {\n"
        "  try { arg = JSON.parse(raw); } catch { arg = raw.trim(); }\n"
        "}\n"
        "const meta = parseParams(fn);\n"
        "const totalParams = meta.names.length;\n"
        "const paramSet = new Set(meta.names.filter(Boolean));\n"
        "  let out;\n"
        "  if (totalParams === 0 && !meta.hasRest) {\n"
        "    out = await fn();\n"
        "  } else if (\n"
        "    arg !== null && typeof arg === 'object' && !Array.isArray(arg)\n"
        "    && !meta.destructured && totalParams > 1\n"
        "    && Object.keys(arg).length > 0\n"
        "    && Object.keys(arg).every(k => paramSet.has(k))\n"
        "    && meta.requiredNames.every(k => Object.prototype.hasOwnProperty.call(arg, k))\n"
        "  ) {\n"
        "    const vals = meta.names.map(k => Object.prototype.hasOwnProperty.call(arg, k) ? arg[k] : undefined);\n"
        "    out = await fn(...vals);\n"
        "  } else if (totalParams === 1 && !meta.hasRest) {\n"
        "    out = await fn(arg);\n"
        "  } else if (\n"
        "    Array.isArray(arg)\n"
        "    && ((meta.hasRest && arg.length >= meta.requiredCount)\n"
        "      || (arg.length >= meta.requiredCount && arg.length <= totalParams))\n"
        "  ) {\n"
        "    out = await fn(...arg);\n"
        "  } else {\n"
        "    out = await fn(arg);\n"
        "  }\n"
        "  process.stdout.write(JSON.stringify(out === undefined ? null : out));\n"
        "})().catch(err => {\n"
        "  process.stderr.write(String(err && err.stack ? err.stack : err));\n"
        "  process.exit(1);\n"
        "});\n"
    )


def _execute_python(req: ExecuteRequest) -> ExecuteResponse:
    with tempfile.TemporaryDirectory(prefix="smile-py-") as tmpdir:
        give_to_candidate(Path(tmpdir))
        sol_path = os.path.join(tmpdir, "solution.py")
        with open(sol_path, "w", encoding="utf-8") as handle:
            handle.write(req.code)
        syntax = _run_subprocess([sys.executable, "-m", "py_compile", sol_path], tmpdir, "", req.timeout_seconds)
        if syntax[0] != 0:
            return ExecuteResponse(language="python", total=len(req.cases), compile_error=syntax[2] or "Lỗi cú pháp Python")
        if not req.cases:
            free_path = os.path.join(tmpdir, "run_free.py")
            with open(free_path, "w", encoding="utf-8") as handle:
                handle.write(_python_free_runner(sol_path, tmpdir))
            rc, out, err, _ = _run_subprocess([sys.executable, "-I", free_path], tmpdir, "", req.timeout_seconds)
            return ExecuteResponse(language="python", compile_error=err if rc != 0 else "", stdout=out)
        if req.entry_point:
            harness_path = os.path.join(tmpdir, "harness.py")
            with open(harness_path, "w", encoding="utf-8") as handle:
                handle.write(_python_harness(req.entry_point, tmpdir))
            cmd = [sys.executable, "-I", harness_path]
        else:
            free_path = os.path.join(tmpdir, "run_free.py")
            with open(free_path, "w", encoding="utf-8") as handle:
                handle.write(_python_free_runner(sol_path, tmpdir))
            cmd = [sys.executable, "-I", free_path]
        results = _run_cases(cmd, tmpdir, req.cases, req.timeout_seconds)
        passed = sum(1 for item in results if item.passed)
        return ExecuteResponse(language="python", passed=passed, total=len(results), results=results)


_JS_RESERVED_WORDS = frozenset((
    "await break case catch class const continue debugger default delete do else enum export extends "
    "false finally for function if implements import in instanceof interface let new null package "
    "private protected public return static super switch this throw true try typeof var void while with yield"
).split())


def _javascript_source(request: ExecuteRequest, suffix: str) -> tuple[str, str]:
    """Expose an unexported entry point without changing how explicit exports are resolved."""
    source, name = request.code, request.entry_point
    if not request.cases or not name.replace("$", "_").isidentifier() or name in _JS_RESERVED_WORDS:
        return source, ""
    if suffix == ".cjs" and "module.exports" in source:
        return source, ""
    binding = f"__smile_entry_{uuid4().hex}"
    if suffix == ".mjs":
        return source + f"\n;export const {binding} = typeof {name} === 'function' ? {name} : undefined;\n", binding
    return source + f"\n;if (typeof {name} === 'function') module.exports.{binding} = {name};\n", binding


def _prepare_javascript(request: ExecuteRequest, node: str, workspace: Path) -> tuple[Path, str, str]:
    # Let Node choose the module format by parsing each explicit suffix.
    for suffix in (".cjs", ".mjs"):
        path = workspace / f"solution{suffix}"
        source, local_entry = _javascript_source(request, suffix)
        path.write_text(source, encoding="utf-8")
        status, _, error, _ = _run_subprocess([node, "--check", str(path)], str(workspace), "", request.timeout_seconds)
        if status == 0:
            return path, local_entry, ""
        if status < 0:
            break
        path.unlink()
    return path, "", error or "Lỗi cú pháp JavaScript"


def _javascript_command(node: str, solution: Path) -> list[str]:
    if solution.suffix == ".cjs":
        return [node]
    # Older answers may combine require with ES exports.
    preloader = solution.with_name("require.cjs")
    preloader.write_text("globalThis.require = require('node:module').createRequire(__filename);\n", encoding="utf-8")
    return [node, "--require", str(preloader)]


def _execute_javascript(req: ExecuteRequest) -> ExecuteResponse:
    node_bin = shutil.which("node")
    if not node_bin:
        return ExecuteResponse(language="javascript", total=len(req.cases), compile_error="Node.js runtime không khả dụng.")
    with tempfile.TemporaryDirectory(prefix="smile-js-") as tmpdir:
        workspace = Path(tmpdir)
        give_to_candidate(workspace)
        solution, local_entry, error = _prepare_javascript(req, node_bin, workspace)
        if error:
            return ExecuteResponse(language="javascript", total=len(req.cases), compile_error=error)
        command = _javascript_command(node_bin, solution)
        if not req.cases:
            rc, out, err, _ = _run_subprocess([*command, str(solution)], tmpdir, "", req.timeout_seconds)
            return ExecuteResponse(language="javascript", compile_error=err if rc != 0 else "", stdout=out)
        executable = solution
        if req.entry_point:
            executable = workspace / "harness.cjs"
            executable.write_text(_node_harness(req.entry_point, solution, local_entry), encoding="utf-8")
        results = _run_cases([*command, str(executable)], tmpdir, req.cases, req.timeout_seconds)
        return ExecuteResponse(language="javascript", passed=sum(item.passed for item in results),
                               total=len(results), results=results)


def _run_cases(cmd: list[str], cwd: str, cases: list[TestCaseInput], timeout: float,
               *, compare=_normalize_compare, env: dict[str, str] | None = None,
               total_timeout: float | None = None) -> list[CaseResult]:
    results: list[CaseResult] = []
    started = perf_counter()
    for case in cases:
        remaining = timeout if total_timeout is None else min(timeout, total_timeout - (perf_counter() - started))
        if remaining <= 0:
            results.append(CaseResult(name=case.name, passed=False, error="Đã hết thời gian chạy bộ test."))
            continue
        rc, out, err, elapsed = _run_subprocess(cmd, cwd, case.input_data, remaining, env)
        if rc != 0:
            results.append(CaseResult(
                name=case.name, passed=False, actual_output=out.strip(),
                expected_output=case.expected_output.strip(), error=err.strip() or f"Exit code {rc}", elapsed_ms=elapsed,
            ))
        else:
            ok = compare(out, case.expected_output)
            results.append(CaseResult(
                name=case.name, passed=ok, actual_output=out.strip(),
                expected_output=case.expected_output.strip(), elapsed_ms=elapsed,
            ))
    return results


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split candidate SQL safely on top-level semicolons, respecting quotes and comments."""
    statements: list[str] = []
    cur: list[str] = []
    i, n = 0, len(sql_text)
    quote = ""
    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""
        if quote:
            cur.append(ch)
            if ch == quote:
                if nxt == quote:
                    cur.append(nxt)
                    i += 2
                    continue
                quote = ""
            i += 1
            continue
        if ch == "-" and nxt == "-":
            end = sql_text.find("\n", i)
            if end == -1:
                break
            cur.append("\n")
            i = end + 1
            continue
        if ch == "/" and nxt == "*":
            end = sql_text.find("*/", i + 2)
            if end == -1:
                break
            cur.append(" ")
            i = end + 2
            continue
        if ch in {"'", '"'}:
            quote = ch
            cur.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(cur).strip()
            if stmt:
                statements.append(stmt)
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        statements.append(tail)
    return statements


def _run_sql_once(setup_sql: str, extra_sql: str, candidate_sql: str, timeout: float) -> tuple[str, str]:
    if _FORBIDDEN_SQL.search(candidate_sql):
        return "", "Câu lệnh SQL chứa từ khóa không được phép trong sandbox."
    statements = _split_sql_statements(candidate_sql)
    if not statements:
        return "", "Câu lệnh SQL đang trống."
    deadline = perf_counter() + timeout
    conn = sqlite3.connect(":memory:")
    try:
        conn.set_progress_handler(lambda: int(perf_counter() >= deadline), 1000)
        if setup_sql.strip():
            conn.executescript(setup_sql)
        if extra_sql.strip():
            conn.executescript(extra_sql)
        last_rows: list[list[object]] = []
        for stmt in statements:
            cursor = conn.execute(stmt)
            if cursor.description:
                last_rows = [list(row) for row in cursor.fetchall()]
        return _clip(json.dumps(last_rows, ensure_ascii=False)), ""
    except sqlite3.Error as exc:
        if perf_counter() >= deadline:
            return "", f"Hết thời gian thực thi ({timeout:.1f}s)."
        return "", str(exc)
    finally:
        conn.close()


def _execute_sql(req: ExecuteRequest) -> ExecuteResponse:
    if not req.cases:
        out, err = _run_sql_once(req.setup_sql, "", req.code, req.timeout_seconds)
        return ExecuteResponse(language="sql", compile_error=err, stdout=out)
    cleaned_sql = _SQL_LINE_COMMENT.sub("", _SQL_BLOCK_COMMENT.sub("", req.code))
    unordered_rows = not bool(_SQL_ORDER_BY.search(cleaned_sql))
    results: list[CaseResult] = []
    for case in req.cases:
        started = perf_counter()
        out, err = _run_sql_once(req.setup_sql, case.input_data, req.code, req.timeout_seconds)
        elapsed = int((perf_counter() - started) * 1000)
        ok = (not err) and _normalize_compare(out, case.expected_output, unordered_rows=unordered_rows)
        results.append(CaseResult(
            name=case.name, passed=ok, actual_output=out,
            expected_output=case.expected_output.strip(), error=err, elapsed_ms=elapsed,
        ))
    passed = sum(1 for item in results if item.passed)
    return ExecuteResponse(language="sql", passed=passed, total=len(results), results=results)


@app.get("/health")
def health():
    languages = ["python", "javascript", "sql"]
    if os.getenv("CODE_RUNNER_COMPILED") == "true":
        languages.extend(COMPILED_LANGUAGES)
    return {"status": "ok", "languages": languages, "shims": active_shims(),
            "execution_mode": os.getenv("CODE_RUNNER_ISOLATION", "local"),
            "execution_workers": EXECUTION_WORKERS}


@app.post("/execute", response_model=ExecuteResponse)
def execute(request: ExecuteRequest) -> ExecuteResponse:
    _require_runtime(request)
    try:
        job = execution_queue.enqueue(lambda: _execute(request), request.purpose)
        return job.result.result(timeout=EXECUTION_LIMIT_SECONDS + 40)
    except (QueueBusy, JobExpired, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Sandbox đang bận, vui lòng thử lại.") from exc
    except IsolationUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/jobs", response_model=PreviewResult, status_code=202)
async def enqueue_preview(request: PreviewRequest) -> PreviewResult:
    _require_runtime(request)
    def run() -> ExecuteResponse:
        return _execute(request)

    try:
        job = execution_queue.enqueue(run, "async_preview", scope=request.scope, request_id=request.request_id)
    except QueueBusy as exc:
        raise HTTPException(status_code=429, detail="Sandbox đang bận, vui lòng thử lại.",
                            headers={"Retry-After": "3"}) from exc
    return _preview_result(job)


@app.get("/jobs/{job_id}", response_model=PreviewResult)
async def read_preview(job_id: UUID, scope: str) -> PreviewResult:
    job = execution_queue.get(job_id, scope)
    if job is None:
        raise HTTPException(status_code=404, detail="Kết quả chạy thử đã hết hạn.")
    return _preview_result(job)


def _preview_result(job: Job[ExecuteResponse]) -> PreviewResult:
    if not job.result.done():
        return PreviewResult(job_id=job.id, status="running" if job.result.running() else "queued")
    try:
        return PreviewResult(job_id=job.id, status="completed", result=job.result.result())
    except JobExpired:
        return PreviewResult(job_id=job.id, status="expired")
    except (OSError, RuntimeError, TimeoutError):
        return PreviewResult(job_id=job.id, status="failed")


def _require_runtime(request: ExecuteRequest) -> None:
    if request.language in COMPILED_LANGUAGES and os.getenv("CODE_RUNNER_COMPILED") != "true":
        raise HTTPException(status_code=503, detail={
            "code": "SANDBOX_LANGUAGE_UNAVAILABLE", "message": "Ngôn ngữ này chưa được bật trong sandbox.",
        })


def _execute(request: ExecuteRequest) -> ExecuteResponse:
    mode = os.getenv("CODE_RUNNER_ISOLATION", "local")
    if mode == "docker":
        return _execute_isolated(request)
    if mode != "local":
        raise IsolationUnavailable("Cấu hình cô lập của sandbox không hợp lệ.")
    return _execute_inline(request)


def request_cache_key(request: ExecuteRequest) -> CacheKey | None:
    if request.language in COMPILED_LANGUAGES and request.scope and request.purpose in {"preview", "submission"}:
        return cache_key(request.scope, request.language, request.code)
    return None


def _execute_isolated(request: ExecuteRequest) -> ExecuteResponse:
    key = request_cache_key(request)
    artifact = compilation_cache.get(key) if key else None
    try:
        reply = docker_job({"request": request.model_dump(mode="json"), "artifact": pack_artifact(artifact)})
        result = ExecuteResponse.model_validate(reply["result"])
        if result.language != request.language:
            raise ValueError("Mismatched sandbox result language")
        if key and not artifact and request.purpose == "preview":
            updated = unpack_artifact(reply.get("artifact", []))
            if updated is not None:
                compilation_cache.put(key, updated)
        return result
    except JobLimitExceeded as exc:
        return ExecuteResponse(language=request.language, total=len(request.cases), compile_error=str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        raise IsolationUnavailable("Kết quả sandbox không hợp lệ.") from exc


def _execute_inline(request: ExecuteRequest) -> ExecuteResponse:
    if request.language == "python":
        return _execute_python(request)
    if request.language == "javascript":
        return _execute_javascript(request)
    if request.language == "sql":
        return _execute_sql(request)
    return _execute_compiled(request, request.language)


def _same_stdout(actual: str, expected: str) -> bool:
    return actual.strip() == expected.strip()


def _execute_compiled(request: ExecuteRequest, language: CompiledLanguage) -> ExecuteResponse:
    work_dir = os.environ.get("CODE_RUNNER_WORK_DIR")
    with tempfile.TemporaryDirectory(prefix=f"smile-{language}-", dir=work_dir) as path:
        workspace = Path(path)
        give_to_candidate(workspace)
        program = prepare(language, request.code, workspace)
        build = _compile_program(request, program)
        outcome = _compiled_result(request, program, build.error)
        outcome.compile_cache_hit = build.cache_hit
        outcome.compile_ms = build.elapsed_ms
        return outcome


@dataclass(frozen=True)
class CompileResult:
    cache_hit: bool
    elapsed_ms: int
    error: str = ""


def _compile_program(request: ExecuteRequest, program: Program) -> CompileResult:
    key = request_cache_key(request)
    if key is not None and compilation_cache.restore(key, program.artifacts):
        return CompileResult(True, 0)
    started = perf_counter()
    program.prepare_build()
    try:
        rc, out, err, _ = _run_subprocess(program.build, str(program.artifacts.parent), "", COMPILE_TIMEOUT, program.env)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Compiler for {request.language} is unavailable") from exc
    elapsed = round((perf_counter() - started) * 1000)
    if rc:
        return CompileResult(False, elapsed, err or out or "Biên dịch thất bại.")
    if key is not None and request.purpose == "preview":
        # Snapshot compiler output before the candidate program can modify its workspace.
        compilation_cache.remember(key, program.artifacts)
    return CompileResult(False, elapsed)


def _compiled_result(request: ExecuteRequest, program: Program, error: str) -> ExecuteResponse:
    if error:
        return ExecuteResponse(language=request.language, total=len(request.cases), compile_error=error)
    path = str(program.artifacts.parent)
    if not request.cases:
        rc, out, err, _ = _run_subprocess(program.run, path, "", request.timeout_seconds, program.env)
        return ExecuteResponse(language=request.language, compile_error=err if rc else "", stdout=out)
    results = _run_cases(program.run, path, request.cases, request.timeout_seconds,
                         compare=_same_stdout, env=program.env, total_timeout=30)
    return ExecuteResponse(language=request.language, passed=sum(case.passed for case in results),
                           total=len(results), results=results)
