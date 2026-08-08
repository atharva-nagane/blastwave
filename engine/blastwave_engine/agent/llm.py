from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Union

import httpx

from blastwave_engine.agent import LlmError

DEFAULT_API_VERSION = "2023-06-01"


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


@dataclass
class TextTurn:
    text: str


@dataclass
class ToolUseTurn:
    id: str
    name: str
    input: dict[str, Any]


Turn = Union[TextTurn, ToolUseTurn]


@dataclass
class Completion:
    turns: list[Turn]
    tokens: int


class LlmClient:
    """Thin client for a Messages-style LLM completion API. The provider is
    fully driven by config (api_url/model/api_version) — nothing here is
    tied to a specific vendor, so swapping providers is a config change."""

    def __init__(
        self,
        api_key: str,
        api_url: str,
        model: str,
        api_version: str = DEFAULT_API_VERSION,
        http: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.api_key = api_key
        self.api_url = api_url
        self.model = model
        self.api_version = api_version
        self._http = http or httpx.AsyncClient()

    @classmethod
    def from_config(
        cls,
        api_key: Optional[str],
        api_url: Optional[str],
        model: Optional[str],
    ) -> Optional["LlmClient"]:
        if not api_key or not api_key.strip():
            return None
        if not api_url or not model:
            return None
        return cls(api_key.strip(), api_url, model)

    async def complete(
        self,
        system: str,
        messages: list[dict[str, Any]],
        tools: Optional[list[ToolSpec]],
        max_tokens: int,
        temperature: float,
    ) -> Completion:
        return await self._complete_at(self.api_url, system, messages, tools, max_tokens, temperature)

    async def _complete_at(
        self,
        url: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: Optional[list[ToolSpec]],
        max_tokens: int,
        temperature: float,
    ) -> Completion:
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system,
            "messages": messages,
        }
        if tools is not None:
            body["tools"] = [t.to_json() for t in tools]

        try:
            resp = await self._http.post(
                url,
                json=body,
                headers={"x-api-key": self.api_key, "x-api-version": self.api_version},
            )
        except httpx.HTTPError as exc:
            raise LlmError(str(exc)) from exc

        if resp.status_code >= 400:
            raise LlmError(f"llm provider {resp.status_code}: {resp.text}")

        try:
            parsed = resp.json()
        except ValueError as exc:
            raise LlmError(str(exc)) from exc

        turns: list[Turn] = []
        for block in parsed.get("content", []):
            block_type = block.get("type")
            if block_type == "text":
                turns.append(TextTurn(text=block.get("text", "")))
            elif block_type == "tool_use":
                turns.append(
                    ToolUseTurn(id=block.get("id", ""), name=block.get("name", ""), input=block.get("input", {}))
                )

        usage = parsed.get("usage", {}) or {}
        tokens = int(usage.get("input_tokens", 0) or 0) + int(usage.get("output_tokens", 0) or 0)
        return Completion(turns=turns, tokens=tokens)
