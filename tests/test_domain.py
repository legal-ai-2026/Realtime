from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from spire_deploy.domain.models import (
    COA,
    COAState,
    ClassificationMarking,
    InsertionOption,
    Mission,
    ROEStatus,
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
