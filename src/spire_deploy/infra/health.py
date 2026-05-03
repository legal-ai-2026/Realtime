from __future__ import annotations

import socket
from collections.abc import Callable
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field

from ..config import InfrastructureSettings
from ..domain.models import System3Model

BackendName = Literal["postgres", "redis", "falkordb"]
TcpConnector = Callable[[str, int, float], None]


class InfrastructureCheck(System3Model):
    backend: BackendName
    configured: bool
    reachable: bool | None = None
    host: str | None = None
    port: int | None = None
    detail: str
    uses_pgvector: bool = False
    metadata: dict[str, str | int | bool] = Field(default_factory=dict)


def infrastructure_health(
    settings: InfrastructureSettings,
    timeout_seconds: float = 1.0,
    connector: TcpConnector | None = None,
) -> list[InfrastructureCheck]:
    tcp_connector = connector or _connect_tcp
    postgres = _endpoint_from_parts_or_url(
        host=settings.postgres_host,
        port=settings.postgres_port,
        url=settings.database_url or settings.pgvector_connection_string,
        default_port=5432,
    )
    redis = _endpoint_from_parts_or_url(
        host=settings.redis_host,
        port=settings.redis_port,
        url=settings.redis_url,
        default_port=6379,
    )
    falkordb = _endpoint_from_parts_or_url(
        host=settings.falkordb_host,
        port=settings.falkordb_port,
        url=settings.falkordb_url,
        default_port=6379,
    )

    return [
        _check_backend(
            "postgres",
            postgres,
            timeout_seconds,
            tcp_connector,
            uses_pgvector=settings.pgvector_enabled or bool(settings.pgvector_connection_string),
            metadata={"database": settings.postgres_db or _path_database(settings.database_url)},
        ),
        _check_backend("redis", redis, timeout_seconds, tcp_connector),
        _check_backend("falkordb", falkordb, timeout_seconds, tcp_connector),
    ]


def _check_backend(
    backend: BackendName,
    endpoint: tuple[str, int] | None,
    timeout_seconds: float,
    connector: TcpConnector,
    uses_pgvector: bool = False,
    metadata: dict[str, str | int | bool | None] | None = None,
) -> InfrastructureCheck:
    clean_metadata = {key: value for key, value in (metadata or {}).items() if value is not None}
    if endpoint is None:
        return InfrastructureCheck(
            backend=backend,
            configured=False,
            detail="not configured",
            uses_pgvector=uses_pgvector,
            metadata=clean_metadata,
        )
    host, port = endpoint
    try:
        connector(host, port, timeout_seconds)
    except OSError as exc:
        return InfrastructureCheck(
            backend=backend,
            configured=True,
            reachable=False,
            host=host,
            port=port,
            detail=exc.__class__.__name__,
            uses_pgvector=uses_pgvector,
            metadata=clean_metadata,
        )
    return InfrastructureCheck(
        backend=backend,
        configured=True,
        reachable=True,
        host=host,
        port=port,
        detail="reachable",
        uses_pgvector=uses_pgvector,
        metadata=clean_metadata,
    )


def _endpoint_from_parts_or_url(
    host: str | None,
    port: int | None,
    url: str | None,
    default_port: int,
) -> tuple[str, int] | None:
    if host:
        return host, port or default_port
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.hostname is None:
        return None
    return parsed.hostname, parsed.port or default_port


def _path_database(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlparse(url)
    return parsed.path.removeprefix("/") or None


def _connect_tcp(host: str, port: int, timeout_seconds: float) -> None:
    with socket.create_connection((host, port), timeout=timeout_seconds):
        return None
