"""Launch one networkless Docker container for each queued request."""

import json
import logging
import os
import subprocess
from uuid import uuid4

logger = logging.getLogger(__name__)
MAX_JOB_REPLY = 12 * 1024 * 1024
JOB_WALL_SECONDS = 65
JOB_MEMORY = "512m"
JOB_PIDS = "64"
JOB_FILE_BYTES = 16 * 1024 * 1024
JOB_OPEN_FILES = 256


class IsolationUnavailable(RuntimeError):
    pass


class JobLimitExceeded(RuntimeError):
    pass


def docker_job(command_input: dict) -> dict:
    docker = [os.environ.get("CODE_RUNNER_DOCKER_BIN", "docker")]
    if context := os.environ.get("CODE_RUNNER_DOCKER_CONTEXT"):
        docker.extend(["--context", context])
    image = os.environ.get("CODE_RUNNER_JOB_IMAGE")
    if not image:
        raise IsolationUnavailable("Sandbox job image is not configured")
    name = "smile-sandbox-job-" + uuid4().hex
    cmd = [
        *docker, "run", "--rm", "-i", "--init", "--pull", "never", "--name", name,
        "--label", "smile.sandbox.job=true", "--network", "none", "--read-only",
        "--log-driver", "none", "--user", "0:0", "--security-opt", "no-new-privileges",
        "--cap-drop", "ALL", "--cap-add", "CHOWN", "--cap-add", "DAC_OVERRIDE",
        "--cap-add", "SETUID", "--cap-add", "SETGID", "--cap-add", "KILL",
        "--cpus", "1.0", "--memory", JOB_MEMORY, "--memory-swap", JOB_MEMORY,
        "--pids-limit", JOB_PIDS, "--ulimit", f"fsize={JOB_FILE_BYTES}:{JOB_FILE_BYTES}",
        "--ulimit", f"nofile={JOB_OPEN_FILES}:{JOB_OPEN_FILES}",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=48m",
        "--tmpfs", "/work:rw,exec,nosuid,nodev,size=192m",
        "--env", "CODE_RUNNER_COMPILED=true", "--env", "CODE_RUNNER_WORK_DIR=/work",
        "--entrypoint", "python", image, "-m", "job_worker",
    ]
    try:
        completed = subprocess.run(cmd, input=json.dumps(command_input).encode("utf-8"),
                                   capture_output=True, timeout=JOB_WALL_SECONDS)
    except subprocess.TimeoutExpired as exc:
        _discard_job(docker, name)
        raise JobLimitExceeded("Hết thời gian cho lượt chạy sandbox.") from exc
    except OSError as exc:
        raise IsolationUnavailable("Docker sandbox không khả dụng.") from exc
    if completed.returncode in (137, 142):
        raise JobLimitExceeded("Lượt chạy sandbox vượt giới hạn thời gian hoặc bộ nhớ.")
    if completed.returncode:
        logger.error("Sandbox job %s failed with Docker exit status %d", name, completed.returncode)
        raise IsolationUnavailable("Không thể khởi chạy hoặc nhận kết quả sandbox.")
    if len(completed.stdout) > MAX_JOB_REPLY:
        raise IsolationUnavailable("Kết quả sandbox quá lớn.")
    try:
        result = json.loads(completed.stdout)
        if not isinstance(result, dict) or "result" not in result:
            raise ValueError("Missing sandbox result")
    except ValueError as exc:
        raise IsolationUnavailable("Kết quả sandbox không hợp lệ.") from exc
    return result


def _discard_job(docker: list[str], name: str) -> None:
    try:
        subprocess.run([*docker, "rm", "-f", name], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        logger.warning("Could not confirm immediate removal of sandbox job %s", name)
