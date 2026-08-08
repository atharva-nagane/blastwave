import httpx
import pytest

from blastwave_engine.agent.llm import LlmClient, TextTurn, ToolUseTurn


@pytest.mark.asyncio
async def test_parses_tool_use_and_token_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "test"
        assert request.headers["x-api-version"] == "2023-06-01"
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "checking metrics"},
                    {"type": "tool_use", "id": "t1", "name": "query_metrics", "input": {"promql": "up"}},
                ],
                "usage": {"input_tokens": 100, "output_tokens": 20},
            },
        )

    url = "https://mock.invalid/v1/messages"
    client = LlmClient(
        "test", url, "test-model", http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    out = await client._complete_at(
        url, "sys", [{"role": "user", "content": "go"}], None, 1024, 0.0
    )

    assert out.tokens == 120
    assert isinstance(out.turns[0], TextTurn)
    assert isinstance(out.turns[1], ToolUseTurn)
    assert out.turns[1].name == "query_metrics"


def test_no_client_without_key():
    url = "https://mock.invalid/v1/messages"
    assert LlmClient.from_config(None, url, "test-model") is None
    assert LlmClient.from_config("  ", url, "test-model") is None
    assert LlmClient.from_config("sk-real", None, "test-model") is None
    assert LlmClient.from_config("sk-real", url, None) is None
    assert LlmClient.from_config("sk-real", url, "test-model") is not None
