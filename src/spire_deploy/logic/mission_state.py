from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, TypeVar
from uuid import uuid4

from ..config import InfrastructureSettings
from ..domain.models import (
    ClassificationMarking,
    EvidenceBundle,
    FieldEvidence,
    EvidenceIngestResponse,
    FieldEvidenceInput,
    LessonCaptureRequest,
    LessonCaptureResponse,
    LessonCategory,
    LessonLearned,
    LessonSeverity,
    MissionContextResponse,
    MissionStateEstimate,
    Observation,
    ObservationType,
    PolicyCheck,
    RecommendationKind,
    ScenarioFamily,
    ScenarioInjectRecommendation,
    ScenarioInjectRecord,
    ScenarioInjectState,
    SourceRef,
    StateDimension,
    StateMetric,
    TeamCalibrationSignal,
    TeamCalibrationSnapshot,
)
from ..domain.provenance import dedupe_source_refs, synthetic_ref
from .decision_support import scenario_decision_artifacts

T = TypeVar("T")
ConnectionFactory = Callable[[], Any]


class MissionStateStore:
    def save_ingest(self, evidence: FieldEvidence, response: EvidenceIngestResponse) -> EvidenceIngestResponse:
        raise NotImplementedError

    def get_evidence(self, evidence_id: str) -> FieldEvidence | None:
        raise NotImplementedError

    def get_ingest(self, evidence_id: str) -> EvidenceIngestResponse | None:
        raise NotImplementedError

    def list_observations(self, mission_id: str, limit: int = 100) -> list[Observation]:
        raise NotImplementedError

    def latest_state(self, mission_id: str) -> MissionStateEstimate | None:
        raise NotImplementedError

    def list_state_estimates(self, mission_id: str, limit: int = 100) -> list[MissionStateEstimate]:
        raise NotImplementedError

    def get_recommendation(self, recommendation_id: str) -> ScenarioInjectRecommendation | None:
        raise NotImplementedError

    def list_recommendations(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        raise NotImplementedError

    def store_recommendation(
        self,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        raise NotImplementedError

    def store_approved_inject(
        self,
        inject_id: str,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        raise NotImplementedError

    def get_approved_inject(self, inject_id: str) -> ScenarioInjectRecommendation | None:
        raise NotImplementedError

    def list_scenario_injects(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        raise NotImplementedError

    def get_scenario_inject_record(self, inject_id: str) -> ScenarioInjectRecord | None:
        raise NotImplementedError

    def list_scenario_inject_records(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecord]:
        raise NotImplementedError

    def store_lesson(self, response: LessonCaptureResponse) -> LessonCaptureResponse:
        raise NotImplementedError

    def get_lesson(self, lesson_id: str) -> LessonCaptureResponse | None:
        raise NotImplementedError

    def list_lessons(self, mission_id: str, limit: int = 100) -> list[LessonCaptureResponse]:
        raise NotImplementedError

    def store_team_calibration_signal(self, signal: TeamCalibrationSignal) -> TeamCalibrationSignal:
        raise NotImplementedError

    def list_team_calibration_signals(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSignal]:
        raise NotImplementedError

    def store_team_calibration_snapshot(self, snapshot: TeamCalibrationSnapshot) -> TeamCalibrationSnapshot:
        raise NotImplementedError

    def latest_team_calibration_snapshot(
        self,
        mission_id: str,
        team_id: str | None = None,
    ) -> TeamCalibrationSnapshot | None:
        raise NotImplementedError

    def list_team_calibration_snapshots(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSnapshot]:
        raise NotImplementedError


class MissionStateMemoryStore(MissionStateStore):
    def __init__(self) -> None:
        self._evidence: dict[str, FieldEvidence] = {}
        self._ingests: dict[str, EvidenceIngestResponse] = {}
        self._observations_by_mission: dict[str, list[Observation]] = {}
        self._state_history_by_mission: dict[str, list[MissionStateEstimate]] = {}
        self._latest_state_by_mission: dict[str, MissionStateEstimate] = {}
        self._recommendations: dict[str, ScenarioInjectRecommendation] = {}
        self._recommendations_by_mission: dict[str, list[str]] = {}
        self._approved_injects: dict[str, ScenarioInjectRecommendation] = {}
        self._approved_injects_by_mission: dict[str, list[str]] = {}
        self._lessons: dict[str, LessonCaptureResponse] = {}
        self._lessons_by_mission: dict[str, list[str]] = {}
        self._team_calibration_signals: dict[str, TeamCalibrationSignal] = {}
        self._team_calibration_signals_by_mission: dict[str, list[str]] = {}
        self._team_calibration_snapshots: dict[str, TeamCalibrationSnapshot] = {}
        self._team_calibration_snapshots_by_mission: dict[str, list[str]] = {}

    def save_ingest(self, evidence: FieldEvidence, response: EvidenceIngestResponse) -> EvidenceIngestResponse:
        self._evidence[evidence.evidence_id] = evidence.model_copy(deep=True)
        stored = response.model_copy(deep=True)
        self._ingests[stored.evidence_id] = stored
        observations = self._observations_by_mission.setdefault(stored.mission_id, [])
        for observation in stored.observations:
            _replace_or_append(
                observations,
                observation.model_copy(deep=True),
                lambda item: item.observation_id == observation.observation_id,
            )
        self._latest_state_by_mission[stored.mission_id] = stored.state_estimate
        states = self._state_history_by_mission.setdefault(stored.mission_id, [])
        _replace_or_append(
            states,
            stored.state_estimate.model_copy(deep=True),
            lambda item: item.state_estimate_id == stored.state_estimate.state_estimate_id,
        )
        for recommendation in stored.recommendations:
            self._recommendations[recommendation.recommendation_id] = recommendation
            ids = self._recommendations_by_mission.setdefault(recommendation.mission_id, [])
            if recommendation.recommendation_id not in ids:
                ids.append(recommendation.recommendation_id)
        return stored.model_copy(deep=True)

    def get_evidence(self, evidence_id: str) -> FieldEvidence | None:
        evidence = self._evidence.get(evidence_id)
        if evidence is None:
            return None
        return evidence.model_copy(deep=True)

    def get_ingest(self, evidence_id: str) -> EvidenceIngestResponse | None:
        ingest = self._ingests.get(evidence_id)
        if ingest is None:
            return None
        return ingest.model_copy(deep=True)

    def list_observations(self, mission_id: str, limit: int = 100) -> list[Observation]:
        observations = self._observations_by_mission.get(mission_id, [])
        return [observation.model_copy(deep=True) for observation in observations[-_normalize_limit(limit) :]]

    def latest_state(self, mission_id: str) -> MissionStateEstimate | None:
        state = self._latest_state_by_mission.get(mission_id)
        if state is None:
            return None
        return state.model_copy(deep=True)

    def list_state_estimates(self, mission_id: str, limit: int = 100) -> list[MissionStateEstimate]:
        states = self._state_history_by_mission.get(mission_id, [])
        return [state.model_copy(deep=True) for state in states[-_normalize_limit(limit) :]]

    def get_recommendation(self, recommendation_id: str) -> ScenarioInjectRecommendation | None:
        recommendation = self._recommendations.get(recommendation_id)
        if recommendation is None:
            return None
        return recommendation.model_copy(deep=True)

    def list_recommendations(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        ids = self._recommendations_by_mission.get(mission_id, [])
        return [
            self._recommendations[recommendation_id].model_copy(deep=True)
            for recommendation_id in ids[-_normalize_limit(limit) :]
            if recommendation_id in self._recommendations
        ]

    def store_recommendation(
        self,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        stored = recommendation.model_copy(deep=True)
        self._recommendations[stored.recommendation_id] = stored
        ids = self._recommendations_by_mission.setdefault(stored.mission_id, [])
        if stored.recommendation_id not in ids:
            ids.append(stored.recommendation_id)
        return stored.model_copy(deep=True)

    def store_approved_inject(
        self,
        inject_id: str,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        stored = recommendation.model_copy(deep=True)
        self._approved_injects[inject_id] = stored
        ids = self._approved_injects_by_mission.setdefault(stored.mission_id, [])
        if inject_id not in ids:
            ids.append(inject_id)
        self._recommendations[stored.recommendation_id] = stored
        return stored.model_copy(deep=True)

    def get_approved_inject(self, inject_id: str) -> ScenarioInjectRecommendation | None:
        recommendation = self._approved_injects.get(inject_id)
        if recommendation is None:
            return None
        return recommendation.model_copy(deep=True)

    def list_scenario_injects(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        ids = self._approved_injects_by_mission.get(mission_id, [])
        return [
            self._approved_injects[inject_id].model_copy(deep=True)
            for inject_id in ids[-_normalize_limit(limit) :]
            if inject_id in self._approved_injects
        ]

    def get_scenario_inject_record(self, inject_id: str) -> ScenarioInjectRecord | None:
        recommendation = self._approved_injects.get(inject_id)
        if recommendation is None:
            return None
        return ScenarioInjectRecord(inject_id=inject_id, recommendation=recommendation.model_copy(deep=True))

    def list_scenario_inject_records(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecord]:
        ids = self._approved_injects_by_mission.get(mission_id, [])
        return [
            ScenarioInjectRecord(
                inject_id=inject_id,
                recommendation=self._approved_injects[inject_id].model_copy(deep=True),
            )
            for inject_id in ids[-_normalize_limit(limit) :]
            if inject_id in self._approved_injects
        ]

    def store_lesson(self, response: LessonCaptureResponse) -> LessonCaptureResponse:
        stored = response.model_copy(deep=True)
        self._lessons[stored.lesson.lesson_id] = stored
        ids = self._lessons_by_mission.setdefault(stored.lesson.mission_id, [])
        if stored.lesson.lesson_id not in ids:
            ids.append(stored.lesson.lesson_id)
        return stored.model_copy(deep=True)

    def get_lesson(self, lesson_id: str) -> LessonCaptureResponse | None:
        response = self._lessons.get(lesson_id)
        if response is None:
            return None
        return response.model_copy(deep=True)

    def list_lessons(self, mission_id: str, limit: int = 100) -> list[LessonCaptureResponse]:
        ids = self._lessons_by_mission.get(mission_id, [])
        return [
            self._lessons[lesson_id].model_copy(deep=True)
            for lesson_id in ids[-_normalize_limit(limit) :]
            if lesson_id in self._lessons
        ]

    def store_team_calibration_signal(self, signal: TeamCalibrationSignal) -> TeamCalibrationSignal:
        stored = signal.model_copy(deep=True)
        self._team_calibration_signals[stored.signal_id] = stored
        ids = self._team_calibration_signals_by_mission.setdefault(stored.mission_id, [])
        if stored.signal_id not in ids:
            ids.append(stored.signal_id)
        return stored.model_copy(deep=True)

    def list_team_calibration_signals(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSignal]:
        ids = self._team_calibration_signals_by_mission.get(mission_id, [])
        signals = [
            self._team_calibration_signals[signal_id]
            for signal_id in ids
            if signal_id in self._team_calibration_signals
            and (team_id is None or self._team_calibration_signals[signal_id].team_id == team_id)
        ]
        return [signal.model_copy(deep=True) for signal in signals[-_normalize_limit(limit) :]]

    def store_team_calibration_snapshot(self, snapshot: TeamCalibrationSnapshot) -> TeamCalibrationSnapshot:
        stored = snapshot.model_copy(deep=True)
        self._team_calibration_snapshots[stored.snapshot_id] = stored
        ids = self._team_calibration_snapshots_by_mission.setdefault(stored.mission_id, [])
        if stored.snapshot_id not in ids:
            ids.append(stored.snapshot_id)
        return stored.model_copy(deep=True)

    def latest_team_calibration_snapshot(
        self,
        mission_id: str,
        team_id: str | None = None,
    ) -> TeamCalibrationSnapshot | None:
        snapshots = self.list_team_calibration_snapshots(mission_id, team_id=team_id)
        if not snapshots:
            return None
        return snapshots[-1]

    def list_team_calibration_snapshots(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSnapshot]:
        ids = self._team_calibration_snapshots_by_mission.get(mission_id, [])
        snapshots = [
            self._team_calibration_snapshots[snapshot_id]
            for snapshot_id in ids
            if snapshot_id in self._team_calibration_snapshots
            and (team_id is None or self._team_calibration_snapshots[snapshot_id].team_id == team_id)
        ]
        return [snapshot.model_copy(deep=True) for snapshot in snapshots[-_normalize_limit(limit) :]]


class PostgresMissionStateStore(MissionStateStore):
    def __init__(self, connection_factory: ConnectionFactory) -> None:
        self.connection_factory = connection_factory
        self._schema_ready = False

    @classmethod
    def from_url(cls, database_url: str, connect_timeout_seconds: float = 2.0) -> "PostgresMissionStateStore":
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("psycopg package is required when DATABASE_URL is configured") from exc
        return cls(lambda: psycopg.connect(database_url, connect_timeout=connect_timeout_seconds))

    def save_ingest(self, evidence: FieldEvidence, response: EvidenceIngestResponse) -> EvidenceIngestResponse:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO field_evidence (evidence_id, mission_id, observed_at, source_refs, payload)
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (evidence_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    observed_at = EXCLUDED.observed_at,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    evidence.evidence_id,
                    evidence.mission_id,
                    evidence.observed_at,
                    _dump_source_refs(evidence),
                    evidence.model_dump_json(),
                ),
            )
            cursor.execute(
                """
                INSERT INTO evidence_ingests (evidence_id, mission_id, payload)
                VALUES (%s, %s, %s::jsonb)
                ON CONFLICT (evidence_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    payload = EXCLUDED.payload
                """,
                (
                    response.evidence_id,
                    response.mission_id,
                    response.model_dump_json(),
                ),
            )
            for observation in response.observations:
                cursor.execute(
                    """
                    INSERT INTO observations (
                        observation_id, evidence_id, mission_id, observation_type, confidence, source_refs, payload
                    )
                    VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                    ON CONFLICT (observation_id) DO UPDATE SET
                        evidence_id = EXCLUDED.evidence_id,
                        mission_id = EXCLUDED.mission_id,
                        observation_type = EXCLUDED.observation_type,
                        confidence = EXCLUDED.confidence,
                        source_refs = EXCLUDED.source_refs,
                        payload = EXCLUDED.payload
                    """,
                    (
                        observation.observation_id,
                        evidence.evidence_id,
                        observation.mission_id,
                        observation.observation_type.value,
                        observation.confidence,
                        _dump_source_refs(observation),
                        observation.model_dump_json(),
                    ),
                )
            cursor.execute(
                """
                INSERT INTO mission_state_estimates (
                    state_estimate_id, evidence_id, mission_id, produced_at, source_refs, payload
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (state_estimate_id) DO UPDATE SET
                    evidence_id = EXCLUDED.evidence_id,
                    mission_id = EXCLUDED.mission_id,
                    produced_at = EXCLUDED.produced_at,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    response.state_estimate.state_estimate_id,
                    evidence.evidence_id,
                    response.state_estimate.mission_id,
                    response.state_estimate.produced_at,
                    _dump_source_refs(response.state_estimate),
                    response.state_estimate.model_dump_json(),
                ),
            )
            for recommendation in response.recommendations:
                self._upsert_recommendation(cursor, recommendation, evidence.evidence_id)
        return response.model_copy(deep=True)

    def get_evidence(self, evidence_id: str) -> FieldEvidence | None:
        return self._fetch_one(
            FieldEvidence,
            "SELECT payload FROM field_evidence WHERE evidence_id = %s",
            (evidence_id,),
        )

    def get_ingest(self, evidence_id: str) -> EvidenceIngestResponse | None:
        stored = self._fetch_one(
            EvidenceIngestResponse,
            "SELECT payload FROM evidence_ingests WHERE evidence_id = %s",
            (evidence_id,),
        )
        if stored is not None:
            return stored
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT payload FROM field_evidence WHERE evidence_id = %s", (evidence_id,))
            evidence_row = cursor.fetchone()
            if evidence_row is None:
                return None
            evidence = _validate_json_payload(FieldEvidence, evidence_row[0])
            cursor.execute(
                "SELECT payload FROM observations WHERE evidence_id = %s ORDER BY observation_id ASC",
                (evidence_id,),
            )
            observations = [_validate_json_payload(Observation, row[0]) for row in cursor.fetchall()]
            cursor.execute(
                "SELECT payload FROM mission_state_estimates WHERE evidence_id = %s ORDER BY produced_at DESC LIMIT 1",
                (evidence_id,),
            )
            state_row = cursor.fetchone()
            if state_row is None:
                return None
            state = _validate_json_payload(MissionStateEstimate, state_row[0])
            cursor.execute(
                "SELECT payload FROM scenario_inject_recommendations WHERE evidence_id = %s ORDER BY produced_at ASC",
                (evidence_id,),
            )
            recommendations = [
                _validate_json_payload(ScenarioInjectRecommendation, row[0]) for row in cursor.fetchall()
            ]
        return EvidenceIngestResponse(
            evidence_id=evidence.evidence_id,
            mission_id=evidence.mission_id,
            observations=observations,
            state_estimate=state,
            recommendations=recommendations,
        )

    def list_observations(self, mission_id: str, limit: int = 100) -> list[Observation]:
        return self._fetch_many(
            Observation,
            "SELECT payload FROM observations WHERE mission_id = %s ORDER BY observation_id ASC LIMIT %s",
            (mission_id, _normalize_limit(limit)),
        )

    def latest_state(self, mission_id: str) -> MissionStateEstimate | None:
        return self._fetch_one(
            MissionStateEstimate,
            "SELECT payload FROM mission_state_estimates WHERE mission_id = %s ORDER BY produced_at DESC LIMIT 1",
            (mission_id,),
        )

    def list_state_estimates(self, mission_id: str, limit: int = 100) -> list[MissionStateEstimate]:
        return self._fetch_many(
            MissionStateEstimate,
            "SELECT payload FROM mission_state_estimates WHERE mission_id = %s ORDER BY produced_at ASC LIMIT %s",
            (mission_id, _normalize_limit(limit)),
        )

    def get_recommendation(self, recommendation_id: str) -> ScenarioInjectRecommendation | None:
        return self._fetch_one(
            ScenarioInjectRecommendation,
            "SELECT payload FROM scenario_inject_recommendations WHERE recommendation_id = %s",
            (recommendation_id,),
        )

    def list_recommendations(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        return self._fetch_many(
            ScenarioInjectRecommendation,
            "SELECT payload FROM scenario_inject_recommendations WHERE mission_id = %s ORDER BY produced_at ASC LIMIT %s",
            (mission_id, _normalize_limit(limit)),
        )

    def store_recommendation(
        self,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        self._ensure_schema()
        with self.connection_factory() as connection:
            self._upsert_recommendation(connection.cursor(), recommendation, None)
        return recommendation.model_copy(deep=True)

    def store_approved_inject(
        self,
        inject_id: str,
        recommendation: ScenarioInjectRecommendation,
    ) -> ScenarioInjectRecommendation:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            self._upsert_recommendation(cursor, recommendation, None)
            cursor.execute(
                """
                INSERT INTO scenario_injects (inject_id, recommendation_id, mission_id, source_refs, payload)
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (inject_id) DO UPDATE SET
                    recommendation_id = EXCLUDED.recommendation_id,
                    mission_id = EXCLUDED.mission_id,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    inject_id,
                    recommendation.recommendation_id,
                    recommendation.mission_id,
                    _dump_source_refs(recommendation),
                    recommendation.model_dump_json(),
                ),
            )
        return recommendation.model_copy(deep=True)

    def get_approved_inject(self, inject_id: str) -> ScenarioInjectRecommendation | None:
        return self._fetch_one(
            ScenarioInjectRecommendation,
            "SELECT payload FROM scenario_injects WHERE inject_id = %s",
            (inject_id,),
        )

    def list_scenario_injects(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecommendation]:
        return self._fetch_many(
            ScenarioInjectRecommendation,
            "SELECT payload FROM scenario_injects WHERE mission_id = %s ORDER BY inject_id ASC LIMIT %s",
            (mission_id, _normalize_limit(limit)),
        )

    def get_scenario_inject_record(self, inject_id: str) -> ScenarioInjectRecord | None:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT inject_id, payload FROM scenario_injects WHERE inject_id = %s", (inject_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        return ScenarioInjectRecord(
            inject_id=row[0],
            recommendation=_validate_json_payload(ScenarioInjectRecommendation, row[1]),
        )

    def list_scenario_inject_records(self, mission_id: str, limit: int = 100) -> list[ScenarioInjectRecord]:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT inject_id, payload FROM scenario_injects WHERE mission_id = %s ORDER BY inject_id ASC LIMIT %s",
                (mission_id, _normalize_limit(limit)),
            )
            rows = cursor.fetchall()
        return [
            ScenarioInjectRecord(
                inject_id=row[0],
                recommendation=_validate_json_payload(ScenarioInjectRecommendation, row[1]),
            )
            for row in rows
        ]

    def store_lesson(self, response: LessonCaptureResponse) -> LessonCaptureResponse:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO mission_lessons (lesson_id, mission_id, source_refs, payload)
                VALUES (%s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (lesson_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    response.lesson.lesson_id,
                    response.lesson.mission_id,
                    _dump_source_refs(response),
                    response.model_dump_json(),
                ),
            )
        return response.model_copy(deep=True)

    def get_lesson(self, lesson_id: str) -> LessonCaptureResponse | None:
        return self._fetch_one(
            LessonCaptureResponse,
            "SELECT payload FROM mission_lessons WHERE lesson_id = %s",
            (lesson_id,),
        )

    def list_lessons(self, mission_id: str, limit: int = 100) -> list[LessonCaptureResponse]:
        return self._fetch_many(
            LessonCaptureResponse,
            "SELECT payload FROM mission_lessons WHERE mission_id = %s ORDER BY lesson_id ASC LIMIT %s",
            (mission_id, _normalize_limit(limit)),
        )

    def store_team_calibration_signal(self, signal: TeamCalibrationSignal) -> TeamCalibrationSignal:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO team_calibration_signals (
                    signal_id, mission_id, team_id, observed_at, source_refs, payload
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (signal_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    team_id = EXCLUDED.team_id,
                    observed_at = EXCLUDED.observed_at,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    signal.signal_id,
                    signal.mission_id,
                    signal.team_id,
                    signal.observed_at,
                    _dump_source_refs(signal),
                    signal.model_dump_json(),
                ),
            )
        return signal.model_copy(deep=True)

    def list_team_calibration_signals(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSignal]:
        if team_id is None:
            return self._fetch_many(
                TeamCalibrationSignal,
                "SELECT payload FROM team_calibration_signals WHERE mission_id = %s ORDER BY observed_at ASC LIMIT %s",
                (mission_id, _normalize_limit(limit)),
            )
        return self._fetch_many(
            TeamCalibrationSignal,
            (
                "SELECT payload FROM team_calibration_signals "
                "WHERE mission_id = %s AND team_id = %s ORDER BY observed_at ASC LIMIT %s"
            ),
            (mission_id, team_id, _normalize_limit(limit)),
        )

    def store_team_calibration_snapshot(self, snapshot: TeamCalibrationSnapshot) -> TeamCalibrationSnapshot:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO team_calibration_snapshots (
                    snapshot_id, mission_id, team_id, produced_at, source_refs, payload
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (snapshot_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    team_id = EXCLUDED.team_id,
                    produced_at = EXCLUDED.produced_at,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload
                """,
                (
                    snapshot.snapshot_id,
                    snapshot.mission_id,
                    snapshot.team_id,
                    snapshot.produced_at,
                    _dump_source_refs(snapshot),
                    snapshot.model_dump_json(),
                ),
            )
        return snapshot.model_copy(deep=True)

    def latest_team_calibration_snapshot(
        self,
        mission_id: str,
        team_id: str | None = None,
    ) -> TeamCalibrationSnapshot | None:
        if team_id is None:
            return self._fetch_one(
                TeamCalibrationSnapshot,
                "SELECT payload FROM team_calibration_snapshots WHERE mission_id = %s ORDER BY produced_at DESC LIMIT 1",
                (mission_id,),
            )
        return self._fetch_one(
            TeamCalibrationSnapshot,
            (
                "SELECT payload FROM team_calibration_snapshots "
                "WHERE mission_id = %s AND team_id = %s ORDER BY produced_at DESC LIMIT 1"
            ),
            (mission_id, team_id),
        )

    def list_team_calibration_snapshots(
        self,
        mission_id: str,
        team_id: str | None = None,
        limit: int = 100,
    ) -> list[TeamCalibrationSnapshot]:
        if team_id is None:
            return self._fetch_many(
                TeamCalibrationSnapshot,
                "SELECT payload FROM team_calibration_snapshots WHERE mission_id = %s ORDER BY produced_at ASC LIMIT %s",
                (mission_id, _normalize_limit(limit)),
            )
        return self._fetch_many(
            TeamCalibrationSnapshot,
            (
                "SELECT payload FROM team_calibration_snapshots "
                "WHERE mission_id = %s AND team_id = %s ORDER BY produced_at ASC LIMIT %s"
            ),
            (mission_id, team_id, _normalize_limit(limit)),
        )

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            for statement in MISSION_STATE_POSTGRES_SCHEMA:
                cursor.execute(statement)
        self._schema_ready = True

    def _upsert_recommendation(
        self,
        cursor: Any,
        recommendation: ScenarioInjectRecommendation,
        evidence_id: str | None,
    ) -> None:
        cursor.execute(
            """
            INSERT INTO scenario_inject_recommendations (
                recommendation_id, evidence_id, mission_id, state, produced_at, source_refs, payload
            )
            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            ON CONFLICT (recommendation_id) DO UPDATE SET
                evidence_id = COALESCE(EXCLUDED.evidence_id, scenario_inject_recommendations.evidence_id),
                mission_id = EXCLUDED.mission_id,
                state = EXCLUDED.state,
                produced_at = COALESCE(scenario_inject_recommendations.produced_at, EXCLUDED.produced_at),
                source_refs = EXCLUDED.source_refs,
                payload = EXCLUDED.payload
            """,
            (
                recommendation.recommendation_id,
                evidence_id,
                recommendation.mission_id,
                recommendation.state.value,
                datetime.now(timezone.utc),
                _dump_source_refs(recommendation),
                recommendation.model_dump_json(),
            ),
        )

    def _fetch_one(self, model_type: type[T], query: str, params: tuple[Any, ...]) -> T | None:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(query, params)
            row = cursor.fetchone()
        if row is None:
            return None
        return _validate_json_payload(model_type, row[0])

    def _fetch_many(self, model_type: type[T], query: str, params: tuple[Any, ...]) -> list[T]:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
        return [_validate_json_payload(model_type, row[0]) for row in rows]


def build_mission_state_store(settings: InfrastructureSettings) -> MissionStateStore:
    if settings.database_url:
        return PostgresMissionStateStore.from_url(settings.database_url)
    return MissionStateMemoryStore()


def process_field_evidence(
    request: FieldEvidenceInput,
    context: MissionContextResponse,
) -> EvidenceIngestResponse:
    evidence_id = f"evidence-{uuid4()}"
    evidence_ref = SourceRef(
        source_system="system3",
        object_type="FieldEvidence",
        object_id=evidence_id,
        locator=f"memory://system3/FieldEvidence/{evidence_id}",
        role="raw_evidence",
        field_path="$.evidenceText",
    )
    source_refs = dedupe_source_refs([evidence_ref, *request.source_refs])
    observations = _observations_from_text(request, evidence_id, source_refs)
    state_estimate = estimate_mission_state(request.mission_id, observations, source_refs)
    recommendations = generate_scenario_recommendations(context, observations, state_estimate, source_refs)
    return EvidenceIngestResponse(
        evidence_id=evidence_id,
        mission_id=request.mission_id,
        observations=observations,
        state_estimate=state_estimate,
        recommendations=recommendations,
    )


def field_evidence_from_request(request: FieldEvidenceInput, evidence_id: str) -> FieldEvidence:
    return FieldEvidence(
        evidence_id=evidence_id,
        mission_id=request.mission_id,
        reported_by=request.reported_by,
        evidence_text=request.evidence_text,
        source_type=request.source_type,
        observed_at=request.observed_at,
        source_refs=request.source_refs,
        classification_marking=request.classification_marking,
    )


def estimate_mission_state(
    mission_id: str,
    observations: list[Observation],
    source_refs: list[SourceRef],
) -> MissionStateEstimate:
    scores = {dimension: 0.1 for dimension in StateDimension}
    weights: dict[ObservationType, dict[StateDimension, float]] = {
        ObservationType.FATIGUE: {
            StateDimension.FATIGUE_LOAD: 0.38,
            StateDimension.SAFETY_MARGIN_RISK: 0.12,
        },
        ObservationType.COMMUNICATIONS: {
            StateDimension.COMMUNICATION_DEGRADATION: 0.45,
            StateDimension.SITUATIONAL_CONFUSION: 0.15,
        },
        ObservationType.NAVIGATION: {
            StateDimension.SITUATIONAL_CONFUSION: 0.42,
            StateDimension.TEMPO_LOSS: 0.18,
        },
        ObservationType.LEADERSHIP: {
            StateDimension.LEADERSHIP_STRESS: 0.4,
            StateDimension.TEMPO_LOSS: 0.14,
        },
        ObservationType.TEMPO: {
            StateDimension.TEMPO_LOSS: 0.4,
            StateDimension.FATIGUE_LOAD: 0.1,
        },
        ObservationType.SAFETY: {
            StateDimension.SAFETY_MARGIN_RISK: 0.5,
        },
        ObservationType.WEATHER: {
            StateDimension.FATIGUE_LOAD: 0.16,
            StateDimension.SAFETY_MARGIN_RISK: 0.2,
            StateDimension.TEMPO_LOSS: 0.12,
        },
        ObservationType.TASK_PERFORMANCE: {
            StateDimension.SITUATIONAL_CONFUSION: 0.12,
            StateDimension.LEADERSHIP_STRESS: 0.08,
        },
    }
    for observation in observations:
        for dimension, weight in weights[observation.observation_type].items():
            scores[dimension] = min(1.0, scores[dimension] + weight * observation.confidence)

    confidence = _average([observation.confidence for observation in observations], default=0.45)
    observation_refs = dedupe_source_refs([ref for observation in observations for ref in observation.source_refs])
    metrics = [
        StateMetric(
            dimension=dimension,
            score=round(score, 2),
            confidence=round(confidence, 2),
            rationale=_metric_rationale(dimension, score, observations),
            source_refs=observation_refs,
        )
        for dimension, score in scores.items()
    ]
    return MissionStateEstimate(
        mission_id=mission_id,
        metrics=metrics,
        source_refs=dedupe_source_refs([*source_refs, *observation_refs]),
    )


def generate_scenario_recommendations(
    context: MissionContextResponse,
    observations: list[Observation],
    state_estimate: MissionStateEstimate,
    source_refs: list[SourceRef],
) -> list[ScenarioInjectRecommendation]:
    top_metric = max(state_estimate.metrics, key=lambda metric: metric.score)
    top_family = _family_for_dimension(top_metric.dimension)
    objective = _objective_for_family(top_family)
    observation_ids = [observation.observation_id for observation in observations]
    refs = dedupe_source_refs(
        [
            synthetic_ref("Mission", context.mission.mission_id, "mission_state"),
            *source_refs,
            *state_estimate.source_refs,
        ]
    )
    safety_risk = round(min(0.9, 0.2 + top_metric.score * 0.45 + _score_for(state_estimate, StateDimension.SAFETY_MARGIN_RISK) * 0.2), 2)
    checks = _policy_checks(context, state_estimate, refs, safety_risk)
    uncertainty = round(1 - top_metric.confidence, 2)
    recommended_learning_value = round(min(1.0, 0.45 + top_metric.score * 0.45), 2)
    fallback_safety_risk = round(max(0.05, safety_risk - 0.25), 2)
    recommended_artifacts = scenario_decision_artifacts(
        context=context,
        scenario_family=top_family,
        recommendation_kind=RecommendationKind.RECOMMENDED_CHANGE,
        expected_learning_value=recommended_learning_value,
        safety_risk=safety_risk,
        confidence=top_metric.confidence,
        uncertainty=uncertainty,
        policy_checks=checks,
    )
    fallback_artifacts = scenario_decision_artifacts(
        context=context,
        scenario_family=ScenarioFamily.ROLE_AMBIGUITY,
        recommendation_kind=RecommendationKind.SAFER_FALLBACK,
        expected_learning_value=0.55,
        safety_risk=fallback_safety_risk,
        confidence=top_metric.confidence,
        uncertainty=uncertainty,
        policy_checks=checks,
    )
    hold_artifacts = scenario_decision_artifacts(
        context=context,
        scenario_family=ScenarioFamily.HOLD_CURRENT_STATE,
        recommendation_kind=RecommendationKind.HOLD_CURRENT_STATE,
        expected_learning_value=0.25,
        safety_risk=0.05,
        confidence=top_metric.confidence,
        uncertainty=uncertainty,
        policy_checks=checks,
    )

    recommended = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title=f"Targeted {top_family.value} inject",
        scenario_family=top_family,
        recommendation_kind=RecommendationKind.RECOMMENDED_CHANGE,
        training_objective=objective,
        summary=(
            f"Use a bounded {top_family.value} stressor because observable evidence raised "
            f"{top_metric.dimension.value} to {top_metric.score:.2f}."
        ),
        expected_learning_value=recommended_learning_value,
        safety_risk=safety_risk,
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        **recommended_artifacts,
        source_refs=refs,
        classification_marking=context.mission.classification_ceiling,
    )
    fallback = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title="Safer coaching fallback",
        scenario_family=ScenarioFamily.ROLE_AMBIGUITY,
        recommendation_kind=RecommendationKind.SAFER_FALLBACK,
        training_objective="Reduce confusion while preserving learning value through instructor-guided correction.",
        summary="Pause escalation, run a leader confirmation drill, and resume the scenario after the team restates intent.",
        expected_learning_value=0.55,
        safety_risk=fallback_safety_risk,
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        **fallback_artifacts,
        source_refs=refs,
        classification_marking=ClassificationMarking.UNCLASSIFIED,
    )
    hold = ScenarioInjectRecommendation(
        mission_id=context.mission.mission_id,
        title="Hold current state and collect more evidence",
        scenario_family=ScenarioFamily.HOLD_CURRENT_STATE,
        recommendation_kind=RecommendationKind.HOLD_CURRENT_STATE,
        training_objective="Avoid automation bias when evidence confidence is not strong enough for escalation.",
        summary="Keep the current scenario unchanged and collect another observation window before adding friction.",
        expected_learning_value=0.25,
        safety_risk=0.05,
        confidence=top_metric.confidence,
        evidence_bundle=EvidenceBundle(
            observation_ids=observation_ids,
            state_estimate_id=state_estimate.state_estimate_id,
            source_refs=refs,
            uncertainty=uncertainty,
            policy_checks=checks,
        ),
        **hold_artifacts,
        source_refs=refs,
        classification_marking=ClassificationMarking.UNCLASSIFIED,
    )
    return [recommended, fallback, hold]


def capture_lesson(
    request: LessonCaptureRequest,
    approved_inject: ScenarioInjectRecommendation,
) -> LessonCaptureResponse:
    lesson = LessonLearned(
        lesson_id=f"lesson-{request.mission_id}-{uuid4()}",
        mission_id=request.mission_id,
        category=_lesson_category_for_family(approved_inject.scenario_family),
        severity=LessonSeverity.HIGH if approved_inject.safety_risk >= 0.65 else LessonSeverity.MEDIUM,
        observation=request.aar_note,
        recommendation=(
            f"Next rehearsal should account for {approved_inject.scenario_family.value} effects "
            f"observed during approved inject {request.approved_inject_id}."
        ),
        source_event_id=request.approved_inject_id,
        classification_marking=request.classification_marking,
    )
    inject_ref = SourceRef(
        source_system="system3",
        object_type="ScenarioInject",
        object_id=request.approved_inject_id,
        locator=f"memory://system3/ScenarioInject/{request.approved_inject_id}",
        role="lesson_source",
    )
    return LessonCaptureResponse(lesson=lesson, source_refs=dedupe_source_refs([inject_ref, *approved_inject.source_refs]))


def _observations_from_text(
    request: FieldEvidenceInput,
    evidence_id: str,
    source_refs: list[SourceRef],
) -> list[Observation]:
    text = request.evidence_text.lower()
    candidates: list[tuple[ObservationType, tuple[str, ...], str]] = [
        (
            ObservationType.COMMUNICATIONS,
            ("radio", "comms", "communication", "acknowledge", "garbled", "missed call"),
            "Communications discipline is degraded by observable reporting or acknowledgement issues.",
        ),
        (
            ObservationType.NAVIGATION,
            ("wrong grid", "off route", "route deviation", "lost", "navigation", "azimuth"),
            "Navigation evidence indicates route or location uncertainty.",
        ),
        (
            ObservationType.FATIGUE,
            ("fatigue", "tired", "sleep", "slow reaction", "exhausted", "heat burden"),
            "Evidence indicates fatigue load from observable tempo, sleep, or environmental burden.",
        ),
        (
            ObservationType.LEADERSHIP,
            ("delayed decision", "handoff", "brief", "leader", "commander", "unclear tasking"),
            "Leadership process shows delayed decisions, unclear handoffs, or briefing issues.",
        ),
        (
            ObservationType.TEMPO,
            ("late", "behind", "stalled", "delay", "slow", "time"),
            "Mission tempo is slowing based on observable timing cues.",
        ),
        (
            ObservationType.SAFETY,
            ("unsafe", "near miss", "casualty", "heat injury", "injury", "fratricide"),
            "Safety margin is narrowing based on observed risk cues.",
        ),
        (
            ObservationType.WEATHER,
            ("rain", "storm", "cold", "heat", "wind", "visibility", "weather"),
            "Environmental burden is affecting execution conditions.",
        ),
    ]
    observations = [
        Observation(
            mission_id=request.mission_id,
            observation_type=observation_type,
            summary=summary,
            confidence=_confidence_for_keywords(text, keywords),
            source_refs=source_refs,
            classification_marking=request.classification_marking,
        )
        for observation_type, keywords, summary in candidates
        if any(keyword in text for keyword in keywords)
    ]
    if observations:
        return observations
    return [
        Observation(
            observation_id=f"observation-{evidence_id}",
            mission_id=request.mission_id,
            observation_type=ObservationType.TASK_PERFORMANCE,
            summary="Evidence was captured as a task-performance observation without a stronger proxy signal.",
            confidence=0.45,
            source_refs=source_refs,
            classification_marking=request.classification_marking,
        )
    ]


def _confidence_for_keywords(text: str, keywords: tuple[str, ...]) -> float:
    matches = sum(1 for keyword in keywords if keyword in text)
    return round(min(0.9, 0.5 + matches * 0.12), 2)


def _metric_rationale(dimension: StateDimension, score: float, observations: list[Observation]) -> str:
    linked = ", ".join(sorted({observation.observation_type.value for observation in observations}))
    return f"{dimension.value} score {score:.2f} from observable proxies: {linked}."


def _policy_checks(
    context: MissionContextResponse,
    state_estimate: MissionStateEstimate,
    source_refs: list[SourceRef],
    safety_risk: float,
) -> list[PolicyCheck]:
    return [
        PolicyCheck(
            name="evidence_bundle_present",
            passed=bool(source_refs),
            detail="Recommendation has raw evidence and state-estimate source references.",
        ),
        PolicyCheck(
            name="human_approval_required",
            passed=True,
            detail="Recommendation remains Proposed until an explicit approval action is submitted.",
        ),
        PolicyCheck(
            name="safe_stress_envelope",
            passed=safety_risk < 0.78,
            detail=f"Estimated safety risk is {safety_risk:.2f}; approval is blocked at 0.78 or higher.",
        ),
        PolicyCheck(
            name="classification_within_ceiling",
            passed=context.mission.classification_ceiling in {ClassificationMarking.UNCLASSIFIED, ClassificationMarking.CUI},
            detail=f"Mission ceiling is {context.mission.classification_ceiling.value}.",
        ),
        PolicyCheck(
            name="state_estimate_available",
            passed=bool(state_estimate.metrics),
            detail="Latent performance state was estimated from observable proxies.",
        ),
    ]


def _family_for_dimension(dimension: StateDimension) -> ScenarioFamily:
    return {
        StateDimension.COMMUNICATION_DEGRADATION: ScenarioFamily.COMMUNICATIONS_LOSS,
        StateDimension.SITUATIONAL_CONFUSION: ScenarioFamily.MISLEADING_INTELLIGENCE,
        StateDimension.FATIGUE_LOAD: ScenarioFamily.DEGRADED_MOBILITY,
        StateDimension.LEADERSHIP_STRESS: ScenarioFamily.ROLE_AMBIGUITY,
        StateDimension.TEMPO_LOSS: ScenarioFamily.TIME_COMPRESSION,
        StateDimension.SAFETY_MARGIN_RISK: ScenarioFamily.HOLD_CURRENT_STATE,
    }[dimension]


def _objective_for_family(family: ScenarioFamily) -> str:
    return {
        ScenarioFamily.COMMUNICATIONS_LOSS: "Maintain communications discipline under degraded radio conditions.",
        ScenarioFamily.MISLEADING_INTELLIGENCE: "Resolve ambiguous information through confirmation discipline.",
        ScenarioFamily.DEGRADED_MOBILITY: "Sustain command and control while mobility and tempo are degraded.",
        ScenarioFamily.WEATHER_DETERIORATION: "Adapt movement and timing under changing weather burden.",
        ScenarioFamily.TIME_COMPRESSION: "Make deliberate decisions under compressed timing without skipping ROE checks.",
        ScenarioFamily.CASUALTY_FRICTION: "Re-prioritize tasks under casualty friction while preserving safety.",
        ScenarioFamily.ROLE_AMBIGUITY: "Clarify roles and leader handoffs under ambiguity.",
        ScenarioFamily.LOGISTICS_SHORTFALL: "Maintain mission continuity with constrained resources.",
        ScenarioFamily.HOLD_CURRENT_STATE: "Collect more evidence before adding training stress.",
    }[family]


def _lesson_category_for_family(family: ScenarioFamily) -> LessonCategory:
    return {
        ScenarioFamily.COMMUNICATIONS_LOSS: LessonCategory.COMMUNICATIONS,
        ScenarioFamily.MISLEADING_INTELLIGENCE: LessonCategory.INTELLIGENCE,
        ScenarioFamily.DEGRADED_MOBILITY: LessonCategory.MANEUVER,
        ScenarioFamily.WEATHER_DETERIORATION: LessonCategory.MANEUVER,
        ScenarioFamily.TIME_COMPRESSION: LessonCategory.MANEUVER,
        ScenarioFamily.CASUALTY_FRICTION: LessonCategory.MEDICAL,
        ScenarioFamily.ROLE_AMBIGUITY: LessonCategory.COMMUNICATIONS,
        ScenarioFamily.LOGISTICS_SHORTFALL: LessonCategory.LOGISTICS,
        ScenarioFamily.HOLD_CURRENT_STATE: LessonCategory.INTELLIGENCE,
    }[family]


def _score_for(state_estimate: MissionStateEstimate, dimension: StateDimension) -> float:
    metric = next(metric for metric in state_estimate.metrics if metric.dimension == dimension)
    return metric.score


def _replace_or_append(items: list[T], value: T, matches: Callable[[T], bool]) -> None:
    for index, item in enumerate(items):
        if matches(item):
            items[index] = value
            return
    items.append(value)


def _average(values: list[float], default: float) -> float:
    if not values:
        return default
    return sum(values) / len(values)


MISSION_STATE_POSTGRES_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS field_evidence (
        evidence_id text PRIMARY KEY,
        mission_id text NOT NULL,
        observed_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS field_evidence_mission_idx ON field_evidence (mission_id, observed_at)",
    """
    CREATE TABLE IF NOT EXISTS evidence_ingests (
        evidence_id text PRIMARY KEY,
        mission_id text NOT NULL,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS evidence_ingests_mission_idx ON evidence_ingests (mission_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS observations (
        observation_id text PRIMARY KEY,
        evidence_id text NOT NULL,
        mission_id text NOT NULL,
        observation_type text NOT NULL,
        confidence double precision NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS observations_mission_idx ON observations (mission_id, created_at)",
    "CREATE INDEX IF NOT EXISTS observations_evidence_idx ON observations (evidence_id)",
    """
    CREATE TABLE IF NOT EXISTS mission_state_estimates (
        state_estimate_id text PRIMARY KEY,
        evidence_id text,
        mission_id text NOT NULL,
        produced_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS mission_state_estimates_mission_idx ON mission_state_estimates (mission_id, produced_at)",
    """
    CREATE TABLE IF NOT EXISTS scenario_inject_recommendations (
        recommendation_id text PRIMARY KEY,
        evidence_id text,
        mission_id text NOT NULL,
        state text NOT NULL,
        produced_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS scenario_inject_recommendations_mission_idx ON scenario_inject_recommendations (mission_id, produced_at)",
    "CREATE INDEX IF NOT EXISTS scenario_inject_recommendations_evidence_idx ON scenario_inject_recommendations (evidence_id)",
    """
    CREATE TABLE IF NOT EXISTS scenario_injects (
        inject_id text PRIMARY KEY,
        recommendation_id text NOT NULL,
        mission_id text NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS scenario_injects_mission_idx ON scenario_injects (mission_id, created_at)",
    "CREATE INDEX IF NOT EXISTS scenario_injects_recommendation_idx ON scenario_injects (recommendation_id)",
    """
    CREATE TABLE IF NOT EXISTS mission_lessons (
        lesson_id text PRIMARY KEY,
        mission_id text NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS mission_lessons_mission_idx ON mission_lessons (mission_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS team_calibration_signals (
        signal_id text PRIMARY KEY,
        mission_id text NOT NULL,
        team_id text NOT NULL,
        observed_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS team_calibration_signals_mission_idx ON team_calibration_signals (mission_id, observed_at)",
    "CREATE INDEX IF NOT EXISTS team_calibration_signals_team_idx ON team_calibration_signals (team_id, observed_at)",
    """
    CREATE TABLE IF NOT EXISTS team_calibration_snapshots (
        snapshot_id text PRIMARY KEY,
        mission_id text NOT NULL,
        team_id text NOT NULL,
        produced_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS team_calibration_snapshots_mission_idx ON team_calibration_snapshots (mission_id, produced_at)",
    "CREATE INDEX IF NOT EXISTS team_calibration_snapshots_team_idx ON team_calibration_snapshots (team_id, produced_at)",
)


def _dump_source_refs(model: Any) -> str:
    return json.dumps([ref.model_dump(mode="json") for ref in model.source_refs])


def _validate_json_payload(model_type: type[T], payload: Any) -> T:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    if isinstance(payload, str):
        return model_type.model_validate_json(payload)  # type: ignore[attr-defined]
    return model_type.model_validate(payload)  # type: ignore[attr-defined]


def _normalize_limit(limit: int) -> int:
    return max(1, min(limit, 1000))
