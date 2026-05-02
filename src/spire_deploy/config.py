from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse

API_KEY_ENV = "SYSTEM3_API_KEY"
DATABASE_URL_ENV = "DATABASE_URL"
REDIS_URL_ENV = "REDIS_URL"
FALKORDB_URL_ENV = "FALKORDB_URL"
PGVECTOR_ENABLED_ENV = "PGVECTOR_ENABLED"

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class InfrastructureSettings:
    system3_api_key: str | None = None
    database_url: str | None = None
    redis_url: str | None = None
    falkordb_url: str | None = None
    pgvector_enabled: bool = False

    @property
    def configured_backends(self) -> set[str]:
        backends: set[str] = set()
        if self.database_url:
            backends.add("postgres")
        if self.redis_url:
            backends.add("redis")
        if self.falkordb_url:
            backends.add("falkordb")
        if self.pgvector_enabled:
            backends.add("pgvector")
        return backends

    def require_api_key(self) -> str:
        if not self.system3_api_key:
            raise RuntimeError(f"{API_KEY_ENV} is not configured")
        return self.system3_api_key


def load_settings(environ: dict[str, str] | None = None) -> InfrastructureSettings:
    env = environ if environ is not None else os.environ
    database_url = _optional_env(env, DATABASE_URL_ENV)
    redis_url = _optional_env(env, REDIS_URL_ENV)
    falkordb_url = _optional_env(env, FALKORDB_URL_ENV)

    _validate_url(DATABASE_URL_ENV, database_url, {"postgres", "postgresql"})
    _validate_url(REDIS_URL_ENV, redis_url, {"redis", "rediss"})
    _validate_url(FALKORDB_URL_ENV, falkordb_url, {"redis", "rediss"})

    return InfrastructureSettings(
        system3_api_key=_optional_env(env, API_KEY_ENV),
        database_url=database_url,
        redis_url=redis_url,
        falkordb_url=falkordb_url,
        pgvector_enabled=_bool_env(env, PGVECTOR_ENABLED_ENV, default=False),
    )


def _optional_env(env: dict[str, str], name: str) -> str | None:
    value = env.get(name)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _bool_env(env: dict[str, str], name: str, default: bool) -> bool:
    value = _optional_env(env, name)
    if value is None:
        return default
    normalized = value.lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    raise ValueError(f"{name} must be one of {sorted(TRUE_VALUES | FALSE_VALUES)}")


def _validate_url(name: str, value: str | None, allowed_schemes: set[str]) -> None:
    if value is None:
        return
    parsed = urlparse(value)
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        allowed = ", ".join(sorted(allowed_schemes))
        raise ValueError(f"{name} must be a URL with one of these schemes: {allowed}")
