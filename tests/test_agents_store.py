from __future__ import annotations

from spire_deploy.agents import InMemoryPlanningRunStore, PlanningState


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
