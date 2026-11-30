"""Exercise the local sandbox with independent synthetic interview scopes."""

import argparse
import asyncio
from collections import Counter
import json
import math
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


PROGRAMS = {
    "java": '''import com.fasterxml.jackson.databind.ObjectMapper;
public class Main {
    public static void main(String[] args) throws Exception {
        int n = new ObjectMapper().readTree(System.in).asInt();
        System.out.println(n * 2);
    }
}''',
    "cpp": '''#include <iostream>
#include <nlohmann/json.hpp>
int main() {
    nlohmann::json n;
    std::cin >> n;
    std::cout << n.get<int>() * 2 << '\\n';
}''',
    "go": '''package main
import (
    "fmt"
    "github.com/google/uuid"
)
func main() {
    var raw string
    fmt.Scan(&raw)
    id, err := uuid.Parse(raw)
    if err != nil { panic(err) }
    fmt.Println(id.String())
}''',
}
LANGUAGES = tuple(PROGRAMS)
PREVIEW_WAIT_SECONDS = 65


def execution(index: int, count: int, purpose: str) -> dict:
    language = LANGUAGES[index % len(LANGUAGES)]
    cases = []
    for number in range(1, count + 1):
        if language == "go":
            expected = f"01234567-89ab-4def-8000-{number:012x}"
            input_data = expected.upper()
        else:
            input_data, expected = str(number), str(number * 2)
        cases.append({"name": f"sample-{number}", "input_data": input_data, "expected_output": expected})
    return {"language": language, "code": PROGRAMS[language], "purpose": purpose, "cases": cases}


async def preview(client: httpx.AsyncClient, scope: str, index: int) -> str:
    payload = execution(index, 2, "preview") | {"scope": scope, "request_id": str(uuid4())}
    response = await client.post("/jobs", json=payload)
    if response.status_code != 202:
        return "busy" if response.status_code == 429 else f"http_{response.status_code}"
    job = response.json()
    deadline = monotonic() + PREVIEW_WAIT_SECONDS
    delay = 0.5 + index % 17 / 100
    while job["status"] in {"queued", "running"} and monotonic() < deadline:
        await asyncio.sleep(delay)
        response = await client.get(f"/jobs/{job['job_id']}", params={"scope": scope})
        if response.status_code != 200:
            return f"http_{response.status_code}"
        job = response.json()
        delay = min(2.0, delay * 1.25)
    if job["status"] == "completed":
        return "passed" if job["result"]["passed"] == 2 else "failed_tests"
    return job["status"]


async def submit(client: httpx.AsyncClient, index: int, scope: str | None = None) -> str:
    payload = execution(index, 5, "submission")
    if scope is not None:
        payload["scope"] = scope
    response = await client.post("/execute", json=payload, timeout=100.0)
    if response.status_code != 200:
        return f"http_{response.status_code}"
    result = response.json()
    if result["passed"] == 5:
        if scope is not None and (not result.get("compile_cache_hit") or result.get("compile_ms") != 0):
            return "cache_miss"
        return "passed"
    if index < len(LANGUAGES):
        print(json.dumps({"language": result["language"], "compile_error": result["compile_error"],
                          "cases": result["results"]}, ensure_ascii=False), flush=True)
    return "failed_tests"


async def reuse(client: httpx.AsyncClient, index: int) -> str:
    scope = f"benchmark-{uuid4()}:turn-1"
    status = await preview(client, scope, index)
    if status != "passed":
        return f"preview_{status}"
    return await submit(client, index, scope)


async def measure(args) -> dict:
    limiter = asyncio.Semaphore(args.grading_workers)
    limits = httpx.Limits(max_connections=args.users, max_keepalive_connections=20)
    async with httpx.AsyncClient(base_url=args.url, limits=limits, timeout=30.0, trust_env=False) as client:
        health = (await client.get("/health")).raise_for_status().json()
        if not set(LANGUAGES).issubset(health["languages"]):
            raise RuntimeError("Java, C++ and Go must be enabled for the benchmark")
        started = monotonic()

        async def user(index: int) -> tuple[str, float, str]:
            await asyncio.sleep(args.arrival_window * index / args.users)
            arrived = monotonic()
            try:
                if args.scenario == "submit":
                    # Mirror the application's existing grading dispatch limit. This queue is synthetic.
                    async with limiter:
                        status = await submit(client, index)
                elif args.scenario == "reuse":
                    async with limiter:
                        status = await reuse(client, index)
                else:
                    status = await preview(client, f"benchmark-{uuid4()}:turn-1", index)
            except httpx.HTTPError as error:
                status = type(error).__name__
            return status, monotonic() - arrived, LANGUAGES[index % len(LANGUAGES)]

        results = await asyncio.gather(*(user(index) for index in range(args.users)))
    counts = Counter(status for status, _, _ in results)
    successes = sorted(duration for status, duration, _ in results if status == "passed")
    return {
        "scenario": args.scenario,
        "synthetic_users": len(results),
        "arrival_window_seconds": args.arrival_window,
        "duration_seconds": round(monotonic() - started, 2),
        "outcomes": dict(counts),
        "by_language": {lang: dict(Counter(status for status, _, language in results if language == lang))
                        for lang in LANGUAGES},
        "passed_p95_seconds": round(successes[math.ceil(len(successes) * 0.95) - 1], 2) if successes else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:18090")
    parser.add_argument("--scenario", choices=("preview", "submit", "reuse"), required=True)
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--arrival-window", type=float, default=10)
    parser.add_argument("--grading-workers", type=int, default=4)
    args = parser.parse_args()
    address = urlsplit(args.url)
    allowed_host = address.hostname in {"localhost", "127.0.0.1", "::1"} or (
        address.hostname == "code-runner" and address.port == 8090
    )
    if address.scheme != "http" or not allowed_host or address.username:
        parser.error("Use the disposable Compose sandbox or a loopback sandbox.")
    if args.users < 1 or args.grading_workers < 1 or args.arrival_window < 0:
        parser.error("Use a positive user/worker count and a non-negative arrival window.")
    report = asyncio.run(measure(args))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    outcomes = report["outcomes"]
    allowed = {"passed", "busy", "expired"} if args.scenario == "preview" else {"passed"}
    return int(not outcomes.get("passed") or bool(set(outcomes) - allowed))


if __name__ == "__main__":
    raise SystemExit(main())
