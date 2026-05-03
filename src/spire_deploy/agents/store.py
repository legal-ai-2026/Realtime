from __future__ import annotations

from typing import Any

from ..config import InfrastructureSettings
from .contracts import PlanningState


class PlanningRunStore:
    def save(self, state: PlanningState) -> PlanningState:
        raise NotImplementedError

    def get(self, run_id: str) -> PlanningState | None:
        raise NotImplementedError


class InMemoryPlanningRunStore(PlanningRunStore):
    def __init__(self) -> None:
        self._runs: dict[str, PlanningState] = {}

    def save(self, state: PlanningState) -> PlanningState:
        stored = state.model_copy(deep=True)
        self._runs[stored.run_id] = stored
        return stored.model_copy(deep=True)

    def get(self, run_id: str) -> PlanningState | None:
        state = self._runs.get(run_id)
        if state is None:
            return None
        return state.model_copy(deep=True)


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

    def _key(self, run_id: str) -> str:
        return f"{self.key_prefix}:{run_id}"


def build_planning_run_store(settings: InfrastructureSettings) -> PlanningRunStore:
    if settings.redis_url:
        return RedisPlanningRunStore.from_url(settings.redis_url)
    return InMemoryPlanningRunStore()
