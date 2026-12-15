"""Load the frozen compact extractor without importing its training dataset."""
import hashlib
import json
from pathlib import Path

from app.artifact_integrity import canonical_json_digest as compact_artifact_digest
from .modules import DSPyCompactExplicitSkillExtractorModule
from .signatures import CompactExplicitSkillExtractionSignature

COMPACT_COMPILED_PATH = Path(__file__).resolve().parent / "compiled_modules" / "compact_explicit_skill_extractor.json"
COMPACT_ARTIFACT_VERSION = "matching-compact-dspy-v1"


def compact_contract_fingerprint() -> str:
    contract = [
        CompactExplicitSkillExtractionSignature.__doc__.strip(),
        CompactExplicitSkillExtractionSignature.model_json_schema(),
    ]
    return hashlib.sha256(json.dumps(contract, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_compact_module(path: Path = COMPACT_COMPILED_PATH) -> DSPyCompactExplicitSkillExtractorModule:
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("version") != COMPACT_ARTIFACT_VERSION
        or manifest.get("contract_fingerprint") != compact_contract_fingerprint()
        or manifest.get("digest_format") != "canonical-json-sha256"
    ):
        raise ValueError("Incompatible compact skill extraction artifact")
    if compact_artifact_digest(path) != manifest.get("sha256"):
        raise ValueError("Compact skill extraction artifact checksum mismatch")
    module = DSPyCompactExplicitSkillExtractorModule()
    module.load(str(path))
    return module
