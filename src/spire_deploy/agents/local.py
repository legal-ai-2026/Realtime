from __future__ import annotations

from ..domain.repository import SyntheticRepository
from ..logic.local_stubs import generate_coas_from_scenarios, generate_rehearsal_scenarios
from .contracts import AgentName, AgentResult, AgentStatus, EvidenceRef, PlanningState


class MissionNotFoundError(ValueError):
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
            warnings=warnings,
            metrics={"selectedPatterns": len(selected)},
        )
        return state.append_result(result, selected_enemy_patterns=selected)


class ScenarioGeneratorAgent:
    name = AgentName.SCENARIO_GENERATOR

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        scenario_context = context.model_copy(update={"enemy_patterns": state.selected_enemy_patterns})
        scenarios = generate_rehearsal_scenarios(scenario_context)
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
            metrics={"scenarios": len(scenarios)},
        )
        return state.append_result(result, rehearsal_scenarios=scenarios)


class COACriticAgent:
    name = AgentName.COA_CRITIC

    def run(self, state: PlanningState) -> PlanningState:
        context = _require_context(state)
        coas = generate_coas_from_scenarios(context, state.rehearsal_scenarios)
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
            metrics={
                "coas": len(coas),
                "maxRiskScore": max((coa.risk_score for coa in coas), default=0),
                "needsReview": sum(1 for coa in coas if coa.roe_status.value == "NeedsReview"),
            },
        )
        return state.append_result(result, coas=coas)


def _require_context(state: PlanningState):
    if state.context is None:
        raise RuntimeError("mission context must be loaded before running this agent")
    return state.context
