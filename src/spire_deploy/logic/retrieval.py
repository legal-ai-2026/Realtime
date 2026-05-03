from __future__ import annotations

from ..config import InfrastructureSettings
from ..domain.models import DecisionContextResponse, MissionContextResponse, RetrievedContextChunk
from ..domain.provenance import dedupe_source_refs, synthetic_ref


class DecisionContextRetriever:
    def retrieve(self, context: MissionContextResponse, limit: int = 10) -> DecisionContextResponse:
        raise NotImplementedError


class SyntheticDecisionContextRetriever(DecisionContextRetriever):
    def __init__(self, settings: InfrastructureSettings) -> None:
        self.settings = settings

    def retrieve(self, context: MissionContextResponse, limit: int = 10) -> DecisionContextResponse:
        chunks = [
            *[
                RetrievedContextChunk(
                    chunk_id=f"context-{report.report_id}",
                    mission_id=context.mission.mission_id,
                    title=report.title,
                    summary=report.summary,
                    source_type="IntelReport",
                    relevance_score=0.9,
                    source_refs=[synthetic_ref("IntelReport", report.report_id, "retrieved_context")],
                    classification_marking=report.classification_marking,
                )
                for report in context.intel_reports
            ],
            *[
                RetrievedContextChunk(
                    chunk_id=f"context-{pattern.pattern_id}",
                    mission_id=context.mission.mission_id,
                    title=pattern.title,
                    summary=pattern.summary,
                    source_type="EnemyPattern",
                    relevance_score=round(0.65 + pattern.confidence * 0.3, 2),
                    source_refs=[synthetic_ref("EnemyPattern", pattern.pattern_id, "retrieved_context")],
                    classification_marking=pattern.classification_marking,
                )
                for pattern in context.enemy_patterns
            ],
            *[
                RetrievedContextChunk(
                    chunk_id=f"context-{rule.roe_rule_id}",
                    mission_id=context.mission.mission_id,
                    title=rule.title,
                    summary=rule.text,
                    source_type="ROERule",
                    relevance_score=0.82,
                    source_refs=[synthetic_ref("ROERule", rule.roe_rule_id, "retrieved_context")],
                    classification_marking=rule.classification_marking,
                )
                for rule in context.roe_rules
            ],
            *[
                RetrievedContextChunk(
                    chunk_id=f"context-{feature.feature_id}",
                    mission_id=context.mission.mission_id,
                    title=feature.name,
                    summary=feature.tactical_note,
                    source_type="TerrainFeature",
                    relevance_score=0.7,
                    source_refs=[synthetic_ref("TerrainFeature", feature.feature_id, "retrieved_context")],
                    classification_marking=feature.classification_marking,
                )
                for feature in context.terrain_features
            ],
        ]
        ranked = sorted(chunks, key=lambda chunk: chunk.relevance_score, reverse=True)[: _normalize_limit(limit)]
        return DecisionContextResponse(
            mission_id=context.mission.mission_id,
            chunks=ranked,
            source_refs=dedupe_source_refs([ref for chunk in ranked for ref in chunk.source_refs]),
            retrieval_modes=self._retrieval_modes(),
            uses_vector_index=self.settings.pgvector_enabled or bool(self.settings.pgvector_connection_string),
            uses_graph_context=bool(self.settings.falkordb_url),
        )

    def _retrieval_modes(self) -> list[str]:
        modes = ["synthetic_repository"]
        if self.settings.pgvector_enabled or self.settings.pgvector_connection_string:
            modes.append("pgvector_configured")
        if self.settings.falkordb_url:
            modes.append("falkordb_configured")
        return modes


def build_decision_context_retriever(settings: InfrastructureSettings) -> DecisionContextRetriever:
    return SyntheticDecisionContextRetriever(settings)


def _normalize_limit(limit: int) -> int:
    return max(1, min(limit, 1000))
