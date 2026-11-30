"""Exercise the six runtimes and inspect isolation from inside disposable local jobs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import socket
from time import monotonic, sleep
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

PROGRAMS = {
    "python": ('import redis\ndef solve(n):\n    cache = redis.Redis()\n    cache.set("n", n)\n    return 2 * int(cache.get("n"))\n', "solve"),
    "javascript": ('import path from "node:path";\nfunction solve(value) { return path.basename(value); }', "solve"),
    "sql": ("SELECT x * 2 FROM inputs ORDER BY x;", ""),
    "java": ('''import com.fasterxml.jackson.databind.ObjectMapper;
public class Main {
  public static void main(String[] args) throws Exception {
    int n = new ObjectMapper().readTree(System.in).asInt();
    System.out.println(n * 2);
  }
}''', ""),
    "cpp": ('''#include <iostream>
#include <nlohmann/json.hpp>
int main() {
  nlohmann::json n;
  std::cin >> n;
  std::cout << n.get<int>() * 2 << '\\n';
}''', ""),
    "go": ('''package main
import (
  "fmt"
  "github.com/google/uuid"
)
func main() {
  var raw string
  fmt.Scan(&raw)
  fmt.Println(uuid.MustParse(raw).String())
}''', ""),
}
COMPILED = {"java", "cpp", "go"}


class UnixConnection(HTTPConnection):
    def __init__(self, path):
        super().__init__("code-runner", timeout=110)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def call(root: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if root.startswith("unix:"):
        connection = UnixConnection(root.removeprefix("unix:"))
        try:
            connection.request("POST" if data is not None else "GET", path, body=data, headers=headers)
            with connection.getresponse() as response:
                body = response.read()
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"{path} returned HTTP {response.status}: {body[:400]!r}")
                return json.loads(body)
        finally:
            connection.close()
    request = Request(root + path, data=data, headers=headers)
    with urlopen(request, timeout=110) as response:
        return json.load(response)


def testcase(language: str, name: str, value: int) -> dict:
    data, expected = str(value), str(value * 2)
    if language == "sql":
        data, expected = f"INSERT INTO inputs VALUES ({value});", f"[[{value * 2}]]"
    if language == "javascript":
        data, expected = json.dumps(f"src/file{value}.js"), json.dumps(f"file{value}.js")
    if language == "go":
        expected = f"01234567-89ab-4def-8000-{value:012x}"
        data = expected.upper()
    return {"name": name, "input_data": data, "expected_output": expected}


def preview(root: str, payload: dict) -> dict:
    job = call(root, "/jobs", payload | {"request_id": str(uuid4())})
    deadline = monotonic() + 110
    params = urlencode({"scope": payload["scope"]})
    while job["status"] in ("queued", "running") and monotonic() < deadline:
        sleep(0.1)
        job = call(root, f"/jobs/{job['job_id']}?{params}")
    assert job["status"] == "completed", job
    return job["result"]


def check_language(root: str, language: str) -> dict:
    code, entry = PROGRAMS[language]
    payload = {"language": language, "code": code, "entry_point": entry, "scope": f"{uuid4()}:turn"}
    if language == "sql":
        payload["setup_sql"] = "CREATE TABLE inputs(x INTEGER);"
    sample, hidden = testcase(language, "sample", 4), testcase(language, "hidden", 7)
    dry = preview(root, payload | {"cases": [sample]})
    assert dry["passed"] == dry["total"] == 1, (language, dry)
    submit = call(root, "/execute", payload | {"cases": [sample, hidden], "purpose": "submission"})
    assert submit["passed"] == submit["total"] == 2, (language, submit)
    if language in COMPILED:
        assert submit["compile_cache_hit"] and submit["compile_ms"] == 0, (language, submit)
    return {"language": language, "preview": "1/1", "submission": "2/2",
            "cache_hit": submit["compile_cache_hit"]}


def probe(root: str, value: str) -> dict:
    source = f'''import errno, json, os, resource, socket, time
from pathlib import Path
path = Path("/tmp/smile-isolation-probe")
with path.open("x") as handle:
    handle.write({value!r})
time.sleep(0.6)
status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":" in line)
def cgroup(name):
    return (Path("/sys/fs/cgroup") / name).read_text().strip()
with socket.socket() as client:
    client.settimeout(0.25)
    outbound_blocked = client.connect_ex(("192.0.2.1", 80)) == errno.ENETUNREACH
print(json.dumps({{
    "private_tmp_value": path.read_text(),
    "interfaces": sorted(name for _, name in socket.if_nameindex()),
    "outbound_blocked": outbound_blocked,
    "uid": os.geteuid(), "effective_capabilities": int(status["CapEff"], 16),
    "no_new_privileges": status["NoNewPrivs"].strip(),
    "pid_namespace": os.readlink("/proc/self/ns/pid"), "network_namespace": os.readlink("/proc/self/ns/net"),
    "cpu": cgroup("cpu.max"), "memory": int(cgroup("memory.max")), "pids": int(cgroup("pids.max")),
    "swap": int(cgroup("memory.swap.max")),
    "max_file_size": resource.getrlimit(resource.RLIMIT_FSIZE)[0],
    "max_open_files": resource.getrlimit(resource.RLIMIT_NOFILE)[0],
    "root_read_only": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
    "docker_socket_visible": Path("/var/run/docker.sock").exists(),
}}))
'''
    result = call(root, "/execute", {"language": "python", "code": source})
    assert not result["compile_error"], result
    evidence = json.loads(result["stdout"])
    assert evidence["private_tmp_value"] == value and evidence["interfaces"] == ["lo"], evidence
    assert evidence["outbound_blocked"], evidence
    assert evidence["uid"] != 0 and evidence["effective_capabilities"] == 0, evidence
    assert evidence["no_new_privileges"] == "1" and evidence["root_read_only"], evidence
    assert not evidence["docker_socket_visible"], evidence
    assert evidence["swap"] == 0 and evidence["max_open_files"] == 256, evidence
    assert (evidence["cpu"], evidence["memory"], evidence["pids"], evidence["max_file_size"]) == (
        "100000 100000", 512 * 1024 * 1024, 64, 16 * 1024 * 1024,
    ), evidence
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--url", default="http://127.0.0.1:18090")
    target.add_argument("--socket")
    args = parser.parse_args()
    root = f"unix:{args.socket}" if args.socket else args.url.rstrip("/")
    if not args.socket:
        address = urlsplit(root)
        if address.scheme != "http" or address.hostname not in ("127.0.0.1", "localhost", "::1"):
            parser.error("Use a local isolated sandbox on loopback.")
    health = call(root, "/health")
    assert health["execution_mode"] == "docker" and set(health["languages"]) == set(PROGRAMS), health
    assert health["execution_workers"] == 2, health
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(probe, root, "first")
        second = pool.submit(probe, root, "second")
        isolation = [first.result(), second.result()]
    assert isolation[0]["pid_namespace"] != isolation[1]["pid_namespace"], isolation
    assert isolation[0]["network_namespace"] != isolation[1]["network_namespace"], isolation
    results = [check_language(root, language) for language in PROGRAMS]
    limited = call(root, "/execute", {"language": "python", "code": "while True: pass", "timeout_seconds": 1})
    assert "Hết thời gian" in limited["compile_error"], limited
    output = call(root, "/execute", {"language": "python", "code": 'print("x" * 12000)'})
    assert not output["compile_error"] and len(output["stdout"]) == 8192, output
    print(json.dumps({"health": health, "isolation": isolation, "languages": results,
                      "timeout_enforced": True, "output_chars": len(output["stdout"])}, indent=2))


if __name__ == "__main__":
    main()
