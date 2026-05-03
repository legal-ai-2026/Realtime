from __future__ import annotations

from typing import Any

from ..config import InfrastructureSettings
from .contracts import COAApprovalEvent, PlanningState, PlanningUpdateEvent


class PlanningRunStore:
    def save(self, state: PlanningState) -> PlanningState:
        raise NotImplementedError

    def get(self, run_id: str) -> PlanningState | None:
        raise NotImplementedError

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        raise NotImplementedError

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        raise NotImplementedError

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        raise NotImplementedError

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        raise NotImplementedError


class InMemoryPlanningRunStore(PlanningRunStore):
    def __init__(self) -> None:
        self._runs: dict[str, PlanningState] = {}
        self._approval_events: list[COAApprovalEvent] = []
        self._update_events: list[PlanningUpdateEvent] = []

    def save(self, state: PlanningState) -> PlanningState:
        stored = state.model_copy(deep=True)
        self._runs[stored.run_id] = stored
        return stored.model_copy(deep=True)

    def get(self, run_id: str) -> PlanningState | None:
        state = self._runs.get(run_id)
        if state is None:
            return None
        return state.model_copy(deep=True)

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        if not any(item.event_id == event.event_id for item in self._approval_events):
            self._approval_events.append(event.model_copy(deep=True))

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        events = self._approval_events
        if run_id is not None:
            events = [event for event in events if event.run_id == run_id]
        return [event.model_copy(deep=True) for event in sorted(events, key=lambda item: item.occurred_at)[:limit]]

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        if not any(item.update_id == event.update_id for item in self._update_events):
            self._update_events.append(event.model_copy(deep=True))

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        events = self._update_events
        if object_type is not None:
            events = [event for event in events if event.object_type == object_type]
        if object_id is not None:
            events = [event for event in events if event.object_id == object_id]
        return [event.model_copy(deep=True) for event in sorted(events, key=lambda item: item.occurred_at)[:limit]]


class RedisPlanningRunStore(PlanningRunStore):
    def __init__(self, client: Any, key_prefix: str = "system3:planning-run", ttl_seconds: int = 86_400) -> None:
        self.client = client
        self.key_prefix = key_prefix.rstrip(":")
        self.ttl_seconds = ttl_seconds

    @classmethod
    def from_url(
        cls,
        redis_url: str,
        key_prefix: str = "system3:planning-run",
        ttl_seconds: int = 86_400,
        socket_timeout_seconds: float = 2.0,
    ):
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("redis package is required when REDIS_URL is configured") from exc
        return cls(
            redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=socket_timeout_seconds,
                socket_timeout=socket_timeout_seconds,
            ),
            key_prefix=key_prefix,
            ttl_seconds=ttl_seconds,
        )

    def save(self, state: PlanningState) -> PlanningState:
        payload = state.model_dump_json()
        self.client.set(self._key(state.run_id), payload, ex=self.ttl_seconds)
        return state.model_copy(deep=True)

    def get(self, run_id: str) -> PlanningState | None:
        payload = self.client.get(self._key(run_id))
        if payload is None:
            return None
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8")
        return PlanningState.model_validate_json(payload)

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        self._append_event(self._event_key("approval", event.run_id, event.event_id), event.model_dump_json())

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        if run_id is None:
            return []
        return [
            COAApprovalEvent.model_validate_json(payload)
            for payload in self._list_events(self._event_index_key("approval", run_id), limit)
        ]

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        self._append_event(self._event_key("update", event.object_id, event.update_id), event.model_dump_json())

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        if object_id is None:
            return []
        events = [
            PlanningUpdateEvent.model_validate_json(payload)
            for payload in self._list_events(self._event_index_key("update", object_id), limit)
        ]
        if object_type is not None:
            events = [event for event in events if event.object_type == object_type]
        return events

    def _key(self, run_id: str) -> str:
        return f"{self.key_prefix}:{run_id}"

    def _event_key(self, event_type: str, partition_id: str, event_id: str) -> str:
        return f"{self.key_prefix}:{event_type}:{partition_id}:{event_id}"

    def _event_index_key(self, event_type: str, partition_id: str) -> str:
        return f"{self.key_prefix}:{event_type}:{partition_id}:index"

    def _append_event(self, key: str, payload: str) -> None:
        self.client.set(key, payload, ex=self.ttl_seconds)
        index_key = ":".join(key.split(":")[:-1] + ["index"])
        if hasattr(self.client, "rpush"):
            self.client.rpush(index_key, key)
            if hasattr(self.client, "expire"):
                self.client.expire(index_key, self.ttl_seconds)

    def _list_events(self, index_key: str, limit: int) -> list[str]:
        if not hasattr(self.client, "lrange"):
            return []
        keys = self.client.lrange(index_key, 0, max(limit - 1, 0))
        payloads: list[str] = []
        for key in keys:
            payload = self.client.get(key)
            if payload is None:
                continue
            if isinstance(payload, bytes):
                payload = payload.decode("utf-8")
            payloads.append(payload)
        return payloads


def build_planning_run_store(settings: InfrastructureSettings) -> PlanningRunStore:
    if settings.redis_url:
        return RedisPlanningRunStore.from_url(settings.redis_url)
    return InMemoryPlanningRunStore()
