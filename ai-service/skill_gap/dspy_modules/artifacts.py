"""Inference-only artifact contracts and loading for skill-gap modules."""
import hashlib
import json
from pathlib import Path
from typing import Dict, Union

import dspy

from app.artifact_integrity import canonical_json_digest as _artifact_digest
from .signatures import (
    JDSourceAuditSignature, JobBlockExtractionSignature, SpanMappingSignature,
    SpanRichnessSignature, TaskEvidenceSignature,
)
from skill_gap.domain.models import JobBlock, SpanMapping, SpanRichness
from skill_gap.services.jd_source_coverage import JDSourceAudit
from skill_gap.services.task_evidence import TaskComparisons

DEFAULT_COMPILED_DIR = Path(__file__).resolve().parent.parent / "compiled_modules"

ARTIFACT_VERSION = "skill-gap-dspy-v2"

ARTIFACT_FILES: Dict[str, str] = {
    "job_extractor": "job_extractor.json",
    "span_mapper": "span_mapper.json",
    "jd_auditor": "jd_auditor.json",
    "span_richness": "span_richness.json",
    "task_evidence": "task_evidence.json",
}


def contract_fingerprint() -> str:
    contract = {
        "job_extractor": [JobBlockExtractionSignature.instructions, JobBlock.model_json_schema()],
        "span_mapper": [SpanMappingSignature.instructions, SpanMapping.model_json_schema()],
        "jd_auditor": [JDSourceAuditSignature.instructions, JDSourceAudit.model_json_schema()],
        "span_richness": [SpanRichnessSignature.instructions, SpanRichness.model_json_schema()],
        "task_evidence": [TaskEvidenceSignature.instructions, TaskComparisons.model_json_schema()],
    }
    return hashlib.sha256(json.dumps(contract, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_compiled_modules_into(directory: Union[str, Path], modules: Dict[str, dspy.Module]) -> bool:
    comp_dir = Path(directory)
    manifest_path = comp_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("version") != ARTIFACT_VERSION
        or manifest.get("contract_fingerprint") != contract_fingerprint()
        or manifest.get("digest_format") != "canonical-json-sha256"
    ):
        raise ValueError("Incompatible skill_gap compiled DSPy artifacts; recompile for current contracts")
    files = manifest.get("files", {})
    for name, filename in ARTIFACT_FILES.items():
        if name not in modules:
            continue
        path = comp_dir / filename
        if not path.exists() or _artifact_digest(path) != files.get(filename):
            raise ValueError(f"Checksum mismatch for {filename}")
        modules[name].load(str(path))
    return True
