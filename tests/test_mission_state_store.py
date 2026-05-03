from __future__ import annotations

from typing import Any

from spire_deploy.config import load_settings
from spire_deploy.domain.models import (
    EvidenceSourceType,
    FieldEvidenceInput,
    LessonCaptureRequest,
    ScenarioInjectState,
    TeamCalibrationCaptureRequest,
)
from spire_deploy.domain.repository import SyntheticRepository
from spire_deploy.logic import (
    MissionStateMemoryStore,
    PostgresMissionStateStore,
    build_mission_state_store,
    capture_lesson,
    field_evidence_from_request,
    process_field_evidence,
    signals_from_team_calibration,
    build_team_calibration_snapshot,
)


def test_memory_mission_state_store_round_trips_evidence_state_inject_and_lesson() -> None:
    store = MissionStateMemoryStore()
    request, response = _sample_ingest_response()
    evidence = field_evidence_from_request(request, response.evidence_id)

    saved = store.save_ingest(evidence, response)
    approved = saved.recommendations[0].model_copy(update={"state": ScenarioInjectState.APPROVED})
    lesson = capture_lesson(
        LessonCaptureRequest(
            mission_id=saved.mission_id,
            approved_inject_id="inject-test",
            recorded_by="instructor.viper",
            aar_note="Team recovered comms discipline after explicit confirmation checks.",
        ),
        approved,
    )

    store.store_approved_inject("inject-test", approved)
    store.store_lesson(lesson)
    signal = _sample_team_calibration_signal()
    snapshot = build_team_calibration_snapshot(
        SyntheticRepository().mission_context("mission-compound-iron"),
        team_id=signal.team_id,
        signals=[signal],
    )
    store.store_team_calibration_signal(signal)
    store.store_team_calibration_snapshot(snapshot)

    assert store.get_evidence(evidence.evidence_id) == evidence
    assert store.get_ingest(response.evidence_id) == response
    assert store.latest_state(response.mission_id) == response.state_estimate
    assert store.list_state_estimates(response.mission_id) == [response.state_estimate]
    recommendations = store.list_recommendations(response.mission_id)
    assert [item.recommendation_id for item in recommendations] == [
        item.recommendation_id for item in response.recommendations
    ]
    assert recommendations[0].state == ScenarioInjectState.APPROVED
    assert store.get_approved_inject("inject-test") == approved
    assert store.list_scenario_injects(response.mission_id) == [approved]
    assert store.get_scenario_inject_record("inject-test").recommendation == approved
    assert store.list_scenario_inject_records(response.mission_id)[0].inject_id == "inject-test"
    assert store.get_lesson(lesson.lesson.lesson_id) == lesson
    assert store.list_lessons(response.mission_id) == [lesson]
    assert store.list_team_calibration_signals(response.mission_id, team_id=signal.team_id) == [signal]
    assert store.latest_team_calibration_snapshot(response.mission_id, team_id=signal.team_id) == snapshot

    fetched = store.get_ingest(response.evidence_id)
    assert fetched is not response


def test_postgres_mission_state_store_persists_closed_loop_payloads() -> None:
    connection = FakeMissionStatePostgresConnection()
    store = PostgresMissionStateStore(lambda: connection)
    request, response = _sample_ingest_response()
    evidence = field_evidence_from_request(request, response.evidence_id)

    saved = store.save_ingest(evidence, response)
    approved = saved.recommendations[0].model_copy(update={"state": ScenarioInjectState.APPROVED})
    lesson = capture_lesson(
        LessonCaptureRequest(
            mission_id=saved.mission_id,
            approved_inject_id="inject-test",
            recorded_by="instructor.viper",
            aar_note="Team recovered comms discipline after explicit confirmation checks.",
        ),
        approved,
    )
    store.store_approved_inject("inject-test", approved)
    store.store_lesson(lesson)
    signal = _sample_team_calibration_signal()
    snapshot = build_team_calibration_snapshot(
        SyntheticRepository().mission_context("mission-compound-iron"),
        team_id=signal.team_id,
        signals=[signal],
    )
    store.store_team_calibration_signal(signal)
    store.store_team_calibration_snapshot(snapshot)

    assert store.get_evidence(evidence.evidence_id) == evidence
    assert store.get_ingest(response.evidence_id) == response
    assert store.latest_state(response.mission_id) == response.state_estimate
    assert store.list_observations(response.mission_id) == response.observations
    assert {item.recommendation_id for item in store.list_recommendations(response.mission_id)} == {
        item.recommendation_id for item in response.recommendations
    }
    assert store.get_approved_inject("inject-test") == approved
    assert store.list_scenario_injects(response.mission_id) == [approved]
    assert store.get_scenario_inject_record("inject-test").recommendation == approved
    assert store.list_scenario_inject_records(response.mission_id)[0].inject_id == "inject-test"
    assert store.get_lesson(lesson.lesson.lesson_id) == lesson
    assert store.list_team_calibration_signals(response.mission_id, team_id=signal.team_id) == [signal]
    assert store.latest_team_calibration_snapshot(response.mission_id, team_id=signal.team_id) == snapshot
    assert any("create table if not exists field_evidence" in statement for statement in connection.statements)


def test_build_mission_state_store_uses_memory_without_database_url() -> None:
    store = build_mission_state_store(load_settings({}))

    assert isinstance(store, MissionStateMemoryStore)


def test_build_mission_state_store_uses_postgres_when_database_url_is_configured(monkeypatch) -> None:
    postgres = MissionStateMemoryStore()
    monkeypatch.setattr(PostgresMissionStateStore, "from_url", classmethod(lambda cls, url: postgres))

    store = build_mission_state_store(
        load_settings({"DATABASE_URL": "postgresql://system3:pass@postgres:5432/system3"})
    )

    assert store is postgres


def _sample_ingest_response():
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    request = FieldEvidenceInput(
        mission_id="mission-compound-iron",
        reported_by="instructor.viper",
        source_type=EvidenceSourceType.INSTRUCTOR_OBSERVATION,
        evidence_text="Radio acknowledgement was garbled and delayed decision handoff slowed movement.",
    )
    return request, process_field_evidence(request, context)


def _sample_team_calibration_signal():
    context = SyntheticRepository().mission_context("mission-compound-iron")
    assert context is not None
    request = TeamCalibrationCaptureRequest(
        mission_id="mission-compound-iron",
        team_id="team-viper-31",
        recorded_by="instructor.viper",
        observation_summary="Radio acknowledgement was garbled but the team recovered with confirmation checks.",
    )
    return signals_from_team_calibration(request, context)[0]


class FakeMissionStatePostgresConnection:
    def __init__(self) -> None:
        self.field_evidence: dict[str, dict[str, Any]] = {}
        self.evidence_ingests: dict[str, dict[str, Any]] = {}
        self.observations: dict[str, dict[str, Any]] = {}
        self.states: dict[str, dict[str, Any]] = {}
        self.recommendations: dict[str, dict[str, Any]] = {}
        self.injects: dict[str, dict[str, Any]] = {}
        self.lessons: dict[str, dict[str, Any]] = {}
        self.team_calibration_signals: dict[str, dict[str, Any]] = {}
        self.team_calibration_snapshots: dict[str, dict[str, Any]] = {}
        self.statements: list[str] = []

    def __enter__(self) -> "FakeMissionStatePostgresConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> "FakeMissionStatePostgresCursor":
        return FakeMissionStatePostgresCursor(self)


class FakeMissionStatePostgresCursor:
    def __init__(self, connection: FakeMissionStatePostgresConnection) -> None:
        self.connection = connection
        self.rows: list[tuple] = []

    def execute(self, sql: str, params: tuple | None = None) -> None:
        normalized = " ".join(sql.lower().split())
        self.connection.statements.append(normalized)
        params = params or ()

        if normalized.startswith("create table") or normalized.startswith("create index"):
            self.rows = []
        elif "insert into field_evidence" in normalized:
            self.connection.field_evidence[params[0]] = {
                "mission_id": params[1],
                "observed_at": params[2],
                "payload": params[4],
            }
            self.rows = []
        elif "insert into evidence_ingests" in normalized:
            self.connection.evidence_ingests[params[0]] = {
                "mission_id": params[1],
                "payload": params[2],
            }
            self.rows = []
        elif "insert into observations" in normalized:
            self.connection.observations[params[0]] = {
                "evidence_id": params[1],
                "mission_id": params[2],
                "payload": params[6],
            }
            self.rows = []
        elif "insert into mission_state_estimates" in normalized:
            self.connection.states[params[0]] = {
                "evidence_id": params[1],
                "mission_id": params[2],
                "produced_at": params[3],
                "payload": params[5],
            }
            self.rows = []
        elif "insert into scenario_inject_recommendations" in normalized:
            evidence_id = params[1]
            produced_at = params[4]
            if params[0] in self.connection.recommendations and "coalesce" in normalized:
                evidence_id = self.connection.recommendations[params[0]]["evidence_id"] or params[1]
                produced_at = self.connection.recommendations[params[0]]["produced_at"]
            self.connection.recommendations[params[0]] = {
                "evidence_id": evidence_id,
                "mission_id": params[2],
                "state": params[3],
                "produced_at": produced_at,
                "payload": params[6],
            }
            self.rows = []
        elif "insert into scenario_injects" in normalized:
            self.connection.injects[params[0]] = {
                "recommendation_id": params[1],
                "mission_id": params[2],
                "payload": params[4],
            }
            self.rows = []
        elif "insert into mission_lessons" in normalized:
            self.connection.lessons[params[0]] = {
                "mission_id": params[1],
                "payload": params[3],
            }
            self.rows = []
        elif "insert into team_calibration_signals" in normalized:
            self.connection.team_calibration_signals[params[0]] = {
                "mission_id": params[1],
                "team_id": params[2],
                "observed_at": params[3],
                "payload": params[5],
            }
            self.rows = []
        elif "insert into team_calibration_snapshots" in normalized:
            self.connection.team_calibration_snapshots[params[0]] = {
                "mission_id": params[1],
                "team_id": params[2],
                "produced_at": params[3],
                "payload": params[5],
            }
            self.rows = []
        elif normalized.startswith("select payload from field_evidence"):
            payload = self.connection.field_evidence.get(params[0], {}).get("payload")
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from evidence_ingests"):
            payload = self.connection.evidence_ingests.get(params[0], {}).get("payload")
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from observations where evidence_id"):
            rows = [
                row["payload"]
                for row in self.connection.observations.values()
                if row["evidence_id"] == params[0]
            ]
            self.rows = [(payload,) for payload in rows]
        elif normalized.startswith("select payload from observations where mission_id"):
            limit = params[-1]
            rows = [
                row["payload"]
                for row in self.connection.observations.values()
                if row["mission_id"] == params[0]
            ]
            self.rows = [(payload,) for payload in rows[:limit]]
        elif normalized.startswith("select payload from mission_state_estimates where evidence_id"):
            rows = [
                row
                for row in self.connection.states.values()
                if row["evidence_id"] == params[0]
            ]
            rows = sorted(rows, key=lambda row: row["produced_at"], reverse=True)
            self.rows = [] if not rows else [(rows[0]["payload"],)]
        elif normalized.startswith("select payload from mission_state_estimates where mission_id"):
            limit = params[-1] if "limit %s" in normalized else 1
            rows = [
                row
                for row in self.connection.states.values()
                if row["mission_id"] == params[0]
            ]
            reverse = "order by produced_at desc" in normalized
            rows = sorted(rows, key=lambda row: row["produced_at"], reverse=reverse)
            self.rows = [(row["payload"],) for row in rows[:limit]]
        elif normalized.startswith("select payload from scenario_inject_recommendations where evidence_id"):
            rows = [
                row
                for row in self.connection.recommendations.values()
                if row["evidence_id"] == params[0]
            ]
            rows = sorted(rows, key=lambda row: row["produced_at"])
            self.rows = [(row["payload"],) for row in rows]
        elif normalized.startswith("select payload from scenario_inject_recommendations where recommendation_id"):
            payload = self.connection.recommendations.get(params[0], {}).get("payload")
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from scenario_inject_recommendations where mission_id"):
            limit = params[-1]
            rows = [
                row
                for row in self.connection.recommendations.values()
                if row["mission_id"] == params[0]
            ]
            rows = sorted(rows, key=lambda row: row["produced_at"])
            self.rows = [(row["payload"],) for row in rows[:limit]]
        elif normalized.startswith("select inject_id, payload from scenario_injects where inject_id"):
            row = self.connection.injects.get(params[0])
            self.rows = [] if row is None else [(params[0], row["payload"])]
        elif normalized.startswith("select inject_id, payload from scenario_injects where mission_id"):
            limit = params[-1]
            rows = [
                (inject_id, row["payload"])
                for inject_id, row in self.connection.injects.items()
                if row["mission_id"] == params[0]
            ]
            self.rows = rows[:limit]
        elif normalized.startswith("select payload from scenario_injects where inject_id"):
            payload = self.connection.injects.get(params[0], {}).get("payload")
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from scenario_injects where mission_id"):
            limit = params[-1]
            rows = [
                row["payload"]
                for row in self.connection.injects.values()
                if row["mission_id"] == params[0]
            ]
            self.rows = [(payload,) for payload in rows[:limit]]
        elif normalized.startswith("select payload from mission_lessons where lesson_id"):
            payload = self.connection.lessons.get(params[0], {}).get("payload")
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from mission_lessons where mission_id"):
            limit = params[-1]
            rows = [
                row["payload"]
                for row in self.connection.lessons.values()
                if row["mission_id"] == params[0]
            ]
            self.rows = [(payload,) for payload in rows[:limit]]
        elif normalized.startswith("select payload from team_calibration_signals where mission_id"):
            limit = params[-1]
            has_team_filter = "and team_id" in normalized
            rows = [
                row
                for row in self.connection.team_calibration_signals.values()
                if row["mission_id"] == params[0] and (not has_team_filter or row["team_id"] == params[1])
            ]
            rows = sorted(rows, key=lambda row: row["observed_at"])
            self.rows = [(row["payload"],) for row in rows[:limit]]
        elif normalized.startswith("select payload from team_calibration_snapshots where mission_id"):
            limit = params[-1] if "limit %s" in normalized else 1
            has_team_filter = "and team_id" in normalized
            rows = [
                row
                for row in self.connection.team_calibration_snapshots.values()
                if row["mission_id"] == params[0] and (not has_team_filter or row["team_id"] == params[1])
            ]
            reverse = "order by produced_at desc" in normalized
            rows = sorted(rows, key=lambda row: row["produced_at"], reverse=reverse)
            self.rows = [(row["payload"],) for row in rows[:limit]]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchone(self) -> tuple | None:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> list[tuple]:
        return self.rows
