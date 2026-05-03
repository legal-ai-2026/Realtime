from __future__ import annotations

import socket

from spire_deploy.config import load_settings
from spire_deploy.infra import infrastructure_health


def test_infrastructure_health_reports_unconfigured_backends() -> None:
    checks = infrastructure_health(load_settings({}), connector=lambda host, port, timeout: None)

    assert {check.backend for check in checks} == {"postgres", "redis", "falkordb"}
    assert all(check.configured is False for check in checks)
    assert all(check.reachable is None for check in checks)


def test_infrastructure_health_uses_component_hosts_without_leaking_passwords() -> None:
    seen: list[tuple[str, int]] = []

    def connector(host: str, port: int, timeout: float) -> None:
        seen.append((host, port))

    settings = load_settings(
        {
            "DATABASE_URL": "postgresql://graphmem:secret@postgres-url:5432/graphmem",
            "PGVECTOR_CONNECTION_STRING": "postgresql+psycopg://graphmem:secret@postgres-url:5432/graphmem",
            "REDIS_URL": "redis://:secret@redis-url:6379/0",
            "FALKORDB_URL": "redis://:secret@falkordb-url:6379",
            "POSTGRES_HOST": "192.168.0.251",
            "POSTGRES_PORT": "5432",
            "POSTGRES_DB": "graphmem",
            "REDIS_HOST": "192.168.0.250",
            "FALKORDB_HOST": "192.168.0.245",
        }
    )

    checks = infrastructure_health(settings, connector=connector)

    assert seen == [
        ("192.168.0.251", 5432),
        ("192.168.0.250", 6379),
        ("192.168.0.245", 6379),
    ]
    assert all(check.reachable is True for check in checks)
    assert checks[0].uses_pgvector is True
    assert checks[0].metadata == {"database": "graphmem"}
    encoded = [check.model_dump(mode="json", by_alias=True) for check in checks]
    assert "secret" not in str(encoded)


def test_infrastructure_health_reports_connection_failures() -> None:
    def connector(host: str, port: int, timeout: float) -> None:
        raise TimeoutError("timed out")

    settings = load_settings({"REDIS_URL": "redis://:secret@redis:6379/0"})

    checks = infrastructure_health(settings, connector=connector)

    redis = next(check for check in checks if check.backend == "redis")
    assert redis.configured is True
    assert redis.reachable is False
    assert redis.detail in {"TimeoutError", socket.timeout.__name__}
