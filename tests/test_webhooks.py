from __future__ import annotations

import httpx

from spire_deploy.cross_service.webhooks import WebhookClient
from spire_deploy.domain.models import DeploymentOutcomesBatch, LessonLearned, LessonsLearnedBatch


def test_webhook_success_includes_idempotency_header() -> None:
    seen_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers["Idempotency-Key"])
        return httpx.Response(202, json={"ok": True})

    transport = httpx.MockTransport(handler)
    client = WebhookClient("https://system1.example", transport=transport)
    payload = LessonsLearnedBatch(
        batch_id="batch-1",
        mission_id="mission-compound-iron",
        lessons=[
            LessonLearned(
                lesson_id="lesson-1",
                mission_id="mission-compound-iron",
                category="Communications",
                severity="Low",
                observation="Synthetic observation.",
                recommendation="Synthetic recommendation.",
                source_event_id="event-1",
            )
        ],
    )
    result = client.post("/v1/lessons-learned", payload, idempotency_key="idem-1")
    assert result.delivered is True
    assert result.attempts == 1
    assert seen_headers == ["idem-1"]


def test_webhook_retries_5xx_but_not_4xx() -> None:
    calls = 0

    def retry_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500 if calls == 1 else 200, json={"ok": True})

    retry_client = WebhookClient("https://system2.example", transport=httpx.MockTransport(retry_handler))
    payload = DeploymentOutcomesBatch(
        batch_id="outcomes-1",
        mission_id="mission-compound-iron",
        outcomes=[{"eventId": "event-1", "latencySeconds": 12}],
    )
    retry_result = retry_client.post("/v1/deployment-outcomes", payload, idempotency_key="idem-2")
    assert retry_result.delivered is True
    assert retry_result.attempts == 2

    four_xx_calls = 0

    def bad_request_handler(request: httpx.Request) -> httpx.Response:
        nonlocal four_xx_calls
        four_xx_calls += 1
        return httpx.Response(400, text="bad payload")

    no_retry_client = WebhookClient("https://system2.example", transport=httpx.MockTransport(bad_request_handler))
    no_retry_result = no_retry_client.post("/v1/deployment-outcomes", payload, idempotency_key="idem-3")
    assert no_retry_result.delivered is False
    assert no_retry_result.attempts == 1
    assert four_xx_calls == 1
