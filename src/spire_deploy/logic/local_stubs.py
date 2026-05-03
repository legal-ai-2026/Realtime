from __future__ import annotations

from ..domain.models import (
    COA,
    COAState,
    InsertionOption,
    LessonCategory,
    LessonLearned,
    LessonSeverity,
    MissionContextResponse,
    ROEStatus,
    RehearsalScenario,
)
from ..domain.provenance import (
    dedupe_source_refs,
    mission_intel_refs,
    mission_roe_refs,
    selected_pattern_refs,
    synthetic_ref,
)
from .decision_support import coa_decision_artifacts


def assess_roe(summary: str) -> ROEStatus:
    lowered = summary.lower()
    if "autonomous engagement" in lowered or "ignore collateral" in lowered:
        return ROEStatus.VIOLATION
    if "requires approval" in lowered or "civilian pattern" in lowered:
        return ROEStatus.NEEDS_REVIEW
    return ROEStatus.COMPLIANT


def generate_rehearsal_scenarios(context: MissionContextResponse) -> list[RehearsalScenario]:
    variants = [
        (InsertionOption.GROUND_CONVOY, "Convoy breach rehearsal"),
        (InsertionOption.AIR_ASSAULT, "Air insertion disruption rehearsal"),
        (InsertionOption.DISMOUNTED_PATROL, "Low-signature patrol rehearsal"),
    ]
    pattern_ids = [pattern.pattern_id for pattern in context.enemy_patterns]
    roe_ids = [rule.roe_rule_id for rule in context.roe_rules]
    scenarios: list[RehearsalScenario] = []
    for index, (option, title) in enumerate(variants, start=1):
        scenarios.append(
            RehearsalScenario(
                scenario_id=f"scenario-{context.mission.mission_id}-{index}",
                mission_id=context.mission.mission_id,
                title=title,
                insertion_option=option,
                narrative=(
                    f"{context.mission.name} rehearses {option.value} against synthetic enemy "
                    f"patterns in {context.mission.area_of_operations}."
                ),
                key_decision_moments=[
                    "Confirm civilian separation before movement",
                    "Select breach or bypass at first obstruction",
                    "Request commander approval before effects escalation",
                ],
                cited_pattern_ids=pattern_ids[:2],
                cited_roe_rule_ids=roe_ids,
                source_refs=dedupe_source_refs(
                    [
                        synthetic_ref("Mission", context.mission.mission_id, "scenario_mission", "$.mission"),
                        *selected_pattern_refs(context, pattern_ids[:2]),
                        *mission_roe_refs(context),
                    ]
                ),
            )
        )
    return scenarios


def generate_coas(context: MissionContextResponse) -> list[COA]:
    scenarios = generate_rehearsal_scenarios(context)
    return generate_coas_from_scenarios(context, scenarios)


def generate_coas_from_scenarios(context: MissionContextResponse, scenarios: list[RehearsalScenario]) -> list[COA]:
    coas: list[COA] = []
    for index, scenario in enumerate(scenarios, start=1):
        summary = (
            f"Use {scenario.insertion_option.value} for {context.mission.objective}; "
            "requires approval before effects escalation."
        )
        if scenario.insertion_option == InsertionOption.DISMOUNTED_PATROL:
            summary = (
                f"Use {scenario.insertion_option.value} for lowest signature movement while "
                "maintaining civilian pattern checks."
            )
        coa = COA(
            coa_id=f"coa-{context.mission.mission_id}-{index}",
            mission_id=context.mission.mission_id,
            title=f"COA {index}: {scenario.insertion_option.value}",
            insertion_option=scenario.insertion_option,
            summary=summary,
            key_decision_moments=scenario.key_decision_moments,
            cited_roe_rule_ids=scenario.cited_roe_rule_ids,
            cited_intel_report_ids=[report.report_id for report in context.intel_reports],
            risk_score=round(0.2 + index * 0.17, 2),
            roe_status=assess_roe(summary),
            state=COAState.PROPOSED,
            source_refs=dedupe_source_refs(
                [
                    synthetic_ref("Mission", context.mission.mission_id, "coa_mission", "$.mission"),
                    synthetic_ref("RehearsalScenario", scenario.scenario_id, "based_on_scenario"),
                    *scenario.source_refs,
                    *mission_intel_refs(context),
                    *mission_roe_refs(context),
                ]
            ),
        )
        coas.append(coa.model_copy(update=coa_decision_artifacts(context=context, coa=coa)))
    return coas


def extract_lessons(mission_id: str) -> list[LessonLearned]:
    return [
        LessonLearned(
            lesson_id=f"lesson-{mission_id}-comms",
            mission_id=mission_id,
            category=LessonCategory.COMMUNICATIONS,
            severity=LessonSeverity.MEDIUM,
            observation="Synthetic telemetry showed delayed reporting at phase transition.",
            recommendation="Add redundant check-in before breach or bypass decision.",
            source_event_id="telemetry-compound-iron-001",
        ),
        LessonLearned(
            lesson_id=f"lesson-{mission_id}-intel",
            mission_id=mission_id,
            category=LessonCategory.INTELLIGENCE,
            severity=LessonSeverity.HIGH,
            observation="Enemy pattern citation changed route risk after first contact inject.",
            recommendation="Refresh route risk after each confirmed obstruction report.",
            source_event_id="aar-compound-iron-001",
        ),
    ]
