from __future__ import annotations

from spire_deploy.agents import (
    CachedPlanningRunStore,
    COAApprovalEvent,
    InMemoryPlanningRunStore,
    PlanningState,
    PlanningUpdateEvent,
    PostgresPlanningRunStore,
    RedisPlanningRunStore,
    build_planning_run_store,
)
from spire_deploy.domain.models import COAApprovalDecision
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


def test_in_memory_planning_run_store_records_approval_and_update_events() -> None:
    store = InMemoryPlanningRunStore()
    approval = COAApprovalEvent(
        run_id="planning-run-1",
        coa_id="coa-1",
        reviewed_by="commander.id",
        decision=COAApprovalDecision.APPROVE,
        justification="approved after review",
    )
    update = PlanningUpdateEvent(
        actor_id="commander.id",
        object_type="COA",
        object_id="coa-1",
        operation="Approve",
        reason="approved after review",
    )

    store.append_approval_event(approval)
    store.append_update_event(update)

    assert store.list_approval_events(run_id="planning-run-1") == [approval]
    assert store.list_update_events(object_type="COA", object_id="coa-1") == [update]
    assert store.list_approval_events(run_id="planning-run-missing") == []


def test_redis_planning_run_store_round_trips_json_payload() -> None:
    client = FakeRedis()
    store = RedisPlanningRunStore(client, ttl_seconds=60)
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")

    saved = store.save(state)
    fetched = store.get(state.run_id)

    assert saved == state
    assert fetched == state
    assert client.expirations == {f"system3:planning-run:{state.run_id}": 60}


def test_postgres_planning_run_store_persists_run_and_ledgers() -> None:
    connection = FakePostgresConnection()
    store = PostgresPlanningRunStore(lambda: connection)
    state = PlanningState(mission_id="mission-compound-iron", requested_by="system3.operator")
    approval = COAApprovalEvent(
        run_id=state.run_id,
        coa_id="coa-1",
        reviewed_by="commander.id",
        decision=COAApprovalDecision.APPROVE,
        justification="approved after review",
    )
    update = PlanningUpdateEvent(
        actor_id="commander.id",
        object_type="COA",
        object_id="coa-1",
        operation="Approve",
        reason="approved after review",
    )

    saved = store.save(state)
    store.append_approval_event(approval)
    store.append_update_event(update)

    assert saved == state
    assert store.get(state.run_id) == state
    assert store.list_approval_events(run_id=state.run_id) == [approval]
    assert store.list_update_events(object_type="COA", object_id="coa-1") == [update]
    assert any("create table if not exists planning_runs" in statement for statement in connection.statements)


def test_build_planning_run_store_uses_memory_without_redis_url() -> None:
    store = build_planning_run_store(load_settings({}))

    assert isinstance(store, InMemoryPlanningRunStore)


def test_build_planning_run_store_uses_postgres_as_primary_with_redis_cache(monkeypatch) -> None:
    postgres = InMemoryPlanningRunStore()
    redis = InMemoryPlanningRunStore()
    monkeypatch.setattr(PostgresPlanningRunStore, "from_url", classmethod(lambda cls, url: postgres))
    monkeypatch.setattr(RedisPlanningRunStore, "from_url", classmethod(lambda cls, url: redis))

    store = build_planning_run_store(
        load_settings(
            {
                "DATABASE_URL": "postgresql://system3:pass@postgres:5432/system3",
                "REDIS_URL": "redis://:pass@redis:6379/0",
            }
        )
    )

    assert isinstance(store, CachedPlanningRunStore)
    assert store.primary is postgres
    assert store.cache is redis


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int | None] = {}
        self.lists: dict[str, list[str]] = {}

    def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.values[key] = value
        self.expirations[key] = ex

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def rpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).append(value)

    def expire(self, key: str, ttl: int) -> None:
        self.expirations[key] = ttl

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        values = self.lists.get(key, [])
        return values[start : end + 1]


class FakePostgresConnection:
    def __init__(self) -> None:
        self.runs: dict[str, str] = {}
        self.agent_outputs: dict[str, str] = {}
        self.coas: dict[tuple[str, str], str] = {}
        self.scenarios: dict[tuple[str, str], str] = {}
        self.approvals: dict[str, dict[str, str]] = {}
        self.updates: dict[str, dict[str, str]] = {}
        self.statements: list[str] = []

    def __enter__(self) -> "FakePostgresConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def cursor(self) -> "FakePostgresCursor":
        return FakePostgresCursor(self)


class FakePostgresCursor:
    def __init__(self, connection: FakePostgresConnection) -> None:
        self.connection = connection
        self.rows: list[tuple[str]] = []

    def execute(self, sql: str, params: tuple | None = None) -> None:
        normalized = " ".join(sql.lower().split())
        self.connection.statements.append(normalized)
        params = params or ()

        if normalized.startswith("create table") or normalized.startswith("create index"):
            self.rows = []
        elif "insert into planning_runs" in normalized:
            self.connection.runs[params[0]] = params[5]
            self.rows = []
        elif "insert into agent_outputs" in normalized:
            self.connection.agent_outputs[params[0]] = params[6]
            self.rows = []
        elif "insert into coas" in normalized:
            self.connection.coas[(params[0], params[1])] = params[6]
            self.rows = []
        elif "insert into rehearsal_scenarios" in normalized:
            self.connection.scenarios[(params[0], params[1])] = params[4]
            self.rows = []
        elif "insert into coa_approval_events" in normalized:
            self.connection.approvals.setdefault(
                params[0],
                {"run_id": params[1], "payload": params[7]},
            )
            self.rows = []
        elif "insert into app_update_events" in normalized:
            self.connection.updates.setdefault(
                params[0],
                {
                    "object_type": params[1],
                    "object_id": params[2],
                    "payload": params[7],
                },
            )
            self.rows = []
        elif normalized.startswith("select payload from planning_runs"):
            payload = self.connection.runs.get(params[0])
            self.rows = [] if payload is None else [(payload,)]
        elif normalized.startswith("select payload from coa_approval_events"):
            run_id = params[0] if "where run_id = %s" in normalized else None
            limit = params[-1]
            rows = [
                event["payload"]
                for event in self.connection.approvals.values()
                if run_id is None or event["run_id"] == run_id
            ]
            self.rows = [(payload,) for payload in rows[:limit]]
        elif normalized.startswith("select payload from app_update_events"):
            param_index = 0
            object_type = None
            object_id = None
            if "object_type = %s" in normalized:
                object_type = params[param_index]
                param_index += 1
            if "object_id = %s" in normalized:
                object_id = params[param_index]
            limit = params[-1]
            rows = [
                event["payload"]
                for event in self.connection.updates.values()
                if (object_type is None or event["object_type"] == object_type)
                and (object_id is None or event["object_id"] == object_id)
            ]
            self.rows = [(payload,) for payload in rows[:limit]]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchone(self) -> tuple[str] | None:
        return self.rows[0] if self.rows else None

    def fetchall(self) -> list[tuple[str]]:
        return self.rows
