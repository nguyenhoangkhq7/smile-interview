"""Declarative DSPy Modules for all 5 Stage 1 (Skill-Gap Detection) LLM tasks."""

import dspy

from skill_gap.dspy_modules.signatures import (
    JDSourceAuditSignature,
    JobBlockExtractionSignature,
    SpanMappingSignature,
    SpanRichnessSignature,
    TaskEvidenceSignature,
)


class DSPyJobBlockExtractorModule(dspy.Module):
    """Step 1a: Extract structured work experience JobBlocks from CV text."""

    def __init__(self) -> None:
        super().__init__()
        self.extract = dspy.Predict(JobBlockExtractionSignature)

    def forward(self, cv_text: str) -> dspy.Prediction:
        return self.extract(cv_text=cv_text)


class DSPySpanMapperModule(dspy.Module):
    """Step 1b: Map unresolved CV skill evidence spans to JobBlock IDs or UNASSIGNED."""

    def __init__(self) -> None:
        super().__init__()
        self.map_spans = dspy.Predict(SpanMappingSignature)

    def forward(self, jobs_context: str, spans_context: str) -> dspy.Prediction:
        return self.map_spans(jobs_context=jobs_context, spans_context=spans_context)


class DSPyJDSourceAuditorModule(dspy.Module):
    """Step 2: Single-pass JD source block audit + per-skill required_level calibration."""

    def __init__(self) -> None:
        super().__init__()
        self.audit = dspy.Predict(JDSourceAuditSignature)

    def forward(self, context: str) -> dspy.Prediction:
        return self.audit(context=context)


class DSPySpanRichnessAnalyzerModule(dspy.Module):
    """Step 3: Classify ID-mapped CV evidence spans into RICH_CONTEXT, LIST_ONLY, or AMBIGUOUS."""

    def __init__(self) -> None:
        super().__init__()
        self.analyze = dspy.Predict(SpanRichnessSignature)

    def forward(self, skill_id: str, spans_text: str) -> dspy.Prediction:
        return self.analyze(skill_id=skill_id, spans_text=spans_text)


class DSPyTaskEvidenceComparatorModule(dspy.Module):
    """Step 4: Grounded passage-ID comparison of JD duties against candidate CV."""

    def __init__(self) -> None:
        super().__init__()
        self.compare = dspy.Predict(TaskEvidenceSignature)

    def forward(self, context: str) -> dspy.Prediction:
        return self.compare(context=context)
