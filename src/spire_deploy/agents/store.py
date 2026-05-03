from __future__ import annotations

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
