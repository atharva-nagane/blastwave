from __future__ import annotations

import httpx

from blastwave_engine.observability.errors import ObservabilityError


class LokiClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self._http = httpx.AsyncClient()

    async def query_range(self, logql: str, start_ns: int, end_ns: int, limit: int) -> list[str]:
        """start_ns/end_ns are nanosecond epoch timestamps, per Loki's API."""
        url = f"{self.base_url}/loki/api/v1/query_range"
        try:
            resp = await self._http.get(
                url,
                params={
                    "query": logql,
                    "start": str(start_ns),
                    "end": str(end_ns),
                    "limit": str(limit),
                },
            )
            resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPError as exc:
            raise ObservabilityError(f"http error: {exc}") from exc

        try:
            streams = body["data"]["result"]
        except (KeyError, TypeError) as exc:
            raise ObservabilityError(f"unexpected response shape: {exc}") from exc

        lines: list[str] = []
        for stream in streams:
            for _, line in stream.get("values", []):
                lines.append(line)
        return lines

    async def close(self) -> None:
        await self._http.aclose()
