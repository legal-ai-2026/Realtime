from __future__ import annotations

import importlib
import inspect
import re
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from ..config import InfrastructureSettings
from ..domain.models import FoundryActionInvocation
from .client import FoundryOSDKGateway

FOUNDRY_ACTION_API_NAMES: tuple[str, ...] = (
    "GenerateRehearsalScenario",
    "IngestFieldEvidence",
    "ApproveScenarioInject",
    "ProposeCOA",
    "ExtractLessonsLearned",
    "CaptureDecisionOutcome",
    "CaptureTeamCalibration",
)


class FoundryActionError(RuntimeError):
    """Raised when Foundry action mirroring is required but cannot complete."""


class FoundryActionGateway(Protocol):
    def action_api_names(self) -> list[str]:
        ...

    def invoke(self, action_api_name: str, payload: Mapping[str, Any]) -> FoundryActionInvocation:
        ...


class DisabledFoundryActionGateway:
    def __init__(self, settings: InfrastructureSettings, detail: str) -> None:
        self.settings = settings
        self.detail = detail

    def action_api_names(self) -> list[str]:
        return list(FOUNDRY_ACTION_API_NAMES)

    def invoke(self, action_api_name: str, payload: Mapping[str, Any]) -> FoundryActionInvocation:
        if self.settings.foundry_write_mode == "required":
            raise FoundryActionError(f"Foundry action {action_api_name} cannot run: {self.detail}")
        return FoundryActionInvocation(
            action_api_name=action_api_name,
            mode=self.settings.foundry_write_mode,
            attempted=False,
            detail=self.detail,
        )


class DynamicFoundryActionGateway:
    def __init__(self, settings: InfrastructureSettings, osdk_gateway: FoundryOSDKGateway) -> None:
        self.settings = settings
        self.osdk_gateway = osdk_gateway

    def action_api_names(self) -> list[str]:
        return list(FOUNDRY_ACTION_API_NAMES)

    def invoke(self, action_api_name: str, payload: Mapping[str, Any]) -> FoundryActionInvocation:
        if self.settings.foundry_write_mode == "disabled":
            return FoundryActionInvocation(
                action_api_name=action_api_name,
                mode=self.settings.foundry_write_mode,
                attempted=False,
                detail="FOUNDRY_WRITE_MODE is disabled",
            )

        try:
            module = importlib.import_module(self.settings.foundry_osdk_module or "")
            client = self.osdk_gateway.client()
            action_callable = _resolve_action_callable(client, module, action_api_name)
            if action_callable is None:
                raise FoundryActionError(f"generated OSDK module does not expose action {action_api_name}")
            _invoke_action_callable(action_callable, payload)
        except Exception as exc:
            detail = str(exc) if isinstance(exc, FoundryActionError) else f"{exc.__class__.__name__}: {exc}"
            if self.settings.foundry_write_mode == "required":
                raise FoundryActionError(f"Foundry action {action_api_name} failed: {detail}") from exc
            return FoundryActionInvocation(
                action_api_name=action_api_name,
                mode=self.settings.foundry_write_mode,
                attempted=True,
                succeeded=False,
                detail=detail,
            )

        return FoundryActionInvocation(
            action_api_name=action_api_name,
            mode=self.settings.foundry_write_mode,
            attempted=True,
            succeeded=True,
            detail=f"called generated OSDK action {action_api_name}",
        )


def build_foundry_action_gateway(
    settings: InfrastructureSettings,
    osdk_gateway: FoundryOSDKGateway,
) -> FoundryActionGateway:
    if not settings.foundry_url or not settings.foundry_osdk_module:
        return DisabledFoundryActionGateway(settings, "FOUNDRY_URL and FOUNDRY_OSDK_MODULE are required")
    if not (
        (settings.foundry_client_id and settings.foundry_client_secret)
        or settings.foundry_token
    ):
        return DisabledFoundryActionGateway(
            settings,
            "FOUNDRY_CLIENT_ID/FOUNDRY_CLIENT_SECRET or FOUNDRY_TOKEN is required",
        )
    return DynamicFoundryActionGateway(settings, osdk_gateway)


def _resolve_action_callable(client: Any, module: Any, action_api_name: str) -> Callable[..., Any] | None:
    for container in _candidate_containers(client, module):
        for name in _candidate_names(action_api_name):
            action = _safe_getattr(container, name)
            action_callable = _callable_action(action)
            if action_callable is not None:
                return action_callable
    return None


def _candidate_containers(client: Any, module: Any) -> list[Any]:
    candidates = [
        client,
        _lookup_path(client, ("actions",)),
        _lookup_path(client, ("ontology", "actions")),
        _lookup_path(client, ("ontology",)),
        module,
        _lookup_path(module, ("actions",)),
        _lookup_path(module, ("ontology", "actions")),
    ]
    seen: set[int] = set()
    unique: list[Any] = []
    for candidate in candidates:
        if candidate is None or id(candidate) in seen:
            continue
        seen.add(id(candidate))
        unique.append(candidate)
    return unique


def _lookup_path(root: Any, path: tuple[str, ...]) -> Any | None:
    current = root
    for part in path:
        current = _safe_getattr(current, part)
        if current is None:
            return None
    return current


def _safe_getattr(target: Any, name: str) -> Any | None:
    try:
        return getattr(target, name, None)
    except Exception:
        return None


def _callable_action(action: Any) -> Callable[..., Any] | None:
    if action is None:
        return None
    if callable(action):
        return action
    for method_name in ("apply", "execute", "run", "call", "create", "submit"):
        method = _safe_getattr(action, method_name)
        if callable(method):
            return method
    return None


def _candidate_names(action_api_name: str) -> list[str]:
    snake_name = _to_snake(action_api_name)
    lower_camel = action_api_name[:1].lower() + action_api_name[1:]
    return list(dict.fromkeys([action_api_name, lower_camel, snake_name]))


def _invoke_action_callable(action_callable: Callable[..., Any], payload: Mapping[str, Any]) -> Any:
    raw_payload = dict(payload)
    snake_payload = {_to_snake(key): value for key, value in raw_payload.items()}
    failures: list[str] = []
    for args, kwargs in (((), raw_payload), ((), snake_payload), ((raw_payload,), {})):
        try:
            result = action_callable(*args, **kwargs)
        except TypeError as exc:
            failures.append(str(exc))
            continue
        if inspect.isawaitable(result):
            raise FoundryActionError("async generated OSDK action callables are not supported by the sync gateway")
        return result
    detail = "; ".join(failures[-2:])
    raise FoundryActionError(f"generated OSDK action callable rejected the payload: {detail}")


def _to_snake(value: str) -> str:
    first_pass = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", value)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", first_pass).replace("-", "_").lower()
