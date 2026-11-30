"""Run candidate processes under the sandbox account inside an isolated job."""

import os
from pathlib import Path


def candidate_ids() -> tuple[int, int] | None:
    if os.environ.get("CODE_RUNNER_JOB_WORKER") != "true":
        return None
    from pwd import getpwnam

    account = getpwnam("sandbox")
    return account.pw_uid, account.pw_gid


def give_to_candidate(path: Path, *, tree: bool = False) -> None:
    ids = candidate_ids()
    if ids:
        os.chown(path, *ids)
        if tree:
            # Only used on the image's Go cache seed, before running candidate code.
            for child in path.rglob("*"):
                os.chown(child, *ids, follow_symlinks=False)


def candidate_process_options() -> dict:
    ids = candidate_ids()
    return {"user": ids[0], "group": ids[1], "extra_groups": []} if ids else {}
