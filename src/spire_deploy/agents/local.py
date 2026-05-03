from __future__ import annotations

from ..domain.models import COAState, ClassificationMarking, RelianceGuidance
from ..domain.provenance import (
    context_source_refs,
    dedupe_source_refs,
    mission_intel_refs,
    mission_roe_refs,
    selected_pattern_refs,
    synthetic_ref,
)
from ..domain.repository import SyntheticRepository
from ..logic.local_stubs import generate_coas_from_scenarios, generate_rehearsal_scenarios
from .contracts import AgentName, AgentResult, AgentStatus, EvidenceRef, PlanningState


class MissionNotFoundError(ValueError):
    pass


class PlanningGuardrailError(ValueError):
    pass


class MissionContextAgent:
    name = AgentName.MISSION_CONTEXT

    def __init__(self, repository: SyntheticRepository) -> None:
        self.repository = repository

    def run(self, state: PlanningState) -> PlanningState:
        context = self.repository.mission_context(state.mission_id)
        if context is None:
            result = AgentResult(
                agent_name=self.name,
                status=AgentStatus.FAILED,
                summary=f"Mission {state.mission_id} was not found.",
            )
            raise MissionNotFoundError(result.summary)

        output_refs = [
            EvidenceRef(source_type="Mission", source_id=context.mission.mission_id),
            EvidenceRef(source_type="Unit", source_id=context.unit.unit_id),
            *[EvidenceRef(source_type="Soldier", source_id=soldier.soldier_id) for soldier in context.assigned_soldiers],
            *[EvidenceRef(source_type="IntelReport", source_id=report.report_id) for report in context.intel_reports],
            *[EvidenceRef(source_type="EnemyPattern", source_id=pattern.pattern_id) for pattern in context.enemy_patterns],
            *[EvidenceRef(source_type="ROERule", source_id=rule.roe_rule_id) for rule in context.roe_rules],
            *[
                EvidenceRef(source_type="TerrainFeature", source_id=feature.feature_id)
                for feature in context.terrain_features
            ],
        ]
        result = AgentResult(
            agent_name=self.name,
            status=AgentStatus.SUCCEEDED,
            summary="Loaded mission context from operational repository.",
            output_refs=output_refs,
            source_refs=dedupe_source_refs([*context_source_refs(context), *state.external_source_refs]),
            metrics={
                "assignedSoldiers": len(context.assigned_soldiers),
                "intelReports": len(context.intel_reports),
                "enemyPatterns": len(context.enemy_patterns),
                "roeRules": len(context.roe_rules),
                "terrainFeatures": len(context.terrain_features),
            },
        )
        return state.append_result(result, context=context)


class EnemyPatternMinerAgent:
    name = AgentName.ENEMY_PATTERN_MINER

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        selected = sorted(context.enemy_patterns, key=lambda pattern: pattern.confidence, reverse=True)
        warnings = [] if selected else ["No enemy patterns were linked to mission intel reports."]
        result = AgentResult(
            agent_name=self.name,
            status=AgentStatus.SUCCEEDED,
            summary="Selected mission-relevant enemy patterns ordered by confidence.",
            input_refs=[EvidenceRef(source_type="IntelReport", source_id=report.report_id) for report in context.intel_reports],
            output_refs=[EvidenceRef(source_type="EnemyPattern", source_id=pattern.pattern_id) for pattern in selected],
            source_refs=dedupe_source_refs(
                [
                    *mission_intel_refs(context),
                    *[
                        synthetic_ref("EnemyPattern", pattern.pattern_id, "selected_enemy_pattern", "$.enemyPatterns")
                        for pattern in selected
                    ],
                    *state.external_source_refs,
                ]
            ),
            warnings=warnings,
            metrics={"selectedPatterns": len(selected)},
        )
        return state.append_result(result, selected_enemy_patterns=selected)


class ScenarioGeneratorAgent:
    name = AgentName.SCENARIO_GENERATOR

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        scenario_context = context.model_copy(update={"enemy_patterns": state.selected_enemy_patterns})
        scenarios = [
            scenario.model_copy(
                update={
                    "source_refs": dedupe_source_refs(
                        [
                            synthetic_ref("Mission", context.mission.mission_id, "scenario_mission", "$.mission"),
                            *selected_pattern_refs(context, scenario.cited_pattern_ids),
                            *mission_roe_refs(context),
                            *state.external_source_refs,
                        ]
                    )
                }
            )
            for scenario in generate_rehearsal_scenarios(scenario_context)
        ]
        result = AgentResult(
            agent_name=self.name,
            status=AgentStatus.SUCCEEDED,
            summary="Generated rehearsal scenarios for distinct insertion options.",
            input_refs=[
                EvidenceRef(source_type="Mission", source_id=context.mission.mission_id),
                *[
                    EvidenceRef(source_type="EnemyPattern", source_id=pattern.pattern_id)
                    for pattern in state.selected_enemy_patterns
                ],
                *[EvidenceRef(source_type="ROERule", source_id=rule.roe_rule_id) for rule in context.roe_rules],
            ],
            output_refs=[
                EvidenceRef(source_type="RehearsalScenario", source_id=scenario.scenario_id) for scenario in scenarios
            ],
            source_refs=dedupe_source_refs([ref for scenario in scenarios for ref in scenario.source_refs]),
            metrics={"scenarios": len(scenarios)},
        )
        return state.append_result(result, rehearsal_scenarios=scenarios)


class COACriticAgent:
    name = AgentName.COA_CRITIC

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        coas = []
        for coa in generate_coas_from_scenarios(context, state.rehearsal_scenarios):
            scenario = next(
                (
                    scenario
                    for scenario in state.rehearsal_scenarios
                    if scenario.insertion_option == coa.insertion_option
                ),
                None,
            )
            coa_source_refs = [
                synthetic_ref("Mission", context.mission.mission_id, "coa_mission", "$.mission"),
                *mission_intel_refs(context),
                *mission_roe_refs(context),
                *state.external_source_refs,
            ]
            if scenario is not None:
                coa_source_refs.extend(
                    [
                        synthetic_ref("RehearsalScenario", scenario.scenario_id, "based_on_scenario"),
                        *scenario.source_refs,
                    ]
                )
            coas.append(coa.model_copy(update={"source_refs": dedupe_source_refs(coa_source_refs)}))
        result = AgentResult(
            agent_name=self.name,
            status=AgentStatus.SUCCEEDED,
            summary="Scored COA drafts, assigned ROE status, and preserved human approval gate.",
            input_refs=[
                *[
                    EvidenceRef(source_type="RehearsalScenario", source_id=scenario.scenario_id)
                    for scenario in state.rehearsal_scenarios
                ],
                *[EvidenceRef(source_type="IntelReport", source_id=report.report_id) for report in context.intel_reports],
                *[EvidenceRef(source_type="ROERule", source_id=rule.roe_rule_id) for rule in context.roe_rules],
            ],
            output_refs=[EvidenceRef(source_type="COA", source_id=coa.coa_id) for coa in coas],
            source_refs=dedupe_source_refs([ref for coa in coas for ref in coa.source_refs]),
            metrics={
                "coas": len(coas),
                "maxRiskScore": max((coa.risk_score for coa in coas), default=0),
                "needsReview": sum(1 for coa in coas if coa.roe_status.value == "NeedsReview"),
            },
        )
        return state.append_result(result, coas=coas)


class PlanningGuardAgent:
    name = AgentName.PLANNING_GUARD

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        failures = self._collect_failures(state)
        input_refs = [
            EvidenceRef(source_type="Mission", source_id=context.mission.mission_id),
            *[EvidenceRef(source_type="COA", source_id=coa.coa_id) for coa in state.coas],
            *[
                EvidenceRef(source_type="RehearsalScenario", source_id=scenario.scenario_id)
                for scenario in state.rehearsal_scenarios
            ],
        ]
        result = AgentResult(
            agent_name=self.name,
            status=AgentStatus.FAILED if failures else AgentStatus.SUCCEEDED,
            summary=(
                "Validated classification ceiling, required citations, and human approval gate."
                if not failures
                else "Planning guardrails failed."
            ),
            input_refs=input_refs,
            source_refs=state.collect_source_refs(),
            warnings=failures,
            metrics={
                "checkedCoas": len(state.coas),
                "checkedScenarios": len(state.rehearsal_scenarios),
                "classificationCeiling": context.mission.classification_ceiling.value,
            },
        )
        updated = state.append_result(result)
        if failures:
            raise PlanningGuardrailError("; ".join(failures))
        return updated

    def _collect_failures(self, state: PlanningState) -> list[str]:
        context = _require_context(state)
        failures: list[str] = []
        ceiling = context.mission.classification_ceiling
        mission_roe_ids = set(context.mission.roe_rule_ids)
        mission_intel_ids = set(context.mission.intel_report_ids)

        for coa in state.coas:
            if _exceeds_ceiling(coa.classification_marking, ceiling):
                failures.append(f"{coa.coa_id} exceeds mission classification ceiling {ceiling.value}")
            if not coa.source_refs:
                failures.append(f"{coa.coa_id} is missing source references")
            for ref in state.external_source_refs:
                if ref not in coa.source_refs:
                    failures.append(f"{coa.coa_id} is missing upstream source reference {ref.object_id}")
            if coa.state == COAState.APPROVED:
                failures.append(f"{coa.coa_id} is approved before the required human approval gate")
            if (
                coa.state == COAState.APPROVED
                and coa.decision_support is not None
                and coa.decision_support.reliance_guidance == RelianceGuidance.BLOCK_APPROVAL
            ):
                failures.append(f"{coa.coa_id} has blocking decision-support guidance")
            if not mission_roe_ids.issubset(coa.cited_roe_rule_ids):
                failures.append(f"{coa.coa_id} is missing required ROE citations")
            if not set(coa.cited_intel_report_ids).issubset(mission_intel_ids):
                failures.append(f"{coa.coa_id} cites intel outside mission context")

        for scenario in state.rehearsal_scenarios:
            if _exceeds_ceiling(scenario.classification_marking, ceiling):
                failures.append(f"{scenario.scenario_id} exceeds mission classification ceiling {ceiling.value}")
            if not scenario.source_refs:
                failures.append(f"{scenario.scenario_id} is missing source references")
            for ref in state.external_source_refs:
                if ref not in scenario.source_refs:
                    failures.append(f"{scenario.scenario_id} is missing upstream source reference {ref.object_id}")
            if not scenario.cited_pattern_ids:
                failures.append(f"{scenario.scenario_id} is missing enemy pattern citations")
            if not mission_roe_ids.issubset(scenario.cited_roe_rule_ids):
                failures.append(f"{scenario.scenario_id} is missing required ROE citations")

        return failures


def _require_context(state: PlanningState):
    if state.context is None:
        raise RuntimeError("mission context must be loaded before running this agent")
    return state.context


def _exceeds_ceiling(marking: ClassificationMarking, ceiling: ClassificationMarking) -> bool:
    return _classification_rank(marking) > _classification_rank(ceiling)


def _classification_rank(marking: ClassificationMarking) -> int:
    ranks = {
        ClassificationMarking.UNCLASSIFIED: 0,
        ClassificationMarking.FOUO: 1,
        ClassificationMarking.CUI: 2,
    }
    return ranks[marking]
