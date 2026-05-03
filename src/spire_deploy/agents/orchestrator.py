from __future__ import annotations

from ..domain.models import COAProposeRequest
from ..domain.repository import SyntheticRepository
from .contracts import PlanningState
from .local import COACriticAgent, EnemyPatternMinerAgent, MissionContextAgent, PlanningGuardAgent, ScenarioGeneratorAgent


class PlanningOrchestrator:
    def __init__(self, repository: SyntheticRepository) -> None:
        self.repository = repository
        self.context_agent = MissionContextAgent(repository)
        self.pattern_agent = EnemyPatternMinerAgent()
        self.scenario_agent = ScenarioGeneratorAgent()
        self.coa_agent = COACriticAgent()
        self.guard_agent = PlanningGuardAgent()

    def propose_coas(self, request: COAProposeRequest) -> PlanningState:
        state = PlanningState(
            mission_id=request.mission_id,
            requested_by=request.requested_by,
            external_source_refs=request.source_refs,
        )
        state = self.context_agent.run(state)
        state = self.pattern_agent.run(state)
        state = self.scenario_agent.run(state)
        state = self.coa_agent.run(state)
        return self.guard_agent.run(state)
