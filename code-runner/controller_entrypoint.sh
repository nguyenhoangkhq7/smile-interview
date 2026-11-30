#!/bin/sh
set -eu

: "${CODE_RUNNER_JOB_IMAGE:?Set the compiled sandbox image}"
test "${CODE_RUNNER_ISOLATION:-}" = docker
test "${CODE_RUNNER_COMPILED:-}" = true
test "$(docker info --format '{{.CgroupVersion}}')" = 2
docker image inspect "$CODE_RUNNER_JOB_IMAGE" >/dev/null

socket_dir=/run/smile-sandbox
chgrp 1001 "$socket_dir"
chmod 0750 "$socket_dir"
rm -f "$socket_dir/runner.sock"
exec uvicorn server:app --uds "$socket_dir/runner.sock"
