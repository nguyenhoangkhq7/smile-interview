"""Graph construction stage for the analyze pipeline."""
from dataclasses import dataclass
import json
import logging
import time
from typing import Any, Optional, Protocol

from torch_geometric.data import HeteroData

from matching_cv.app.schemas.pipeline import PipelineGraphSummary
from matching_cv.app.schemas.semantic_reasoning import SkillPairReasoningResult
from matching_cv.app.schemas.semantic_representation import SemanticRepresentationResponse
from matching_cv.app.schemas.unified_skill_extraction import UnifiedExtractFileResponse
from matching_cv.app.services.graph_edge_audit import audit_semantic_edge_weights
from matching_cv.research.data.canonical_skill_normalizer import normalize_canonical_skill
from matching_cv.research.paper_aligned_gnn.graph_builder import (
    PaperAlignedGraphBuilder,
    verify_paper_aligned_subgraphs,
)
from matching_cv.research.paper_aligned_gnn.schemas import (
    PaperAlignedGraphConfig,
    PaperAlignedGraphData,
)


class GraphBuilder(Protocol):
    """Graph construction interface consumed by the analyze graph stage."""

    def build_graph(
        self,
        unified_response: UnifiedExtractFileResponse,
        stage3_response: Optional[SemanticRepresentationResponse] = None,
        reasoning_results: Optional[list[SkillPairReasoningResult]] = None,
        pair_id: Optional[str] = None,
        skill_importance_output: Optional[Any] = None,
    ) -> Any: ...

    def export_to_pyg(self, graph_data: PaperAlignedGraphData) -> Any: ...

    def validate_graph_integrity(self, graph_data: PaperAlignedGraphData) -> Any: ...


@dataclass(frozen=True)
class PipelineGraphOutcome:
    graph_data: PaperAlignedGraphData
    pyg_data: Optional[HeteroData]
    summary: PipelineGraphSummary
    duration_ms: float


class GraphIntegrityError(ValueError):
    def __init__(self, message: str, duration_ms: float) -> None:
        super().__init__(message)
        self.duration_ms = duration_ms


class PipelineGraphBuildError(RuntimeError):
    def __init__(self, cause: Exception, duration_ms: float) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.duration_ms = duration_ms


class PipelineGraphService:
    """Builds, validates and exports a paper-aligned heterogeneous graph."""

    def __init__(self, base_builder: GraphBuilder, embedding_dim: int) -> None:
        self._base_builder = base_builder
        self._embedding_dim = embedding_dim

    def build(
        self,
        *,
        unified_response: UnifiedExtractFileResponse,
        stage3_response: Optional[SemanticRepresentationResponse],
        reasoning_results: Optional[list[SkillPairReasoningResult]],
        graph_mode: str,
        pair_id: str,
        include_graph: bool,
        skill_importance_output: Optional[Any] = None,
        export_pyg: bool = True,
    ) -> PipelineGraphOutcome:
        started_at = time.perf_counter()
        try:
            active_builder = self._builder_for_mode(graph_mode)
            build_kwargs: dict[str, Any] = {
                "unified_response": unified_response,
                "stage3_response": stage3_response if graph_mode != "evidence_only" else None,
                "reasoning_results": reasoning_results if graph_mode == "llm_enriched" else None,
                "pair_id": pair_id,
            }
            if skill_importance_output is not None:
                build_kwargs["skill_importance_output"] = skill_importance_output
            graph_data, integrity_report = active_builder.build_graph(**build_kwargs)
            if not integrity_report.is_valid:
                raise GraphIntegrityError(
                    "; ".join(integrity_report.errors),
                    (time.perf_counter() - started_at) * 1000.0,
                )

            pyg_data: Optional[HeteroData] = None
            pyg_summary: Optional[Any] = None
            subgraph_checks: dict[str, Any] = {}
            if export_pyg or include_graph:
                subgraph_checks = verify_paper_aligned_subgraphs(
                    graph_data,
                    reasoning_results=reasoning_results,
                )
                pyg_data, _, pyg_summary = active_builder.export_to_pyg(graph_data)
                if getattr(graph_data, "edge_weight_mode", None) == "semantic_importance":
                    audit = audit_semantic_edge_weights(graph_data, pyg_data, skill_importance_output)
                    cv = unified_response.cv
                    verified_ids = {
                        normalize_canonical_skill(skill.skill_id) for skill in cv._verified_resume_skills
                    } if cv else set()
                    audit["verified_resume_shared_jd_skills"] = sorted(
                        node.jd_canonical_id for node in graph_data.skill_nodes.values()
                        if node.membership == "shared" and node.jd_canonical_id in verified_ids
                    )
                    logging.getLogger("uvicorn.error").info(
                        "Module1 edge weights graph=%s %s", graph_data.graph_id, json.dumps(audit, sort_keys=True)
                    )
            duration_ms = (time.perf_counter() - started_at) * 1000.0

            node_counts = dict(integrity_report.node_counts)
            if "total" not in node_counts:
                node_counts["total"] = sum(node_counts.values())
            edge_counts = dict(integrity_report.edge_counts)
            if "total" not in edge_counts:
                edge_counts["total"] = sum(edge_counts.values())

            summary = PipelineGraphSummary(
                graph_id=graph_data.graph_id,
                graph_mode=graph_mode,
                edge_policy=graph_data.merge_policy,
                node_counts=node_counts,
                edge_counts=edge_counts,
                integrity=integrity_report.model_dump(),
                subgraph_checks=subgraph_checks,
                pyg_summary=pyg_summary if include_graph else None,
                graph_data=graph_data if include_graph else None,
            )
            return PipelineGraphOutcome(
                graph_data=graph_data,
                pyg_data=pyg_data,
                summary=summary,
                duration_ms=duration_ms,
            )
        except GraphIntegrityError:
            raise
        except Exception as error:
            raise PipelineGraphBuildError(
                error,
                (time.perf_counter() - started_at) * 1000.0,
            ) from error

    def _builder_for_mode(self, graph_mode: str) -> GraphBuilder:
        if graph_mode in ("paper_cosine_08", "canonical_only"):
            base_cfg = getattr(self._base_builder, "config", None)
            edge_weight_mode = getattr(base_cfg, "edge_weight_mode", "semantic_importance")
            return PaperAlignedGraphBuilder(
                PaperAlignedGraphConfig(
                    embedding_dim=self._embedding_dim,
                    merge_policy=graph_mode,
                    edge_weight_mode=edge_weight_mode,
                )
            )
        return self._base_builder
