"""Canonical JSON checksums shared by inference artifact loaders."""
import hashlib
import json
from pathlib import Path


def canonical_json_digest(path: Path) -> str:
    value = json.loads(path.read_text(encoding="utf-8"))
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()
