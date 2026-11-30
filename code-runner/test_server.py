"""Unit tests for the standalone code-runner FastAPI sandbox service."""
import importlib.util
import shutil
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import server
from server import app
import compilation_cache
import execution_queue
from compilation_cache import CompilationCache, cache_key, pack_artifact, unpack_artifact
from isolated_execution import IsolationUnavailable
from execution_queue import ExecutionQueue, JobExpired, QueueBusy


client = TestClient(app)
HAS_FAKEREDIS = importlib.util.find_spec("redis") is not None and importlib.util.find_spec("fakeredis") is not None
HAS_MONGOMOCK = importlib.util.find_spec("pymongo") is not None and importlib.util.find_spec("mongomock") is not None
HAS_NODE = shutil.which("node") is not None


def test_health_lists_supported_languages_and_shims():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["languages"] == ["python", "javascript", "sql"]
    assert isinstance(body["shims"], list)


def test_isolated_mode_does_not_fall_back_when_docker_is_unavailable(monkeypatch):
    monkeypatch.setenv("CODE_RUNNER_ISOLATION", "docker")

    def unavailable(_):
        raise IsolationUnavailable("Docker sandbox không khả dụng.")

    monkeypatch.setattr(server, "docker_job", unavailable)
    monkeypatch.setattr(server, "_execute_inline", lambda _: pytest.fail("Unisolated execution"))
    response = client.post("/execute", json={"language": "python", "code": "print(1)"})
    assert response.status_code == 503, response.text


def test_build_artifact_round_trip_rejects_unsafe_files(tmp_path):
    workspace = tmp_path / "build"
    workspace.mkdir()
    (workspace / "Main.class").write_bytes(b"class content")
    cache = CompilationCache()
    key = cache_key("session:turn", "java", "code")
    cache.remember(key, workspace)
    exported = pack_artifact(cache.get(key))
    imported = unpack_artifact(exported)
    assert imported.files[0].content == b"class content"
    with pytest.raises(ValueError, match="path"):
        unpack_artifact([exported[0] | {"path": "../Main.class"}])


def test_execute_python_multi_arg_list_dict_bytes_and_sql():
    py_res = client.post("/execute", json={
        "language": "python",
        "code": "def combine(user_id, data):\n    return f'{user_id}:{data}'\n",
        "entry_point": "combine",
        "cases": [
            {"name": "list_args", "input_data": '["u1", "Alice"]', "expected_output": '"u1:Alice"'},
            {"name": "dict_kwargs", "input_data": '{"user_id": "u2", "data": "Bob"}', "expected_output": '"u2:Bob"'},
        ],
    })
    assert py_res.status_code == 200
    assert py_res.json()["passed"] == 2 and py_res.json()["total"] == 2

    bytes_res = client.post("/execute", json={
        "language": "python",
        "code": "def echo_bytes(val):\n    return val.encode('utf-8')\n",
        "entry_point": "echo_bytes",
        "cases": [{"name": "bytes_ok", "input_data": '"ok"', "expected_output": '"ok"'}],
    })
    assert bytes_res.status_code == 200
    assert bytes_res.json()["passed"] == 1

    sql_res = client.post("/execute", json={
        "language": "sql",
        "setup_sql": "CREATE TABLE items(id INT, qty INT); INSERT INTO items VALUES (1, 10), (2, 0);",
        "code": "SELECT id FROM items WHERE qty > 0;",
        "cases": [{"name": "c1", "input_data": "", "expected_output": "[[1]]"}],
    })
    assert sql_res.status_code == 200
    assert sql_res.json()["passed"] == 1 and sql_res.json()["total"] == 1


def test_single_function_fallback_and_multi_function_error_hint():
    single = client.post("/execute", json={
        "language": "python",
        "code": "def save_and_get_user(user_id, data):\n    return f'{user_id}:{data}'\n",
        "entry_point": "save_and_get",
        "cases": [{"name": "fallback_ok", "input_data": '["u1", "Alice"]', "expected_output": '"u1:Alice"'}],
    })
    assert single.status_code == 200
    assert single.json()["passed"] == 1 and single.json()["total"] == 1

    ambiguous = client.post("/execute", json={
        "language": "python",
        "code": "def helper_a(x): return x\ndef helper_b(x): return x\n",
        "entry_point": "save_and_get",
        "cases": [{"name": "multi", "input_data": "1", "expected_output": "1"}],
    })
    assert ambiguous.status_code == 200
    assert ambiguous.json()["passed"] == 0
    assert "helper_a" in ambiguous.json()["results"][0]["error"]
    assert "helper_b" in ambiguous.json()["results"][0]["error"]


@pytest.mark.skipif(not HAS_FAKEREDIS, reason="redis/fakeredis not installed in host test env")
def test_execute_redis_in_memory_shim_and_isolation():
    code = (
        "import redis\n"
        "r = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)\n"
        "def save_and_get_user(user_id, data):\n"
        "    key = f'user:{user_id}'\n"
        "    r.set(key, data, ex=3600)\n"
        "    return {'value': r.get(key), 'has_ttl': r.ttl(key) > 0, 'keys': len(r.keys('user:*'))}\n"
    )
    res = client.post("/execute", json={
        "language": "python",
        "code": code,
        "entry_point": "save_and_get_user",
        "cases": [
            {
                "name": "list_case",
                "input_data": '["101", "Alice"]',
                "expected_output": '{"value": "Alice", "has_ttl": true, "keys": 1}',
            },
            {
                "name": "dict_case_isolated",
                "input_data": '{"user_id": "202", "data": "Bob"}',
                "expected_output": '{"value": "Bob", "has_ttl": true, "keys": 1}',
            },
        ],
    })
    assert res.status_code == 200
    body = res.json()
    assert body["passed"] == 2 and body["total"] == 2, body

    free_res = client.post("/execute", json={
        "language": "python",
        "code": (
            "import redis\n"
            "r = redis.from_url('redis://localhost:6379/0', decode_responses=True)\n"
            "r.set('k', 'v', ex=60)\n"
            "print(r.get('k'))\n"
        ),
    })
    assert free_res.status_code == 200
    assert free_res.json()["compile_error"] == ""
    assert free_res.json()["stdout"].strip() == "v"


@pytest.mark.skipif(not HAS_MONGOMOCK, reason="pymongo/mongomock not installed in host test env")
def test_execute_pymongo_in_memory_shim():
    code = (
        "from pymongo import MongoClient\n"
        "client = MongoClient('mongodb://localhost:27017')\n"
        "def save_doc(name):\n"
        "    col = client['app']['users']\n"
        "    col.insert_one({'name': name})\n"
        "    return col.count_documents({'name': name})\n"
    )
    res = client.post("/execute", json={
        "language": "python",
        "code": code,
        "entry_point": "save_doc",
        "cases": [{"name": "insert_and_count", "input_data": '"Lan"', "expected_output": "1"}],
    })
    assert res.status_code == 200
    body = res.json()
    assert body["passed"] == 1 and body["total"] == 1, body


@pytest.mark.skipif(not HAS_NODE, reason="node runtime not installed in host test env")
def test_execute_javascript_kwargs_default_params_and_async():
    kwargs_and_defaults = client.post("/execute", json={
        "language": "javascript",
        "code": "function formatOrder(userId, prefix = 'ORD') { return `${prefix}:${userId}`; }",
        "entry_point": "formatOrder",
        "cases": [
            {"name": "dict_full", "input_data": '{"userId": "42", "prefix": "VIP"}', "expected_output": '"VIP:42"'},
            {"name": "dict_default", "input_data": '{"userId": "42"}', "expected_output": '"ORD:42"'},
            {"name": "array_args", "input_data": '["7", "PRO"]', "expected_output": '"PRO:7"'},
            {"name": "single_scalar", "input_data": '"9"', "expected_output": '"ORD:9"'},
        ],
    })
    assert kwargs_and_defaults.status_code == 200
    body = kwargs_and_defaults.json()
    assert body["passed"] == 4 and body["total"] == 4, body

    async_res = client.post("/execute", json={
        "language": "javascript",
        "code": "async function sumAsync(a, b = 10) { return Promise.resolve(a + b); }",
        "entry_point": "sumAsync",
        "cases": [
            {"name": "async_array", "input_data": "[5, 3]", "expected_output": "8"},
            {"name": "async_kwargs_default", "input_data": '{"a": 5}', "expected_output": "15"},
        ],
    })
    assert async_res.status_code == 200
    async_body = async_res.json()
    assert async_body["passed"] == 2 and async_body["total"] == 2, async_body

    destructured = client.post("/execute", json={
        "language": "javascript",
        "code": "function sumObj({ a, b }) { return a + b; }",
        "entry_point": "sumObj",
        "cases": [{"name": "destructured", "input_data": '{"a": 2, "b": 3}', "expected_output": "5"}],
    })
    assert destructured.status_code == 200
    assert destructured.json()["passed"] == 1

    single_obj = client.post("/execute", json={
        "language": "javascript",
        "code": "function countKeys(obj) { return Object.keys(obj).length; }",
        "entry_point": "countKeys",
        "cases": [{"name": "single_obj", "input_data": '{"obj": 1, "extra": 2}', "expected_output": "2"}],
    })
    assert single_obj.status_code == 200
    assert single_obj.json()["passed"] == 1


def test_execute_python_async_entry_point():
    res = client.post("/execute", json={
        "language": "python",
        "code": (
            "import asyncio\n"
            "async def fetch_sum(a, b=10):\n"
            "    await asyncio.sleep(0)\n"
            "    return a + b\n"
        ),
        "entry_point": "fetch_sum",
        "cases": [
            {"name": "async_list", "input_data": "[3, 4]", "expected_output": "7"},
            {"name": "async_kwargs_default", "input_data": '{"a": 5}', "expected_output": "15"},
        ],
    })
    assert res.status_code == 200
    body = res.json()
    assert body["compile_error"] == ""
    assert body["passed"] == 2 and body["total"] == 2, body


def test_sql_multi_statement_unordered_rows_float_tolerance_and_deterministic_set():
    # Multi-statement SQL (CREATE INDEX + SELECT + trailing comment) and unordered rows without ORDER BY
    sql_multi = client.post("/execute", json={
        "language": "sql",
        "setup_sql": "CREATE TABLE items(id INT, grp TEXT, val REAL); INSERT INTO items VALUES (1,'a',0.1),(2,'b',0.2),(3,'a',0.2);",
        "code": "CREATE INDEX idx_grp ON items(grp); SELECT grp, SUM(val) FROM items GROUP BY grp; -- trailing comment",
        "cases": [{"name": "unordered_and_float", "input_data": "", "expected_output": '[["b", 0.2], ["a", 0.3]]'}],
    })
    assert sql_multi.status_code == 200
    assert sql_multi.json()["passed"] == 1, sql_multi.json()

    # SQL WITH ORDER BY must still enforce exact row order
    sql_ordered = client.post("/execute", json={
        "language": "sql",
        "setup_sql": "CREATE TABLE nums(n INT); INSERT INTO nums VALUES (2),(1);",
        "code": "SELECT n FROM nums ORDER BY n ASC;",
        "cases": [{"name": "wrong_order_fails", "input_data": "", "expected_output": "[[2], [1]]"}],
    })
    assert sql_ordered.status_code == 200
    assert sql_ordered.json()["passed"] == 0

    # Float tolerance and deterministic set output in Python (while keeping True != 1 strict)
    py_float_set = client.post("/execute", json={
        "language": "python",
        "code": "def calc(a, b):\n    return {'sum': a + b, 'tags': {'b', 'a'}, 'flag': True}\n",
        "entry_point": "calc",
        "cases": [
            {"name": "float_and_set", "input_data": "[0.1, 0.2]", "expected_output": '{"sum": 0.3, "tags": ["a", "b"], "flag": true}'},
            {"name": "bool_not_int", "input_data": "[0.1, 0.2]", "expected_output": '{"sum": 0.3, "tags": ["a", "b"], "flag": 1}'},
        ],
    })
    assert py_float_set.status_code == 200
    body = py_float_set.json()
    assert body["results"][0]["passed"] is True, body
    assert body["results"][1]["passed"] is False, body


@pytest.mark.skipif(not HAS_NODE, reason="node runtime not installed in host test env")
def test_execute_javascript_supports_es_module_export_syntax():
    snippets = [
        ("export function add(a, b) { return a + b; }", "add"),
        ("export const add = (a, b) => a + b;", "add"),
        ("export default async function add(a, b) { return a + b; }", "add"),
        ("export default (a, b) => a + b;", "add"),
        ("function sumImpl(a, b) { return a + b; }\nexport { sumImpl as add };", "add"),
        ("export function customAdd(a, b) { return a + b; }", "add"),
        ("const assert = require('node:assert');\nexport function add(a, b) { assert.ok(a); return a + b; }", "add"),
    ]
    for code, entry_point in snippets:
        res = client.post("/execute", json={
            "language": "javascript",
            "code": code,
            "entry_point": entry_point,
            "cases": [{"name": "esm", "input_data": "[4, 6]", "expected_output": "10"}],
        })
        assert res.status_code == 200, code
        body = res.json()
        assert body["compile_error"] == "", (code, body)
        assert body["passed"] == 1 and body["total"] == 1, (code, body)


@pytest.mark.skipif(not HAS_NODE, reason="node runtime not installed in host test env")
@pytest.mark.parametrize("source", [
    'import {\n basename as base\n} from "node:path";\nexport function solve(value) { return base(value); }',
    'import path from "node:path";\nfunction solve(value) { return path.basename(value); }',
    'import * as path from "node:path";\nconst base = await Promise.resolve(path.basename);\nexport default base;',
    'const path = require("node:path");\nmodule.exports = { solve: value => path.basename(value) };',
], ids=["esm-named", "esm-implicit", "esm-default-await", "commonjs"])
def test_javascript_module_formats_work_in_preview_and_submission(source):
    scope = f"{uuid4()}:turn"
    sample = {"name": "sample", "input_data": '"src/hello.txt"', "expected_output": '"hello.txt"'}
    hidden = {"name": "hidden", "input_data": '"a/b.json"', "expected_output": '"b.json"'}
    payload = {"language": "javascript", "code": source, "entry_point": "solve", "scope": scope}
    accepted = client.post("/jobs", json=payload | {"request_id": str(uuid4()), "cases": [sample]})
    assert accepted.status_code == 202, accepted.text
    job = accepted.json()
    deadline = monotonic() + 8
    while job["status"] in {"queued", "running"} and monotonic() < deadline:
        sleep(0.02)
        job = client.get(f"/jobs/{job['job_id']}", params={"scope": scope}).json()
    assert job["status"] == "completed" and job["result"]["passed"] == 1, job

    submitted = client.post("/execute", json=payload | {"purpose": "submission", "cases": [sample, hidden]})
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["passed"] == result["total"] == 2, result


@pytest.mark.skipif(not HAS_NODE, reason="node runtime not installed in host test env")
def test_javascript_esm_runs_as_a_direct_script_without_an_entry_point():
    code = 'import path from "node:path";\nconsole.log(path.basename("src/main.js"));'
    result = client.post("/execute", json={"language": "javascript", "code": code}).json()
    assert result["stdout"].strip() == "main.js" and result["compile_error"] == "", result


def test_submission_takes_priority_over_waiting_previews():
    queue = ExecutionQueue[str | None]()
    ready, release = Event(), Event()
    order = []

    def first():
        ready.set()
        assert release.wait(5)
        return "first"

    running = queue.enqueue(first, "preview")
    assert ready.wait(5)
    previews = [queue.enqueue(lambda: order.append("preview"), "preview") for _ in range(8)]
    with pytest.raises(QueueBusy):
        queue.enqueue(lambda: None, "preview")
    reference = queue.enqueue(lambda: order.append("reference"), "reference")
    submission = queue.enqueue(lambda: order.append("submission"), "submission")
    release.set()
    assert running.result.result(timeout=5) == "first"
    for job in [submission, reference, *previews]:
        job.result.result(timeout=5)
    assert order == ["submission", "reference", *(["preview"] * 8)]


@pytest.mark.parametrize("capacity", [24, 48])
def test_async_preview_burst_keeps_submission_capacity_and_priority(capacity):
    queue = ExecutionQueue[None](async_preview_capacity=capacity)
    ready, release = Event(), Event()
    order = []

    def occupy_worker():
        ready.set()
        assert release.wait(5)

    running = queue.enqueue(occupy_worker, "async_preview", scope="active:turn")
    assert ready.wait(5)
    try:
        previews = [
            queue.enqueue(lambda: order.append("preview"), "async_preview", scope=f"user-{index}:turn")
            for index in range(capacity)
        ]
        with pytest.raises(QueueBusy):
            queue.enqueue(lambda: None, "async_preview", scope="overflow:turn")
        submissions = [queue.enqueue(lambda: order.append("submission"), "submission") for _ in range(16)]
    finally:
        release.set()

    for job in [running, *submissions, *previews]:
        job.result.result(timeout=5)
    assert order == ["submission"] * len(submissions) + ["preview"] * len(previews)


def test_two_workers_run_in_parallel_and_dispatch_submission_first():
    queue = ExecutionQueue[None](worker_count=2)
    first_started, second_started, submission_started = Event(), Event(), Event()
    release_first, release_second, release_submission = Event(), Event(), Event()

    def occupy_worker(started, release):
        started.set()
        assert release.wait(10)

    first = queue.enqueue(lambda: occupy_worker(first_started, release_first), "async_preview")
    second = queue.enqueue(lambda: occupy_worker(second_started, release_second), "async_preview")
    try:
        assert first_started.wait(5) and second_started.wait(5)
        assert first.result.running() and second.result.running()
        preview = queue.enqueue(lambda: None, "async_preview")
        submission = queue.enqueue(lambda: occupy_worker(submission_started, release_submission), "submission")
        release_first.set()
        assert submission_started.wait(5)
        assert second.result.running() and submission.result.running()
        assert not preview.result.running() and not preview.result.done()
    finally:
        release_first.set()
        release_second.set()
        release_submission.set()
    for job in [first, second, submission, preview]:
        job.result.result(timeout=5)


def test_async_preview_survives_the_legacy_deadline_then_expires(monkeypatch):
    now = 100
    monkeypatch.setattr(execution_queue, "monotonic", lambda: now)
    queue = ExecutionQueue[None]()
    ready, release = Event(), Event()

    def occupy_worker():
        ready.set()
        assert release.wait(5)

    running = queue.enqueue(occupy_worker, "submission")
    assert ready.wait(5)
    try:
        waiting = queue.enqueue(lambda: None, "async_preview", scope="user:turn")
        assert waiting.deadline == now + 55
        now += execution_queue.WAIT_LIMITS["preview"]
        assert queue.get(waiting.id, "user:turn") is waiting
        assert not waiting.result.done()
        now = waiting.deadline
        assert queue.get(waiting.id, "user:turn") is waiting
        with pytest.raises(JobExpired):
            waiting.result.result(timeout=0)
    finally:
        release.set()
    running.result.result(timeout=5)


def test_async_preview_result_is_scoped_and_idempotent():
    scope = f"{uuid4()}:turn"
    payload = {
        "language": "python", "code": "def double(n):\n    return n * 2", "entry_point": "double",
        "scope": scope, "request_id": str(uuid4()),
        "cases": [{"name": "double", "input_data": "3", "expected_output": "6"}],
    }
    accepted = client.post("/jobs", json=payload)
    assert accepted.status_code == 202
    job_id = accepted.json()["job_id"]
    assert client.post("/jobs", json=payload).json()["job_id"] == job_id
    assert client.get(f"/jobs/{job_id}", params={"scope": f"{uuid4()}:turn"}).status_code == 404

    deadline = monotonic() + 5
    while monotonic() < deadline:
        result = client.get(f"/jobs/{job_id}", params={"scope": scope}).json()
        if result["status"] == "completed":
            assert result["result"]["passed"] == 1
            return
        sleep(0.01)
    pytest.fail("Preview did not complete")


def test_sql_timeout_releases_the_shared_worker():
    long_query = "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n) SELECT SUM(i) FROM n"
    timed = client.post("/execute", json={"language": "sql", "code": long_query, "timeout_seconds": 0.2})
    assert timed.status_code == 200
    assert "Hết thời gian" in timed.json()["compile_error"]
    subsequent = client.post("/execute", json={"language": "sql", "code": "SELECT 2 + 3"})
    assert subsequent.json()["stdout"] == "[[5]]"


def test_compiler_cache_copies_immutable_output_for_exact_source_and_scope(tmp_path, monkeypatch):
    monkeypatch.setattr(compilation_cache, "monotonic", lambda: 100)
    source = tmp_path / "preview"
    source.mkdir()
    binary = source / "solution"
    binary.write_bytes(b"original compiler output")
    cache = CompilationCache()
    key = cache_key("session-a:turn-1", "cpp", "int main() {}")
    cache.remember(key, source)
    binary.write_bytes(b"different runtime output")

    destination = tmp_path / "submission"
    assert not cache.restore(cache_key("session-b:turn-1", "cpp", "int main() {}"), destination)
    assert not cache.restore(cache_key("session-a:turn-2", "cpp", "int main() {}"), destination)
    assert not cache.restore(cache_key("session-a:turn-1", "cpp", "int main() {return 0;}"), destination)
    assert cache.restore(key, destination)
    assert (destination / "solution").read_bytes() == b"original compiler output"

    monkeypatch.setattr(compilation_cache, "monotonic", lambda: 100 + compilation_cache.CACHE_TTL_SECONDS)
    assert not cache.restore(key, tmp_path / "expired")


def test_cpp_header_preserves_sources_with_leading_macros(tmp_path, monkeypatch):
    import compiled

    header = tmp_path / "prelude.hpp"
    header.with_suffix(".hpp.gch").touch()
    monkeypatch.setattr(compiled, "CPP_PRELUDE", header)
    ordinary = tmp_path / "plain"
    ordinary.mkdir()
    compatible = tmp_path / "compatible"
    compatible.mkdir()
    includes = "#include <iostream>\n#include <nlohmann/json.hpp>\n"
    assert "-include" not in compiled.prepare("cpp", "#define JSON_NOEXCEPTION\n" + includes, ordinary).build
    assert "-include" in compiled.prepare("cpp", includes, compatible).build
