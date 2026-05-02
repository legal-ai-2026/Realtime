from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel


@dataclass(frozen=True)
class DeliveryResult:
    delivered: bool
    status_code: int | None
    attempts: int
    idempotency_key: str
    error: str | None = None


class WebhookClient:
    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 2.0,
        max_attempts: int = 3,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.transport = transport

    def post(self, path: str, payload: BaseModel | dict[str, Any], idempotency_key: str | None = None) -> DeliveryResult:
        key = idempotency_key or str(uuid4())
        body = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        last_status: int | None = None
        last_error: str | None = None
        with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
            for attempt in range(1, self.max_attempts + 1):
                try:
                    response = client.post(
                        f"{self.base_url}/{path.lstrip('/')}",
                        json=body,
                        headers={"Idempotency-Key": key},
                    )
                except httpx.HTTPError as exc:
                    last_error = str(exc)
                    continue
                last_status = response.status_code
                if 200 <= response.status_code < 300:
                    return DeliveryResult(True, response.status_code, attempt, key)
                if 400 <= response.status_code < 500:
                    return DeliveryResult(False, response.status_code, attempt, key, response.text)
                last_error = response.text
        return DeliveryResult(False, last_status, self.max_attempts, key, last_error)

    def post_lessons_learned(self, payload) -> DeliveryResult:
        return self.post("/v1/lessons-learned", payload)

    def post_deployment_outcomes(self, payload) -> DeliveryResult:
        return self.post("/v1/deployment-outcomes", payload)
