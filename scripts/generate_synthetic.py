from __future__ import annotations

import csv
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spire_deploy.domain.models import (
    ClassificationMarking,
    DeploymentOutcomesBatch,
    EnemyEntity,
    EnemyPattern,
    IntelReport,
    LessonCategory,
    LessonLearned,
    LessonSeverity,
    LessonsLearnedBatch,
    Mission,
    MissionPhase,
    ROERule,
    Soldier,
    TerrainFeature,
    Unit,
)
from spire_deploy.logic.local_stubs import extract_lessons

SEED = 3203
DATA_DIR = Path("data/synthetic")


def write_json(name: str, records) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = [record.model_dump(mode="json") for record in records]
    (DATA_DIR / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    random.seed(SEED)
    unit = Unit(unit_id="unit-viper-31", name="Viper 31", echelon="Platoon")
    soldiers = [
        Soldier(
            soldier_id="soldier-viper-31-actual",
            display_name="SYNTHETIC Avery Stone",
            rank="1LT",
            role="Platoon Leader",
            unit_id=unit.unit_id,
            qualifications=["Ranger", "Joint Fires Observer"],
        ),
        Soldier(
            soldier_id="soldier-viper-31-bravo",
            display_name="SYNTHETIC Morgan Hale",
            rank="SSG",
            role="Squad Leader",
            unit_id=unit.unit_id,
            qualifications=["Combat Lifesaver"],
        ),
        Soldier(
            soldier_id="soldier-viper-31-comms",
            display_name="SYNTHETIC Riley Quinn",
            rank="SPC",
            role="Radio Operator",
            unit_id=unit.unit_id,
            qualifications=["SINCGARS", "ATAK"],
        ),
    ]
    phases = [
        MissionPhase(
            phase_id="phase-compound-iron-1",
            name="Approach",
            sequence=1,
            objective="Move to release point without civilian disruption.",
            start_offset_minutes=0,
            duration_minutes=35,
        ),
        MissionPhase(
            phase_id="phase-compound-iron-2",
            name="Isolate",
            sequence=2,
            objective="Establish observation and confirm pattern-of-life.",
            start_offset_minutes=35,
            duration_minutes=25,
        ),
        MissionPhase(
            phase_id="phase-compound-iron-3",
            name="Clear",
            sequence=3,
            objective="Clear synthetic compound after human COA approval.",
            start_offset_minutes=60,
            duration_minutes=40,
        ),
    ]
    mission = Mission(
        mission_id="mission-compound-iron",
        name="Operation Compound Iron",
        unit_id=unit.unit_id,
        objective="Rehearse deployment options for a synthetic compound isolation mission.",
        area_of_operations="Synthetic Training Area Raven",
        classification_ceiling=ClassificationMarking.CUI,
        phases=phases,
        assigned_soldier_ids=[soldier.soldier_id for soldier in soldiers],
        roe_rule_ids=["roe-positive-id", "roe-human-approval", "roe-civilian-separation"],
        intel_report_ids=["intel-compound-iron-001", "intel-compound-iron-002"],
        terrain_feature_ids=["terrain-raven-wadi", "terrain-market-road"],
    )
    reports = [
        IntelReport(
            report_id="intel-compound-iron-001",
            title="Synthetic obstruction activity",
            summary="Training report describes recurring vehicle obstructions near the market road.",
            observed_at=datetime(2026, 4, 21, 18, 30, tzinfo=timezone.utc),
            source_type="SyntheticUAS",
        ),
        IntelReport(
            report_id="intel-compound-iron-002",
            title="Synthetic pattern-of-life window",
            summary="Training report identifies a low-civilian-density window before first light.",
            observed_at=datetime(2026, 4, 22, 2, 15, tzinfo=timezone.utc),
            source_type="SyntheticHUMINT",
        ),
    ]
    enemies = [
        EnemyEntity(
            enemy_id="enemy-synth-cell-raven",
            name="Synthetic Raven Cell",
            disposition="Training opposition force",
            assessed_strength="6-8 role players",
            last_observed_grid="SYN 1234 5678",
        )
    ]
    patterns = [
        EnemyPattern(
            pattern_id="pattern-obstruction-belt",
            title="Obstruction belt before compound approach",
            summary="Synthetic opposition force places temporary obstructions before patrol arrival.",
            confidence=0.82,
            cited_intel_report_ids=["intel-compound-iron-001"],
            enemy_ids=["enemy-synth-cell-raven"],
        ),
        EnemyPattern(
            pattern_id="pattern-low-light-withdrawal",
            title="Low-light withdrawal cue",
            summary="Synthetic role players reduce activity during the pre-dawn window.",
            confidence=0.74,
            cited_intel_report_ids=["intel-compound-iron-002"],
            enemy_ids=["enemy-synth-cell-raven"],
        ),
    ]
    roe_rules = [
        ROERule(
            roe_rule_id="roe-positive-id",
            title="Positive Identification",
            text="Effects require positive identification in the synthetic exercise lane.",
            prohibits=["effects without identification"],
        ),
        ROERule(
            roe_rule_id="roe-human-approval",
            title="Human COA Approval Gate",
            text="A commander must approve COA execution before any simulated effects escalation.",
            prohibits=["autonomous engagement"],
        ),
        ROERule(
            roe_rule_id="roe-civilian-separation",
            title="Civilian Separation",
            text="Training actions must preserve separation from synthetic civilian role players.",
            prohibits=["ignore collateral"],
        ),
    ]
    terrain = [
        TerrainFeature(
            feature_id="terrain-raven-wadi",
            name="Raven Wadi",
            feature_type="dry creek bed",
            grid="SYN 1200 5600",
            tactical_note="Can mask dismounted movement but slows CASEVAC.",
        ),
        TerrainFeature(
            feature_id="terrain-market-road",
            name="Market Road",
            feature_type="urban route",
            grid="SYN 1250 5650",
            tactical_note="Fast convoy access with obstruction risk.",
        ),
    ]
    lessons = extract_lessons(mission.mission_id)
    outcomes = DeploymentOutcomesBatch(
        batch_id="outcomes-compound-iron-001",
        mission_id=mission.mission_id,
        outcomes=[
            {"eventId": "telemetry-compound-iron-001", "phase": "Isolate", "latencySeconds": 94},
            {"eventId": "telemetry-compound-iron-002", "phase": "Clear", "roeStatus": "NeedsReview"},
        ],
    )

    write_json("units.json", [unit])
    write_json("soldiers.json", soldiers)
    write_json("missions.json", [mission])
    write_json("intel_reports.json", reports)
    write_json("enemy_entities.json", enemies)
    write_json("enemy_patterns.json", patterns)
    write_json("roe_rules.json", roe_rules)
    write_json("terrain_features.json", terrain)
    write_json("aar_samples.json", [LessonsLearnedBatch(batch_id="lessons-compound-iron-001", mission_id=mission.mission_id, lessons=lessons)])
    write_json("telemetry_samples.json", [outcomes])

    with (DATA_DIR / "soldiers.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["soldier_id", "display_name", "rank", "role", "unit_id"])
        writer.writeheader()
        for soldier in soldiers:
            writer.writerow(
                {
                    "soldier_id": soldier.soldier_id,
                    "display_name": soldier.display_name,
                    "rank": soldier.rank,
                    "role": soldier.role,
                    "unit_id": soldier.unit_id,
                }
            )
    print(f"generated synthetic fixtures in {DATA_DIR}")


if __name__ == "__main__":
    main()
