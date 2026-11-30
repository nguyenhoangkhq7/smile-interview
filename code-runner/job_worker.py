"""Trusted container entry point. Only candidate subprocesses use the sandbox UID."""

import json
import os
from pathlib import Path
import resource
import signal
import socket
import sys

from compilation_cache import pack_artifact, unpack_artifact
from isolated_execution import JOB_FILE_BYTES, JOB_MEMORY, JOB_OPEN_FILES, JOB_PIDS
from job_privileges import candidate_ids
from server import ExecuteRequest, _execute_inline, compilation_cache, request_cache_key

MAX_INPUT = 12 * 1024 * 1024
WALL_SECONDS = 55


def verify_isolation() -> None:
    limits = {
        "cpu.max": "100000 100000",
        "memory.max": str(int(JOB_MEMORY.removesuffix("m")) * 1024 * 1024),
        "memory.swap.max": "0",
        "pids.max": JOB_PIDS,
    }
    cgroup = Path("/sys/fs/cgroup")
    if any((cgroup / name).read_text().strip() != value for name, value in limits.items()):
        raise RuntimeError("Sandbox resource limits were not applied")
    if {name for _, name in socket.if_nameindex()} != {"lo"} or not os.statvfs("/").f_flag & os.ST_RDONLY:
        raise RuntimeError("Sandbox network or filesystem isolation was not applied")
    if resource.getrlimit(resource.RLIMIT_FSIZE)[1] != JOB_FILE_BYTES:
        raise RuntimeError("Sandbox file size limit was not applied")
    if resource.getrlimit(resource.RLIMIT_NOFILE)[1] != JOB_OPEN_FILES:
        raise RuntimeError("Sandbox open file limit was not applied")


def main() -> None:
    signal.alarm(WALL_SECONDS)
    if os.geteuid() != 0:
        raise RuntimeError("Isolated sandbox entry point needs to drop candidate privileges")
    verify_isolation()
    os.environ["CODE_RUNNER_JOB_WORKER"] = "true"
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise ValueError("Sandbox job request too large")
    payload = json.loads(raw)
    request = ExecuteRequest.model_validate(payload["request"])
    key = request_cache_key(request)
    if key and (artifact := unpack_artifact(payload.get("artifact", []))):
        compilation_cache.put(key, artifact)
    if request.language == "sql":
        uid, gid = candidate_ids()
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)
    result = _execute_inline(request)
    artifact = compilation_cache.get(key) if key and request.purpose == "preview" else None
    sys.stdout.write(json.dumps({"result": result.model_dump(), "artifact": pack_artifact(artifact)}))


if __name__ == "__main__":
    main()
