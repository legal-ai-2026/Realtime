from __future__ import annotations

import json
from typing import Any, Callable, TypeVar

from ..config import InfrastructureSettings
from .contracts import COAApprovalEvent, PlanningState, PlanningUpdateEvent

T = TypeVar("T")
ConnectionFactory = Callable[[], Any]


class PlanningRunStore:
    def save(self, state: PlanningState) -> PlanningState:
        raise NotImplementedError

    def get(self, run_id: str) -> PlanningState | None:
        raise NotImplementedError

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        raise NotImplementedError

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        raise NotImplementedError

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        raise NotImplementedError

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        raise NotImplementedError


class InMemoryPlanningRunStore(PlanningRunStore):
    def __init__(self) -> None:
        self._runs: dict[str, PlanningState] = {}
        self._approval_events: list[COAApprovalEvent] = []
        self._update_events: list[PlanningUpdateEvent] = []

    def save(self, state: PlanningState) -> PlanningState:
        stored = state.model_copy(deep=True)
        self._runs[stored.run_id] = stored
        return stored.model_copy(deep=True)

    def get(self, run_id: str) -> PlanningState | None:
        state = self._runs.get(run_id)
        if state is None:
            return None
        return state.model_copy(deep=True)

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        if not any(item.event_id == event.event_id for item in self._approval_events):
            self._approval_events.append(event.model_copy(deep=True))

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        events = self._approval_events
        if run_id is not None:
            events = [event for event in events if event.run_id == run_id]
        return [event.model_copy(deep=True) for event in sorted(events, key=lambda item: item.occurred_at)[:limit]]

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        if not any(item.update_id == event.update_id for item in self._update_events):
            self._update_events.append(event.model_copy(deep=True))

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        events = self._update_events
        if object_type is not None:
            events = [event for event in events if event.object_type == object_type]
        if object_id is not None:
            events = [event for event in events if event.object_id == object_id]
        return [event.model_copy(deep=True) for event in sorted(events, key=lambda item: item.occurred_at)[:limit]]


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

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        self._append_event(self._event_key("approval", event.run_id, event.event_id), event.model_dump_json())

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        if run_id is None:
            return []
        return [
            COAApprovalEvent.model_validate_json(payload)
            for payload in self._list_events(self._event_index_key("approval", run_id), limit)
        ]

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        self._append_event(self._event_key("update", event.object_id, event.update_id), event.model_dump_json())

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        if object_id is None:
            return []
        events = [
            PlanningUpdateEvent.model_validate_json(payload)
            for payload in self._list_events(self._event_index_key("update", object_id), limit)
        ]
        if object_type is not None:
            events = [event for event in events if event.object_type == object_type]
        return events

    def _key(self, run_id: str) -> str:
        return f"{self.key_prefix}:{run_id}"

    def _event_key(self, event_type: str, partition_id: str, event_id: str) -> str:
        return f"{self.key_prefix}:{event_type}:{partition_id}:{event_id}"

    def _event_index_key(self, event_type: str, partition_id: str) -> str:
        return f"{self.key_prefix}:{event_type}:{partition_id}:index"

    def _append_event(self, key: str, payload: str) -> None:
        self.client.set(key, payload, ex=self.ttl_seconds)
        index_key = ":".join(key.split(":")[:-1] + ["index"])
        if hasattr(self.client, "rpush"):
            self.client.rpush(index_key, key)
            if hasattr(self.client, "expire"):
                self.client.expire(index_key, self.ttl_seconds)

    def _list_events(self, index_key: str, limit: int) -> list[str]:
        if not hasattr(self.client, "lrange"):
            return []
        keys = self.client.lrange(index_key, 0, max(limit - 1, 0))
        payloads: list[str] = []
        for key in keys:
            payload = self.client.get(key)
            if payload is None:
                continue
            if isinstance(payload, bytes):
                payload = payload.decode("utf-8")
            payloads.append(payload)
        return payloads


class PostgresPlanningRunStore(PlanningRunStore):
    def __init__(self, connection_factory: ConnectionFactory) -> None:
        self.connection_factory = connection_factory
        self._schema_ready = False

    @classmethod
    def from_url(cls, database_url: str, connect_timeout_seconds: float = 2.0) -> "PostgresPlanningRunStore":
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("psycopg package is required when DATABASE_URL is configured") from exc

        return cls(lambda: psycopg.connect(database_url, connect_timeout=connect_timeout_seconds))

    def save(self, state: PlanningState) -> PlanningState:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            source_refs = [ref.model_dump(mode="json") for ref in state.collect_source_refs()]
            cursor.execute(
                """
                INSERT INTO planning_runs (
                    run_id,
                    mission_id,
                    requested_by,
                    produced_at,
                    source_refs,
                    payload
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (run_id) DO UPDATE SET
                    mission_id = EXCLUDED.mission_id,
                    requested_by = EXCLUDED.requested_by,
                    produced_at = EXCLUDED.produced_at,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload,
                    updated_at = now()
                """,
                (
                    state.run_id,
                    state.mission_id,
                    state.requested_by,
                    state.produced_at,
                    json.dumps(source_refs),
                    state.model_dump_json(),
                ),
            )
            self._upsert_agent_outputs(cursor, state)
            self._upsert_coas(cursor, state)
            self._upsert_rehearsal_scenarios(cursor, state)
        return state.model_copy(deep=True)

    def get(self, run_id: str) -> PlanningState | None:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute("SELECT payload FROM planning_runs WHERE run_id = %s", (run_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        return _validate_json_payload(PlanningState, row[0])

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO coa_approval_events (
                    event_id,
                    run_id,
                    coa_id,
                    reviewed_by,
                    decision,
                    occurred_at,
                    source_refs,
                    payload
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (event_id) DO NOTHING
                """,
                (
                    event.event_id,
                    event.run_id,
                    event.coa_id,
                    event.reviewed_by,
                    event.decision.value,
                    event.occurred_at,
                    _dump_source_refs(event),
                    event.model_dump_json(),
                ),
            )

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        self._ensure_schema()
        query = "SELECT payload FROM coa_approval_events"
        params: list[Any] = []
        if run_id is not None:
            query += " WHERE run_id = %s"
            params.append(run_id)
        query += " ORDER BY occurred_at ASC LIMIT %s"
        params.append(_normalize_limit(limit))
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()
        return [_validate_json_payload(COAApprovalEvent, row[0]) for row in rows]

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        self._ensure_schema()
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO app_update_events (
                    update_id,
                    object_type,
                    object_id,
                    actor_id,
                    operation,
                    occurred_at,
                    source_refs,
                    payload
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (update_id) DO NOTHING
                """,
                (
                    event.update_id,
                    event.object_type,
                    event.object_id,
                    event.actor_id,
                    event.operation,
                    event.occurred_at,
                    _dump_source_refs(event),
                    event.model_dump_json(),
                ),
            )

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        self._ensure_schema()
        query = "SELECT payload FROM app_update_events"
        where: list[str] = []
        params: list[Any] = []
        if object_type is not None:
            where.append("object_type = %s")
            params.append(object_type)
        if object_id is not None:
            where.append("object_id = %s")
            params.append(object_id)
        if where:
            query += " WHERE " + " AND ".join(where)
        query += " ORDER BY occurred_at ASC LIMIT %s"
        params.append(_normalize_limit(limit))
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()
        return [_validate_json_payload(PlanningUpdateEvent, row[0]) for row in rows]

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self.connection_factory() as connection:
            cursor = connection.cursor()
            for statement in POSTGRES_SCHEMA:
                cursor.execute(statement)
        self._schema_ready = True

    def _upsert_agent_outputs(self, cursor: Any, state: PlanningState) -> None:
        for step_index, result in enumerate(state.trace, start=1):
            output_id = f"{state.run_id}:{step_index}:{result.agent_name.value}"
            cursor.execute(
                """
                INSERT INTO agent_outputs (
                    output_id,
                    run_id,
                    step_index,
                    agent_name,
                    status,
                    source_refs,
                    payload,
                    produced_at
                )
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                ON CONFLICT (output_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload,
                    produced_at = EXCLUDED.produced_at
                """,
                (
                    output_id,
                    state.run_id,
                    step_index,
                    result.agent_name.value,
                    result.status.value,
                    _dump_source_refs(result),
                    result.model_dump_json(),
                    state.produced_at,
                ),
            )

    def _upsert_coas(self, cursor: Any, state: PlanningState) -> None:
        for coa in state.coas:
            cursor.execute(
                """
                INSERT INTO coas (
                    run_id,
                    coa_id,
                    mission_id,
                    state,
                    roe_status,
                    source_refs,
                    payload
                )
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (run_id, coa_id) DO UPDATE SET
                    state = EXCLUDED.state,
                    roe_status = EXCLUDED.roe_status,
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload,
                    updated_at = now()
                """,
                (
                    state.run_id,
                    coa.coa_id,
                    coa.mission_id,
                    coa.state.value,
                    coa.roe_status.value,
                    _dump_source_refs(coa),
                    coa.model_dump_json(),
                ),
            )

    def _upsert_rehearsal_scenarios(self, cursor: Any, state: PlanningState) -> None:
        for scenario in state.rehearsal_scenarios:
            cursor.execute(
                """
                INSERT INTO rehearsal_scenarios (
                    run_id,
                    scenario_id,
                    mission_id,
                    source_refs,
                    payload
                )
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (run_id, scenario_id) DO UPDATE SET
                    source_refs = EXCLUDED.source_refs,
                    payload = EXCLUDED.payload,
                    updated_at = now()
                """,
                (
                    state.run_id,
                    scenario.scenario_id,
                    scenario.mission_id,
                    _dump_source_refs(scenario),
                    scenario.model_dump_json(),
                ),
            )


class CachedPlanningRunStore(PlanningRunStore):
    def __init__(self, primary: PlanningRunStore, cache: PlanningRunStore) -> None:
        self.primary = primary
        self.cache = cache

    def save(self, state: PlanningState) -> PlanningState:
        saved = self.primary.save(state)
        self._best_effort_cache(lambda: self.cache.save(saved))
        return saved

    def get(self, run_id: str) -> PlanningState | None:
        cached = self._best_effort_cache(lambda: self.cache.get(run_id))
        if cached is not None:
            return cached
        state = self.primary.get(run_id)
        if state is not None:
            self._best_effort_cache(lambda: self.cache.save(state))
        return state

    def append_approval_event(self, event: COAApprovalEvent) -> None:
        self.primary.append_approval_event(event)
        self._best_effort_cache(lambda: self.cache.append_approval_event(event))

    def list_approval_events(self, run_id: str | None = None, limit: int = 100) -> list[COAApprovalEvent]:
        return self.primary.list_approval_events(run_id=run_id, limit=limit)

    def append_update_event(self, event: PlanningUpdateEvent) -> None:
        self.primary.append_update_event(event)
        self._best_effort_cache(lambda: self.cache.append_update_event(event))

    def list_update_events(
        self,
        object_type: str | None = None,
        object_id: str | None = None,
        limit: int = 100,
    ) -> list[PlanningUpdateEvent]:
        return self.primary.list_update_events(object_type=object_type, object_id=object_id, limit=limit)

    def _best_effort_cache(self, action: Callable[[], T]) -> T | None:
        try:
            return action()
        except Exception:
            return None


def build_planning_run_store(settings: InfrastructureSettings) -> PlanningRunStore:
    if settings.database_url:
        postgres_store = PostgresPlanningRunStore.from_url(settings.database_url)
        if settings.redis_url:
            return CachedPlanningRunStore(postgres_store, RedisPlanningRunStore.from_url(settings.redis_url))
        return postgres_store
    if settings.redis_url:
        return RedisPlanningRunStore.from_url(settings.redis_url)
    return InMemoryPlanningRunStore()


POSTGRES_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS planning_runs (
        run_id text PRIMARY KEY,
        mission_id text NOT NULL,
        requested_by text NOT NULL,
        produced_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS planning_runs_mission_idx ON planning_runs (mission_id)",
    """
    CREATE TABLE IF NOT EXISTS agent_outputs (
        output_id text PRIMARY KEY,
        run_id text NOT NULL REFERENCES planning_runs(run_id) ON DELETE CASCADE,
        step_index integer NOT NULL,
        agent_name text NOT NULL,
        status text NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        produced_at timestamptz NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS agent_outputs_run_idx ON agent_outputs (run_id, step_index)",
    """
    CREATE TABLE IF NOT EXISTS coas (
        run_id text NOT NULL REFERENCES planning_runs(run_id) ON DELETE CASCADE,
        coa_id text NOT NULL,
        mission_id text NOT NULL,
        state text NOT NULL,
        roe_status text NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, coa_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS coas_mission_idx ON coas (mission_id)",
    """
    CREATE TABLE IF NOT EXISTS rehearsal_scenarios (
        run_id text NOT NULL REFERENCES planning_runs(run_id) ON DELETE CASCADE,
        scenario_id text NOT NULL,
        mission_id text NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (run_id, scenario_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS rehearsal_scenarios_mission_idx ON rehearsal_scenarios (mission_id)",
    """
    CREATE TABLE IF NOT EXISTS coa_approval_events (
        event_id text PRIMARY KEY,
        run_id text NOT NULL,
        coa_id text NOT NULL,
        reviewed_by text NOT NULL,
        decision text NOT NULL,
        occurred_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS coa_approval_events_run_idx ON coa_approval_events (run_id, occurred_at)",
    """
    CREATE TABLE IF NOT EXISTS app_update_events (
        update_id text PRIMARY KEY,
        object_type text NOT NULL,
        object_id text NOT NULL,
        actor_id text NOT NULL,
        operation text NOT NULL,
        occurred_at timestamptz NOT NULL,
        source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS app_update_events_object_idx ON app_update_events (object_type, object_id, occurred_at)",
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
