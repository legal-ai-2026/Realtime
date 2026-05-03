from __future__ import annotations

import importlib
from typing import Any, Protocol

from ..config import InfrastructureSettings
from ..domain.models import FoundryConnectionStatus


class FoundryOSDKGateway(Protocol):
    def status(self) -> FoundryConnectionStatus:
        ...

    def client(self) -> Any:
        ...


class DisabledFoundryOSDKGateway:
    def __init__(self, detail: str = "FOUNDRY_URL and FOUNDRY_OSDK_MODULE are required") -> None:
        self.detail = detail

    def status(self) -> FoundryConnectionStatus:
        return FoundryConnectionStatus(configured=False, ready=False, detail=self.detail)

    def client(self) -> Any:
        raise RuntimeError(self.detail)


class DynamicFoundryOSDKGateway:
    def __init__(self, settings: InfrastructureSettings) -> None:
        self.settings = settings

    def status(self) -> FoundryConnectionStatus:
        if not self.settings.foundry_url or not self.settings.foundry_osdk_module:
            return FoundryConnectionStatus(
                configured=False,
                ready=False,
                detail="FOUNDRY_URL and FOUNDRY_OSDK_MODULE are required",
            )
        auth_mode = self._auth_mode()
        if auth_mode is None:
            return FoundryConnectionStatus(
                configured=True,
                ready=False,
                hostname=self.settings.foundry_url,
                osdk_module=self.settings.foundry_osdk_module,
                detail="FOUNDRY_CLIENT_ID/FOUNDRY_CLIENT_SECRET or FOUNDRY_TOKEN is required",
            )
        try:
            self.client()
        except Exception as exc:
            return FoundryConnectionStatus(
                configured=True,
                ready=False,
                hostname=self.settings.foundry_url,
                osdk_module=self.settings.foundry_osdk_module,
                auth_mode=auth_mode,
                detail=f"{exc.__class__.__name__}: {exc}",
            )
        return FoundryConnectionStatus(
            configured=True,
            ready=True,
            hostname=self.settings.foundry_url,
            osdk_module=self.settings.foundry_osdk_module,
            auth_mode=auth_mode,
            detail="OSDK client constructed",
        )

    def client(self) -> Any:
        if not self.settings.foundry_url or not self.settings.foundry_osdk_module:
            raise RuntimeError("FOUNDRY_URL and FOUNDRY_OSDK_MODULE are required")
        module = importlib.import_module(self.settings.foundry_osdk_module)
        foundry_client_type = getattr(module, "FoundryClient")
        auth = self._auth(module)
        return foundry_client_type(auth=auth, hostname=self.settings.foundry_url)

    def _auth(self, module: Any) -> Any:
        if self.settings.foundry_client_id and self.settings.foundry_client_secret:
            auth_type = getattr(module, "ConfidentialClientAuth")
            return auth_type(
                client_id=self.settings.foundry_client_id,
                client_secret=self.settings.foundry_client_secret,
                hostname=self.settings.foundry_url,
                should_refresh=True,
            )
        if self.settings.foundry_token:
            auth_type = _first_present(
                module,
                [
                    "BearerTokenAuth",
                    "TokenAuth",
                    "UserTokenAuth",
                    "FoundryTokenAuth",
                ],
            )
            if auth_type is None:
                raise RuntimeError(
                    "generated OSDK module does not expose a supported bearer-token auth class; "
                    "use FOUNDRY_CLIENT_ID and FOUNDRY_CLIENT_SECRET instead"
                )
            return auth_type(token=self.settings.foundry_token, hostname=self.settings.foundry_url)
        raise RuntimeError("FOUNDRY_CLIENT_ID/FOUNDRY_CLIENT_SECRET or FOUNDRY_TOKEN is required")

    def _auth_mode(self) -> str | None:
        if self.settings.foundry_client_id and self.settings.foundry_client_secret:
            return "client_credentials"
        if self.settings.foundry_token:
            return "bearer_token"
        return None


def build_foundry_osdk_gateway(settings: InfrastructureSettings) -> FoundryOSDKGateway:
    if not settings.foundry_url or not settings.foundry_osdk_module:
        return DisabledFoundryOSDKGateway()
    return DynamicFoundryOSDKGateway(settings)


def _first_present(module: Any, names: list[str]) -> Any | None:
    for name in names:
        value = getattr(module, name, None)
        if value is not None:
            return value
    return None
