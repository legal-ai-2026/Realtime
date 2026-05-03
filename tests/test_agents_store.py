from __future__ import annotations

from spire_deploy.agents import InMemoryPlanningRunStore, PlanningState, RedisPlanningRunStore, build_planning_run_store
from spire_deploy.config import load_settings


def test_in_memory_planning_run_store_saves_and_returns_copy() -> None:
    store = InMemoryPlanningRunStore()
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")

    saved = store.save(state)
    fetched = store.get(state.run_id)

    assert saved == state
    assert fetched == state
    assert fetched is not state


def test_in_memory_planning_run_store_returns_none_for_missing_run() -> None:
    store = InMemoryPlanningRunStore()

    assert store.get("planning-run-missing") is None


def test_redis_planning_run_store_round_trips_json_payload() -> None:
    client = FakeRedis()
    store = RedisPlanningRunStore(client, ttl_seconds=60)
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")

    saved = store.save(state)
    fetched = store.get(state.run_id)

    assert saved == state
    assert fetched == state
    assert client.expirations == {f"system3:planning-run:{state.run_id}": 60}


def test_build_planning_run_store_uses_memory_without_redis_url() -> None:
    store = build_planning_run_store(load_settings({}))

    assert isinstance(store, InMemoryPlanningRunStore)


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int | None] = {}

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.values[key] = value
        self.expirations[key] = ex

    def get(self, key: str) -> str | None:
        return self.values.get(key)
