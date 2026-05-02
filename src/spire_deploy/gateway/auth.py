from __future__ import annotations

from fastapi import Header, HTTPException, status

from ..config import API_KEY_ENV, load_settings


def require_service_auth(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    try:
        expected_api_key = load_settings().require_api_key()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if x_api_key != expected_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")
