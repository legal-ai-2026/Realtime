from __future__ import annotations

import sys
from types import ModuleType

import pytest

from spire_deploy.config import load_settings
from spire_deploy.osdk import (
    DynamicFoundryOSDKGateway,
    FoundryActionError,
    build_foundry_action_gateway,
    build_foundry_osdk_gateway,
)


def test_foundry_gateway_reports_disabled_without_config() -> None:
    gateway = build_foundry_osdk_gateway(load_settings({}))

    status = gateway.status()

    assert status.configured is False
    assert status.ready is False


def test_dynamic_foundry_gateway_constructs_generated_client(monkeypatch) -> None:
    module = ModuleType("fake_system3_osdk")

    class ConfidentialClientAuth:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    class FoundryClient:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    module.ConfidentialClientAuth = ConfidentialClientAuth
    module.FoundryClient = FoundryClient
    monkeypatch.setitem(sys.modules, "fake_system3_osdk", module)

    gateway = DynamicFoundryOSDKGateway(
        load_settings(
            {
                "FOUNDRY_URL": "https://example.palantirfoundry.com",
                "FOUNDRY_OSDK_MODULE": "fake_system3_osdk",
                "FOUNDRY_CLIENT_ID": "client-id",
                "FOUNDRY_CLIENT_SECRET": "client-secret",
            }
        )
    )

    status = gateway.status()
    client = gateway.client()

    assert status.ready is True
    assert status.auth_mode == "client_credentials"
    assert client.kwargs["hostname"] == "https://example.palantirfoundry.com"


def test_foundry_action_gateway_is_disabled_without_osdk_config() -> None:
    settings = load_settings({"FOUNDRY_WRITE_MODE": "best_effort"})
    gateway = build_foundry_action_gateway(settings, build_foundry_osdk_gateway(settings))

    invocation = gateway.invoke("ProposeCOA", {"missionId": "mission-1", "requestedBy": "operator"})

    assert invocation.attempted is False
    assert invocation.succeeded is None
    assert invocation.mode == "best_effort"


def test_dynamic_foundry_action_gateway_invokes_generated_action(monkeypatch) -> None:
    calls: list[dict[str, str]] = []
    module = ModuleType("fake_system3_actions_osdk")

    class ConfidentialClientAuth:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    class Actions:
        def ingest_field_evidence(
            self,
            mission_id: str,
            reported_by: str,
            evidence_text: str,
            source_type: str,
        ) -> None:
            calls.append(
                {
                    "mission_id": mission_id,
                    "reported_by": reported_by,
                    "evidence_text": evidence_text,
                    "source_type": source_type,
                }
            )

    class Ontology:
        def __init__(self) -> None:
            self.actions = Actions()

    class FoundryClient:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.ontology = Ontology()

    module.ConfidentialClientAuth = ConfidentialClientAuth
    module.FoundryClient = FoundryClient
    monkeypatch.setitem(sys.modules, "fake_system3_actions_osdk", module)
    settings = load_settings(
        {
            "FOUNDRY_URL": "https://example.palantirfoundry.com",
            "FOUNDRY_OSDK_MODULE": "fake_system3_actions_osdk",
            "FOUNDRY_CLIENT_ID": "client-id",
            "FOUNDRY_CLIENT_SECRET": "client-secret",
            "FOUNDRY_WRITE_MODE": "best_effort",
        }
    )
    gateway = build_foundry_action_gateway(settings, DynamicFoundryOSDKGateway(settings))

    invocation = gateway.invoke(
        "IngestFieldEvidence",
        {
            "missionId": "mission-1",
            "reportedBy": "operator",
            "evidenceText": "Synthetic evidence.",
            "sourceType": "InstructorObservation",
        },
    )

    assert invocation.attempted is True
    assert invocation.succeeded is True
    assert calls == [
        {
            "mission_id": "mission-1",
            "reported_by": "operator",
            "evidence_text": "Synthetic evidence.",
            "source_type": "InstructorObservation",
        }
    ]


def test_required_foundry_action_mode_raises_when_action_is_missing(monkeypatch) -> None:
    module = ModuleType("fake_system3_missing_actions_osdk")

    class ConfidentialClientAuth:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    class FoundryClient:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    module.ConfidentialClientAuth = ConfidentialClientAuth
    module.FoundryClient = FoundryClient
    monkeypatch.setitem(sys.modules, "fake_system3_missing_actions_osdk", module)
    settings = load_settings(
        {
            "FOUNDRY_URL": "https://example.palantirfoundry.com",
            "FOUNDRY_OSDK_MODULE": "fake_system3_missing_actions_osdk",
            "FOUNDRY_CLIENT_ID": "client-id",
            "FOUNDRY_CLIENT_SECRET": "client-secret",
            "FOUNDRY_WRITE_MODE": "required",
        }
    )
    gateway = build_foundry_action_gateway(settings, DynamicFoundryOSDKGateway(settings))

    with pytest.raises(FoundryActionError, match="ProposeCOA"):
        gateway.invoke("ProposeCOA", {"missionId": "mission-1", "requestedBy": "operator"})
