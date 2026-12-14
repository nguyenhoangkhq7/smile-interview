"""Compiler and contract-fingerprinted artifact loader for all 5 Stage 1 (skill_gap) DSPy Modules."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Union

import dspy

from skill_gap.dspy_modules.dataset import (
    get_dspy_trainset_and_valset,
    get_gold_jd_auditor_examples,
    get_gold_job_extraction_examples,
    get_gold_span_mapping_examples,
    get_gold_span_richness_examples,
    get_gold_task_evidence_examples,
)
from skill_gap.dspy_modules.metrics import (
    jd_auditor_metric,
    job_extraction_metric,
    span_mapping_metric,
    span_richness_metric,
    task_evidence_metric,
)
from skill_gap.dspy_modules.modules import (
    DSPyJDSourceAuditorModule,
    DSPyJobBlockExtractorModule,
    DSPySpanMapperModule,
    DSPySpanRichnessAnalyzerModule,
    DSPyTaskEvidenceComparatorModule,
)
from skill_gap.dspy_modules.signatures import (
    JDSourceAuditSignature,
    JobBlockExtractionSignature,
    SpanMappingSignature,
    SpanRichnessSignature,
    TaskEvidenceSignature,
)
from skill_gap.domain.models import JobBlock, SpanMapping, SpanRichness
from skill_gap.services.jd_source_coverage import JDSourceAudit
from skill_gap.services.task_evidence import TaskComparisons

DEFAULT_COMPILED_DIR = Path(__file__).resolve().parent.parent / "compiled_modules"
ARTIFACT_VERSION = "skill-gap-dspy-v2"
CompileStrategy = Literal["labeled", "bootstrap"]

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


def _artifact_digest(path: Path) -> str:
    value = json.loads(path.read_text(encoding="utf-8"))
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _fresh_modules() -> Dict[str, dspy.Module]:
    return {
        "job_extractor": DSPyJobBlockExtractorModule(),
        "span_mapper": DSPySpanMapperModule(),
        "jd_auditor": DSPyJDSourceAuditorModule(),
        "span_richness": DSPySpanRichnessAnalyzerModule(),
        "task_evidence": DSPyTaskEvidenceComparatorModule(),
    }


def compile_with_labeled_few_shot(k: int = 4) -> Dict[str, dspy.Module]:
    examples = {
        "job_extractor": get_gold_job_extraction_examples(),
        "span_mapper": get_gold_span_mapping_examples(),
        "jd_auditor": get_gold_jd_auditor_examples(),
        "span_richness": get_gold_span_richness_examples(),
        "task_evidence": get_gold_task_evidence_examples(),
    }
    compiled: Dict[str, dspy.Module] = {}
    for name, module in _fresh_modules().items():
        ex = examples[name]
        compiled[name] = dspy.LabeledFewShot(k=min(k, len(ex))).compile(module, trainset=ex)
    return compiled


def compile_with_bootstrap_few_shot(
    lm: dspy.LM,
    max_bootstrapped_demos: int = 3,
    max_labeled_demos: int = 4,
    metric_threshold: float = 0.85,
) -> Dict[str, dspy.Module]:
    splits = get_dspy_trainset_and_valset(train_ratio=0.75)
    metrics = {
        "job_extractor": job_extraction_metric,
        "span_mapper": span_mapping_metric,
        "jd_auditor": jd_auditor_metric,
        "span_richness": span_richness_metric,
        "task_evidence": task_evidence_metric,
    }
    compiled: Dict[str, dspy.Module] = {}
    with dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
        for name, module in _fresh_modules().items():
            trainset, _ = splits[name]
            compiled[name] = dspy.BootstrapFewShot(
                metric=metrics[name],
                metric_threshold=metric_threshold,
                max_bootstrapped_demos=max_bootstrapped_demos,
                max_labeled_demos=max_labeled_demos,
            ).compile(module, trainset=trainset)
    return compiled


def save_compiled_modules(
    compiled: Dict[str, dspy.Module],
    target_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Path]:
    directory = Path(target_dir) if target_dir else DEFAULT_COMPILED_DIR
    directory.mkdir(parents=True, exist_ok=True)
    saved: Dict[str, Path] = {}
    for name, filename in ARTIFACT_FILES.items():
        path = directory / filename
        compiled[name].save(str(path))
        saved[name] = path
    manifest = {
        "version": ARTIFACT_VERSION,
        "contract_fingerprint": contract_fingerprint(),
        "digest_format": "canonical-json-sha256",
        "files": {filename: _artifact_digest(directory / filename) for filename in ARTIFACT_FILES.values()},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return saved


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


def verify_gold_dataset_self_consistency() -> Dict[str, Dict[str, Any]]:
    checks = {
        "job_extractor": (get_gold_job_extraction_examples(), job_extraction_metric),
        "span_mapper": (get_gold_span_mapping_examples(), span_mapping_metric),
        "jd_auditor": (get_gold_jd_auditor_examples(), jd_auditor_metric),
        "span_richness": (get_gold_span_richness_examples(), span_richness_metric),
        "task_evidence": (get_gold_task_evidence_examples(), task_evidence_metric),
    }
    report: Dict[str, Dict[str, Any]] = {}
    for name, (examples, metric_fn) in checks.items():
        scores = [float(metric_fn(ex, ex)) for ex in examples]
        report[name] = {
            "count": len(examples),
            "mean_score": round(sum(scores) / max(len(scores), 1), 6),
        }
    return report


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Stage 1 (skill_gap) DSPy modules.")
    parser.add_argument("--strategy", choices=("labeled", "bootstrap"), default="labeled")
    parser.add_argument("--output-dir", default=str(DEFAULT_COMPILED_DIR))
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)

    if args.strategy == "labeled":
        compiled = compile_with_labeled_few_shot()
    else:
        import os
        from app.ai_runtime import openrouter_id

        api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY is required for --strategy bootstrap")
        model = args.model or os.environ.get("OPENROUTER_MODEL", "qwen/qwen3.7-flash")
        lm = dspy.LM(
            f"openrouter/{openrouter_id(model)}",
            api_key=api_key,
            api_base="https://openrouter.ai/api/v1",
            temperature=0.0,
        )
        compiled = compile_with_bootstrap_few_shot(lm)
    saved = save_compiled_modules(compiled, target_dir=args.output_dir)
    print(f"Compiled {len(saved)} skill_gap DSPy modules -> {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
