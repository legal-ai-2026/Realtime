from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

API_KEY_ENV = "SYSTEM3_API_KEY"
OPENAI_API_KEY_ENV = "OPENAI_API_KEY"
OPENAI_MODEL_ENV = "OPENAI_MODEL"
OPENAI_BASE_URL_ENV = "OPENAI_BASE_URL"
FOUNDRY_URL_ENV = "FOUNDRY_URL"
FOUNDRY_OSDK_MODULE_ENV = "FOUNDRY_OSDK_MODULE"
FOUNDRY_CLIENT_ID_ENV = "FOUNDRY_CLIENT_ID"
FOUNDRY_CLIENT_SECRET_ENV = "FOUNDRY_CLIENT_SECRET"
FOUNDRY_TOKEN_ENV = "FOUNDRY_TOKEN"
FOUNDRY_WRITE_MODE_ENV = "FOUNDRY_WRITE_MODE"
DATABASE_URL_ENV = "DATABASE_URL"
PGVECTOR_CONNECTION_STRING_ENV = "PGVECTOR_CONNECTION_STRING"
REDIS_URL_ENV = "REDIS_URL"
FALKORDB_URL_ENV = "FALKORDB_URL"
FALKORDB_BROWSER_URL_ENV = "FALKORDB_BROWSER_URL"
PGVECTOR_ENABLED_ENV = "PGVECTOR_ENABLED"

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}
FOUNDRY_WRITE_MODES = {"disabled", "best_effort", "required"}


@dataclass(frozen=True)
class InfrastructureSettings:
    system3_api_key: str | None = field(default=None, repr=False)
    openai_api_key: str | None = field(default=None, repr=False)
    openai_model: str = "gpt-5.4-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    foundry_url: str | None = None
    foundry_osdk_module: str | None = None
    foundry_client_id: str | None = field(default=None, repr=False)
    foundry_client_secret: str | None = field(default=None, repr=False)
    foundry_token: str | None = field(default=None, repr=False)
    foundry_write_mode: str = "disabled"
    database_url: str | None = None
    pgvector_connection_string: str | None = None
    redis_url: str | None = None
    falkordb_url: str | None = None
    falkordb_browser_url: str | None = None
    pgvector_enabled: bool = False
    postgres_host: str | None = None
    postgres_port: int | None = None
    postgres_db: str | None = None
    postgres_user: str | None = None
    postgres_password: str | None = field(default=None, repr=False)
    redis_host: str | None = None
    redis_port: int | None = None
    redis_password: str | None = field(default=None, repr=False)
    falkordb_host: str | None = None
    falkordb_port: int | None = None
    falkordb_password: str | None = field(default=None, repr=False)

    @property
    def configured_backends(self) -> set[str]:
        backends: set[str] = set()
        if self.database_url:
            backends.add("postgres")
        if self.redis_url:
            backends.add("redis")
        if self.falkordb_url:
            backends.add("falkordb")
        if self.pgvector_enabled or self.pgvector_connection_string:
            backends.add("pgvector")
        if self.foundry_url and self.foundry_osdk_module:
            backends.add("foundry")
        return backends

    def require_api_key(self) -> str:
        if not self.system3_api_key:
            raise RuntimeError(f"{API_KEY_ENV} is not configured")
        return self.system3_api_key

    def redacted_summary(self) -> dict[str, str | int | bool | None]:
        return {
            "database_url": _redact_url(self.database_url),
            "openai_configured": bool(self.openai_api_key),
            "openai_model": self.openai_model,
            "openai_base_url": _redact_url(self.openai_base_url),
            "foundry_url": _redact_url(self.foundry_url),
            "foundry_osdk_module": self.foundry_osdk_module,
            "foundry_client_configured": bool(self.foundry_client_id and self.foundry_client_secret),
            "foundry_token_configured": bool(self.foundry_token),
            "foundry_write_mode": self.foundry_write_mode,
            "pgvector_connection_string": _redact_url(self.pgvector_connection_string),
            "redis_url": _redact_url(self.redis_url),
            "falkordb_url": _redact_url(self.falkordb_url),
            "falkordb_browser_url": self.falkordb_browser_url,
            "pgvector_enabled": self.pgvector_enabled,
            "postgres_host": self.postgres_host,
            "postgres_port": self.postgres_port,
            "postgres_db": self.postgres_db,
            "postgres_user": self.postgres_user,
            "redis_host": self.redis_host,
            "redis_port": self.redis_port,
            "falkordb_host": self.falkordb_host,
            "falkordb_port": self.falkordb_port,
        }


def load_settings(environ: dict[str, str] | None = None) -> InfrastructureSettings:
    env = environ if environ is not None else os.environ
    database_url = _optional_env(env, DATABASE_URL_ENV)
    pgvector_connection_string = _optional_env(env, PGVECTOR_CONNECTION_STRING_ENV)
    redis_url = _optional_env(env, REDIS_URL_ENV)
    falkordb_url = _optional_env(env, FALKORDB_URL_ENV)
    falkordb_browser_url = _optional_env(env, FALKORDB_BROWSER_URL_ENV)
    openai_base_url = _optional_env(env, OPENAI_BASE_URL_ENV) or "https://api.openai.com/v1"
    foundry_url = _optional_env(env, FOUNDRY_URL_ENV)
    foundry_write_mode = (_optional_env(env, FOUNDRY_WRITE_MODE_ENV) or "disabled").lower()

    _validate_url(DATABASE_URL_ENV, database_url, {"postgres", "postgresql"})
    _validate_url(PGVECTOR_CONNECTION_STRING_ENV, pgvector_connection_string, {"postgresql+psycopg"})
    _validate_url(REDIS_URL_ENV, redis_url, {"redis", "rediss"})
    _validate_url(FALKORDB_URL_ENV, falkordb_url, {"redis", "rediss"})
    _validate_url(FALKORDB_BROWSER_URL_ENV, falkordb_browser_url, {"http", "https"})
    _validate_url(OPENAI_BASE_URL_ENV, openai_base_url, {"http", "https"})
    _validate_url(FOUNDRY_URL_ENV, foundry_url, {"http", "https"})
    if foundry_write_mode not in FOUNDRY_WRITE_MODES:
        allowed = ", ".join(sorted(FOUNDRY_WRITE_MODES))
        raise ValueError(f"{FOUNDRY_WRITE_MODE_ENV} must be one of: {allowed}")
    pgvector_enabled = _bool_env(
        env,
        PGVECTOR_ENABLED_ENV,
        default=bool(pgvector_connection_string),
    )

    return InfrastructureSettings(
        system3_api_key=_optional_env(env, API_KEY_ENV),
        openai_api_key=_optional_env(env, OPENAI_API_KEY_ENV),
        openai_model=_optional_env(env, OPENAI_MODEL_ENV) or "gpt-5.4-mini",
        openai_base_url=openai_base_url.rstrip("/"),
        foundry_url=None if foundry_url is None else foundry_url.rstrip("/"),
        foundry_osdk_module=_optional_env(env, FOUNDRY_OSDK_MODULE_ENV),
        foundry_client_id=_optional_env(env, FOUNDRY_CLIENT_ID_ENV),
        foundry_client_secret=_optional_env(env, FOUNDRY_CLIENT_SECRET_ENV),
        foundry_token=_optional_env(env, FOUNDRY_TOKEN_ENV),
        foundry_write_mode=foundry_write_mode,
        database_url=database_url,
        pgvector_connection_string=pgvector_connection_string,
        redis_url=redis_url,
        falkordb_url=falkordb_url,
        falkordb_browser_url=falkordb_browser_url,
        pgvector_enabled=pgvector_enabled,
        postgres_host=_optional_env(env, "POSTGRES_HOST"),
        postgres_port=_optional_int_env(env, "POSTGRES_PORT"),
        postgres_db=_optional_env(env, "POSTGRES_DB"),
        postgres_user=_optional_env(env, "POSTGRES_USER"),
        postgres_password=_optional_env(env, "POSTGRES_PASSWORD"),
        redis_host=_optional_env(env, "REDIS_HOST"),
        redis_port=_optional_int_env(env, "REDIS_PORT"),
        redis_password=_optional_env(env, "REDIS_PASSWORD"),
        falkordb_host=_optional_env(env, "FALKORDB_HOST"),
        falkordb_port=_optional_int_env(env, "FALKORDB_PORT"),
        falkordb_password=_optional_env(env, "FALKORDB_PASSWORD"),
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


def _optional_int_env(env: dict[str, str], name: str) -> int | None:
    value = _optional_env(env, name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _validate_url(name: str, value: str | None, allowed_schemes: set[str]) -> None:
    if value is None:
        return
    parsed = urlparse(value)
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        allowed = ", ".join(sorted(allowed_schemes))
        raise ValueError(f"{name} must be a URL with one of these schemes: {allowed}")


def _redact_url(value: str | None) -> str | None:
    if value is None:
        return None
    parsed = urlparse(value)
    if parsed.password is None:
        return value
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port is not None else ""
    username = f"{parsed.username}:***@" if parsed.username else "***@"
    return parsed._replace(netloc=f"{username}{host}{port}").geturl()
