from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from spire_deploy.domain.models import (
    COA,
    COAState,
    CalibrationBand,
    ClassificationMarking,
    DecisionFrame,
    DecisionReversibility,
    DecisionSupportAssessment,
    DecisionUtility,
    InsertionOption,
    Mission,
    ROEStatus,
    RelianceGuidance,
    Soldier,
)


def test_enum_validation_rejects_unknown_classification() -> None:
    with pytest.raises(ValidationError):
        Soldier.model_validate(
            {
                "soldier_id": "soldier-test-1",
                "display_name": "SYNTHETIC Test",
                "rank": "SPC",
                "role": "Tester",
                "unit_id": "unit-test",
                "classification_marking": "SECRET",
            }
        )


def test_roe_violation_cannot_be_approved() -> None:
    with pytest.raises(ValidationError):
        COA(
            coa_id="coa-test-1",
            mission_id="mission-test",
            title="Invalid",
            insertion_option=InsertionOption.GROUND_CONVOY,
            summary="autonomous engagement",
            key_decision_moments=["one", "two", "three"],
            cited_roe_rule_ids=["roe-human-approval"],
            cited_intel_report_ids=["intel-test"],
            risk_score=1.0,
            roe_status=ROEStatus.VIOLATION,
            state=COAState.APPROVED,
            classification_marking=ClassificationMarking.CUI,
        )


def test_mission_fixture_round_trip() -> None:
    records = json.loads(Path("data/synthetic/missions.json").read_text(encoding="utf-8"))
    mission = Mission.model_validate(records[0])
    dumped = mission.model_dump(mode="json")
    assert dumped["mission_id"] == "mission-compound-iron"
    assert mission.name == "Operation Compound Iron"


def test_decision_quality_models_use_camel_case_contract() -> None:
    frame = DecisionFrame(
        decision_point="Approve bounded comms inject",
        actor="Scenario inject approval authority",
        objectives=["Improve training transfer"],
        stakeholders=["training audience"],
        reversibility=DecisionReversibility.PARTIALLY_REVERSIBLE,
        error_cost_notes="False escalation can overload the training audience.",
    )
    utility = DecisionUtility(
        expected_benefit=0.62,
        expected_harm=0.21,
        confidence_penalty=0.08,
        safety_penalty=0.21,
        policy_penalty=0.0,
        net_utility=0.42,
        rationale="Balanced learning value against safety risk.",
    )
    support = DecisionSupportAssessment(
        uncertainty=0.18,
        calibration_band=CalibrationBand.HIGH,
        reliance_guidance=RelianceGuidance.PROCEED_WITH_REVIEW,
        value_of_information="Current evidence is sufficient for human review.",
    )

    encoded = {
        "frame": frame.model_dump(mode="json", by_alias=True),
        "utility": utility.model_dump(mode="json", by_alias=True),
        "support": support.model_dump(mode="json", by_alias=True),
    }

    assert encoded["frame"]["decisionPoint"] == "Approve bounded comms inject"
    assert encoded["utility"]["netUtility"] == 0.42
    assert encoded["support"]["relianceGuidance"] == RelianceGuidance.PROCEED_WITH_REVIEW.value
