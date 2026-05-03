from __future__ import annotations

import json
from pathlib import Path

from .models import (
    EnemyEntity,
    EnemyPattern,
    IntelReport,
    Mission,
    MissionContextResponse,
    ROERule,
    Soldier,
    TerrainFeature,
    Unit,
)


class SyntheticRepository:
    """Loads deterministic JSON fixtures for local operation and tests."""

    def __init__(self, data_dir: Path | str = "data/synthetic") -> None:
        self.data_dir = Path(data_dir)
        self.units = self._load_many("units.json", Unit)
        self.soldiers = self._load_many("soldiers.json", Soldier)
        self.missions = self._load_many("missions.json", Mission)
        self.enemy_entities = self._load_many("enemy_entities.json", EnemyEntity)
        self.enemy_patterns = self._load_many("enemy_patterns.json", EnemyPattern)
        self.intel_reports = self._load_many("intel_reports.json", IntelReport)
        self.roe_rules = self._load_many("roe_rules.json", ROERule)
        self.terrain_features = self._load_many("terrain_features.json", TerrainFeature)

    def _load_many(self, filename: str, model_type):
        path = self.data_dir / filename
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = [model_type.model_validate(item) for item in payload]
        id_field = next(field for field in model_type.model_fields if field.endswith("_id") or field == "report_id")
        return {getattr(item, id_field): item for item in items}

    def list_missions(self) -> list[Mission]:
        return sorted(self.missions.values(), key=lambda mission: mission.name)

    def mission_context(self, mission_id: str) -> MissionContextResponse | None:
        mission = self.missions.get(mission_id)
        if mission is None:
            return None
        unit = self.units[mission.unit_id]
        assigned = [self.soldiers[soldier_id] for soldier_id in mission.assigned_soldier_ids]
        reports = [self.intel_reports[report_id] for report_id in mission.intel_report_ids]
        patterns = [
            pattern
            for pattern in self.enemy_patterns.values()
            if set(pattern.cited_intel_report_ids).intersection(mission.intel_report_ids)
        ]
        roe_rules = [self.roe_rules[rule_id] for rule_id in mission.roe_rule_ids]
        terrain = [self.terrain_features[feature_id] for feature_id in mission.terrain_feature_ids]
        return MissionContextResponse(
            mission=mission,
            unit=unit,
            assigned_soldiers=assigned,
            intel_reports=reports,
            enemy_patterns=patterns,
            roe_rules=roe_rules,
            terrain_features=terrain,
        )

    def assign_soldiers(self, mission_id: str, soldier_ids: list[str]) -> Mission | None:
        mission = self.missions.get(mission_id)
        if mission is None:
            return None
        missing = [soldier_id for soldier_id in soldier_ids if soldier_id not in self.soldiers]
        if missing:
            raise KeyError(f"unknown soldier ids: {', '.join(missing)}")
        updated = mission.model_copy(update={"assigned_soldier_ids": soldier_ids})
        self.missions[mission_id] = updated
        return updated
