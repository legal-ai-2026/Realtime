from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx


class OpenAIClientError(RuntimeError):
    pass


@dataclass(frozen=True)
class AIJSONResult:
    payload: dict[str, Any]
    model: str
    response_id: str | None = None


class OpenAIResponsesClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-5.4-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._api_key = api_key

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
    ) -> AIJSONResult:
        response = httpx.post(
            f"{self.base_url}/responses",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "input": _input_text(system_prompt, user_payload, prompt_version),
                "text": {"format": {"type": "json_object"}},
            },
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise OpenAIClientError(f"OpenAI Responses API failed with status {response.status_code}: {response.text[:500]}")

        data = response.json()
        text = _extract_output_text(data)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise OpenAIClientError("OpenAI response was not valid JSON") from exc
        if not isinstance(payload, dict):
            raise OpenAIClientError("OpenAI response JSON must be an object")
        return AIJSONResult(payload=payload, model=data.get("model") or self.model, response_id=data.get("id"))


def _input_text(system_prompt: str, user_payload: dict[str, Any], prompt_version: str) -> str:
    return "\n\n".join(
        [
            system_prompt.strip(),
            f"Prompt version: {prompt_version}",
            "Return one JSON object only. Do not wrap it in Markdown.",
            "User payload:",
            json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
        ]
    )


def _extract_output_text(data: dict[str, Any]) -> str:
    if isinstance(data.get("output_text"), str):
        return data["output_text"]

    texts: list[str] = []
    for item in data.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict):
                continue
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                texts.append(content["text"])
    if not texts:
        raise OpenAIClientError("OpenAI response did not contain output text")
    return "".join(texts).strip()
