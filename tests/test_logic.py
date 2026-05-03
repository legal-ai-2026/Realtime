from __future__ import annotations

from spire_deploy.domain.models import COA, COAState, ROEStatus
from spire_deploy.domain.repository import SyntheticRepository
from spire_deploy.logic.local_stubs import assess_roe, extract_lessons, generate_coas, generate_rehearsal_scenarios


def test_scenarios_have_three_distinct_insertion_options() -> None:
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    scenarios = generate_rehearsal_scenarios(context)
    assert len(scenarios) == 3
    assert len({scenario.insertion_option for scenario in scenarios}) == 3
    assert all(len(scenario.key_decision_moments) == 3 for scenario in scenarios)
    assert all(scenario.cited_roe_rule_ids for scenario in scenarios)
    assert all(scenario.source_refs for scenario in scenarios)


def test_coas_cite_intel_and_roe() -> None:
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    coas = generate_coas(context)
    assert len(coas) == 3
    assert all(coa.cited_intel_report_ids for coa in coas)
    assert all(coa.cited_roe_rule_ids for coa in coas)
    assert all(coa.state == COAState.PROPOSED for coa in coas)
    assert all(coa.source_refs for coa in coas)
    assert all(coa.decision_frame is not None for coa in coas)
    assert all(coa.utility is not None for coa in coas)
    assert all(coa.decision_support is not None for coa in coas)
    assert all(coa.decision_support.value_of_information for coa in coas if coa.decision_support is not None)


def test_roe_violation_validation_blocks_approval() -> None:
    assert assess_roe("autonomous engagement") == ROEStatus.VIOLATION
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    coa = generate_coas(context)[0].model_copy(update={"roe_status": ROEStatus.VIOLATION, "state": COAState.APPROVED})
    try:
        COA.model_validate(coa.model_dump())
    except ValueError as exc:
        assert "ROE violations cannot be approved" in str(exc)
    else:
        raise AssertionError("approved ROE violation should fail validation")


def test_lessons_map_to_webhook_payload_shape() -> None:
    lessons = extract_lessons("mission-compound-iron")
    assert {lesson.mission_id for lesson in lessons} == {"mission-compound-iron"}
    assert {lesson.classification_marking for lesson in lessons}
