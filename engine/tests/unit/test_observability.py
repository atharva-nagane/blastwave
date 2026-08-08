import httpx
import pytest

from blastwave_engine.observability import LokiClient, PrometheusClient


def _client_with_transport(cls, base_url: str, handler):
    client = cls(base_url)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


@pytest.mark.asyncio
async def test_prometheus_query_range_flattens_series():
    # A literal "NaN" string parses successfully via Python's float() —
    # filtering non-finite samples out happens one layer up, in the agent's
    # query_metrics tool, not here. This layer only drops genuinely
    # unparseable strings.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": [
                        {"values": [[1000, "1.5"], [1001, "garbage"], [1002, "3.0"]]},
                        {"values": [[1000, "2.5"]]},
                    ]
                }
            },
        )

    client = _client_with_transport(PrometheusClient, "http://prom", handler)
    values = await client.query_range("up", 0, 100, "15s")
    assert sorted(values) == [1.5, 2.5, 3.0]


@pytest.mark.asyncio
async def test_prometheus_max_value_empty_series_is_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": {"result": []}})

    client = _client_with_transport(PrometheusClient, "http://prom", handler)
    assert await client.max_value("up", 0, 100, "15s") is None


@pytest.mark.asyncio
async def test_prometheus_max_value_picks_highest():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": {"result": [{"values": [[0, "1"], [1, "9"], [2, "4"]]}]}},
        )

    client = _client_with_transport(PrometheusClient, "http://prom", handler)
    assert await client.max_value("up", 0, 100, "15s") == 9.0


@pytest.mark.asyncio
async def test_loki_query_range_flattens_log_lines():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "result": [
                        {"values": [["1", "line one"], ["2", "line two"]]},
                        {"values": [["3", "line three"]]},
                    ]
                }
            },
        )

    client = _client_with_transport(LokiClient, "http://loki", handler)
    lines = await client.query_range('{job="x"}', 0, 100, 50)
    assert lines == ["line one", "line two", "line three"]
