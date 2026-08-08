from __future__ import annotations

from typing import Optional

import httpx

from blastwave_engine.observability.errors import ObservabilityError


class PrometheusClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self._http = httpx.AsyncClient()

    async def query_range(self, query: str, start_unix: int, end_unix: int, step: str) -> list[float]:
        url = f"{self.base_url}/api/v1/query_range"
        try:
            resp = await self._http.get(
                url,
                params={
                    "query": query,
                    "start": str(start_unix),
                    "end": str(end_unix),
                    "step": step,
                },
            )
            resp.raise_for_status()
            body = resp.json()
        except httpx.HTTPError as exc:
            raise ObservabilityError(f"http error: {exc}") from exc

        try:
            series = body["data"]["result"]
        except (KeyError, TypeError) as exc:
            raise ObservabilityError(f"unexpected response shape: {exc}") from exc

        values: list[float] = []
        for s in series:
            for _, v in s.get("values", []):
                try:
                    values.append(float(v))
                except (TypeError, ValueError):
                    continue
        return values

    async def max_value(self, query: str, start_unix: int, end_unix: int, step: str) -> Optional[float]:
        """Convenience for verification tests and the agent's saturation
        checks: the highest sample value across every series in the
        window, if any."""
        values = await self.query_range(query, start_unix, end_unix, step)
        if not values:
            return None
        return max(values)

    async def close(self) -> None:
        await self._http.aclose()
