from __future__ import annotations

from .models import MissionContextResponse, SourceRef


def synthetic_ref(object_type: str, object_id: str, role: str | None = None, field_path: str | None = None) -> SourceRef:
    return SourceRef(
        source_system="system3",
        object_type=object_type,
        object_id=object_id,
        locator=f"synthetic://system3/{object_type}/{object_id}",
        role=role,
        field_path=field_path,
    )


def context_source_refs(context: MissionContextResponse) -> list[SourceRef]:
    return dedupe_source_refs(
        [
            synthetic_ref("Mission", context.mission.mission_id, "mission_context", "$.mission"),
            synthetic_ref("Unit", context.unit.unit_id, "mission_context", "$.unit"),
            *[
                synthetic_ref("Soldier", soldier.soldier_id, "assigned_soldier", "$.assignedSoldiers")
                for soldier in context.assigned_soldiers
            ],
            *[
                synthetic_ref("IntelReport", report.report_id, "mission_intel", "$.intelReports")
                for report in context.intel_reports
            ],
            *[
                synthetic_ref("EnemyPattern", pattern.pattern_id, "enemy_pattern", "$.enemyPatterns")
                for pattern in context.enemy_patterns
            ],
            *[synthetic_ref("ROERule", rule.roe_rule_id, "mission_roe", "$.roeRules") for rule in context.roe_rules],
            *[
                synthetic_ref("TerrainFeature", feature.feature_id, "terrain_context", "$.terrainFeatures")
                for feature in context.terrain_features
            ],
        ]
    )


def selected_pattern_refs(context: MissionContextResponse, pattern_ids: list[str]) -> list[SourceRef]:
    by_id = {pattern.pattern_id: pattern for pattern in context.enemy_patterns}
    return [
        synthetic_ref("EnemyPattern", pattern_id, "selected_enemy_pattern", "$.enemyPatterns")
        for pattern_id in pattern_ids
        if pattern_id in by_id
    ]


def mission_roe_refs(context: MissionContextResponse) -> list[SourceRef]:
    return [synthetic_ref("ROERule", rule.roe_rule_id, "mission_roe", "$.roeRules") for rule in context.roe_rules]


def mission_intel_refs(context: MissionContextResponse) -> list[SourceRef]:
    return [
        synthetic_ref("IntelReport", report.report_id, "mission_intel", "$.intelReports")
        for report in context.intel_reports
    ]


def dedupe_source_refs(refs: list[SourceRef]) -> list[SourceRef]:
    seen: set[tuple[str, str, str, str | None, str | None]] = set()
    deduped: list[SourceRef] = []
    for ref in refs:
        key = (ref.source_system, ref.object_type, ref.object_id, ref.locator, ref.field_path)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(ref)
    return deduped
