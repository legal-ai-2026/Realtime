from __future__ import annotations

import sys
from types import ModuleType

from spire_deploy.config import load_settings
from spire_deploy.osdk import DynamicFoundryOSDKGateway, build_foundry_osdk_gateway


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
