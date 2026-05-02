from __future__ import annotations

import pytest
from fastapi import HTTPException

from spire_deploy.gateway.auth import require_service_auth
from spire_deploy.gateway.main import assign_mission, healthz, mission_context, propose_coas
from spire_deploy.domain.models import COAProposeRequest, MissionAssignmentRequest

pytestmark = pytest.mark.usefixtures("service_api_key")


@pytest.fixture
def service_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYSTEM3_API_KEY", "test-system3-key")


def test_healthz_is_public() -> None:
    assert healthz()["status"] == "ok"


def test_auth_required_for_mission_context() -> None:
    with pytest.raises(HTTPException) as exc:
        require_service_auth(x_api_key=None)
    assert exc.value.status_code == 401


def test_auth_accepts_configured_service_key() -> None:
    assert require_service_auth(x_api_key="test-system3-key") is None


def test_mission_context_returns_soldiers_patterns_and_roe() -> None:
    payload = mission_context("mission-compound-iron")
    encoded = payload.model_dump(mode="json", by_alias=True)
    assert encoded["mission"]["name"] == "Operation Compound Iron"
    assert encoded["assignedSoldiers"]
    assert encoded["enemyPatterns"]
    assert encoded["roeRules"]


def test_mission_not_found() -> None:
    with pytest.raises(HTTPException) as exc:
        mission_context("mission-missing")
    assert exc.value.status_code == 404


def test_propose_coas_returns_three_rehearsals_and_three_coas() -> None:
    payload = propose_coas(COAProposeRequest(mission_id="mission-compound-iron", requested_by="system3.operator"))
    encoded = {
        "coas": [coa.model_dump(mode="json", by_alias=True) for coa in payload["coas"]],
        "rehearsalScenarios": [
            scenario.model_dump(mode="json", by_alias=True) for scenario in payload["rehearsalScenarios"]
        ],
    }
    assert len(encoded["coas"]) == 3
    assert len(encoded["rehearsalScenarios"]) == 3
    assert {coa["insertionOption"] for coa in encoded["coas"]} == {
        "GroundConvoy",
        "AirAssault",
        "DismountedPatrol",
    }
    assert all("roeStatus" in coa for coa in encoded["coas"])


def test_assignment_updates_in_memory_repository() -> None:
    response = assign_mission(
        MissionAssignmentRequest(
            mission_id="mission-compound-iron",
            soldier_ids=["soldier-viper-31-actual"],
            requested_by="system3.operator",
            justification="contract test",
        )
    )
    encoded = response["mission"].model_dump(mode="json", by_alias=True)
    assert encoded["assignedSoldierIds"] == ["soldier-viper-31-actual"]
