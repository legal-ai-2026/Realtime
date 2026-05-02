from __future__ import annotations

import os

from fastapi import Header, HTTPException, status

API_KEY_ENV = "SYSTEM3_API_KEY"


def require_service_auth(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    expected_api_key = os.getenv(API_KEY_ENV)
    if not expected_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"{API_KEY_ENV} is not configured",
        )
    if x_api_key != expected_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")
