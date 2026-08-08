"""§9.3 - for each fault type, assert it produces its documented observable
signature and clears cleanly. Needs a live `docker compose --profile demo
up` (see demo/) and the Docker daemon reachable from the host; each test
self-skips via the `runtime` fixture if that's not the case:

    pytest tests/integration/test_fault_verification.py
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
import pytest_asyncio

from blastwave_engine.docker import DockerRuntime
from blastwave_engine.fault import resolve_target
from blastwave_engine.fault.dependency_fault import DependencyFault
from blastwave_engine.fault.net_latency import NetLatency
from blastwave_engine.fault.net_loss import NetLoss
from blastwave_engine.fault.process_kill import ProcessKill
from blastwave_engine.fault.resource_pressure import ResourcePressure

PROJECT = "ledger"
LEDGER_URL = "http://localhost:8000"

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def runtime() -> DockerRuntime:
    try:
        rt = await DockerRuntime.connect(None)
    except Exception as exc:
        pytest.skip(f"docker daemon not reachable: {exc}")
    try:
        yield rt
    finally:
        await rt.close()


async def _settle() -> None:
    """These tests share one live `ledger` stack and run sequentially
    against it; a short gap lets the previous test's fault fully drain
    (connections, event-loop backlog) before the next one starts."""
    await asyncio.sleep(8)


async def _flush_rate_cache(rt: DockerRuntime) -> None:
    """ledger-api caches /rate and /balance reads (§7.3); under steady
    loadgen traffic the cache rarely expires, which would hide a network
    fault behind cache hits. Flushing it guarantees the next request is a
    real call."""
    ctx = await resolve_target(rt, PROJECT, "ledger-cache")
    await rt.exec(ctx.target_container_id, ["redis-cli", "FLUSHALL"])


async def _time_rate_call(client: httpx.AsyncClient, pair: str) -> float:
    """Directly times a single call through ledger-api rather than sampling
    Prometheus: at 1 req/s of loadgen traffic across 4 rate pairs, a
    window-averaged Prometheus query is dominated by whichever requests
    happen to land in the window (often cache hits), which buries the
    fault's effect in noise. Driving and timing the call ourselves is
    deterministic and still exercises the real request path."""
    start = time.monotonic()
    try:
        await client.get(f"{LEDGER_URL}/rate/{pair}")
    except httpx.HTTPError:
        pass
    return time.monotonic() - start


def _http_client() -> httpx.AsyncClient:
    # observed redis-side failure latency runs up to ~5.6s under retry/
    # backoff; keep this comfortably above that so our own client timeout
    # never races the real error and skips the fault.clear() below it.
    return httpx.AsyncClient(timeout=12.0)


@pytest.mark.asyncio
async def test_net_latency_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    async with _http_client() as http:
        ctx = await resolve_target(runtime, PROJECT, "rate-svc")
        fault = NetLatency(runtime, 400, 20)

        await _flush_rate_cache(runtime)
        baseline = await _time_rate_call(http, "USD-JPY")

        handle = await fault.inject(ctx)
        try:
            await _flush_rate_cache(runtime)
            post = await _time_rate_call(http, "USD-JPY")
        finally:
            await fault.clear(handle, ctx)

        assert post > baseline + 0.2, (
            f"net_latency: expected the /rate/{{pair}} call to take >200ms longer; "
            f"baseline={baseline:.3f}s post={post:.3f}s"
        )

        await _flush_rate_cache(runtime)
        recovered = await _time_rate_call(http, "USD-JPY")
        assert recovered < post, (
            f"net_latency: expected latency to drop after clear; post={post:.3f}s recovered={recovered:.3f}s"
        )


@pytest.mark.asyncio
async def test_net_loss_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    async with _http_client() as http:
        ctx = await resolve_target(runtime, PROJECT, "rate-svc")
        fault = NetLoss(runtime, 40)
        pairs = ["USD-JPY", "USD-EUR", "USD-GBP", "EUR-USD", "USD-JPY", "USD-EUR"]

        await _flush_rate_cache(runtime)
        baseline_max = 0.0
        for pair in pairs:
            await _flush_rate_cache(runtime)
            baseline_max = max(baseline_max, await _time_rate_call(http, pair))

        handle = await fault.inject(ctx)
        try:
            post_max = 0.0
            for pair in pairs:
                await _flush_rate_cache(runtime)
                post_max = max(post_max, await _time_rate_call(http, pair))
        finally:
            await fault.clear(handle, ctx)

        # packet loss is probabilistic per call, so compare the worst of
        # several calls rather than a single sample — retransmit-driven tail
        # latency is the signature (§9.2), not a guaranteed per-request effect.
        assert post_max > baseline_max, (
            f"net_loss: expected retransmit-driven tail latency to rise; "
            f"baseline_max={baseline_max:.3f}s post_max={post_max:.3f}s"
        )


@pytest.mark.asyncio
async def test_cpu_pressure_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    ctx = await resolve_target(runtime, PROJECT, "ledger-api")
    # Tight enough that ledger-api's own event loop (handling loadgen
    # traffic, scrapes) gets throttled without needing an injected busy
    # loop — avoids destabilizing the shared container via exec.
    fault = ResourcePressure.cpu(runtime, 10_000_000)

    handle = await fault.inject(ctx)
    try:
        await asyncio.sleep(10)
        stats = await runtime.container_stats(ctx.target_container_id)
    finally:
        await fault.clear(handle, ctx)

    assert stats.throttled_periods > 0, (
        f"cpu_pressure: expected cfs throttled_periods > 0 under a 0.05 CPU cap, got {stats.throttled_periods}"
    )


@pytest.mark.asyncio
async def test_mem_pressure_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    ctx = await resolve_target(runtime, PROJECT, "ledger-api")
    capped_bytes = 128 * 1024 * 1024
    fault = ResourcePressure.memory(runtime, capped_bytes)

    handle = await fault.inject(ctx)
    try:
        details = await runtime.inspect(ctx.target_container_id)
    finally:
        await fault.clear(handle, ctx)

    assert details.memory_limit_bytes == capped_bytes, (
        "mem_pressure: expected the container's configured memory limit to reflect the injected cap"
    )


@pytest.mark.asyncio
async def test_process_kill_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    async with _http_client() as http:
        ctx = await resolve_target(runtime, PROJECT, "rate-svc")
        fault = ProcessKill(runtime)

        handle = await fault.inject(ctx)

        # Everything between inject and clear is collected into plain values
        # (never asserted here) so a surprising result can't raise past the
        # clear() call below and leave the fault permanently active.
        try:
            details = await runtime.inspect(ctx.target_container_id)
            await _flush_rate_cache(runtime)
            try:
                response = await http.get(f"{LEDGER_URL}/rate/USD-JPY")
                response_error = None
            except httpx.HTTPError as exc:
                response = None
                response_error = exc
        finally:
            await fault.clear(handle, ctx)

        await asyncio.sleep(3)
        recovered = await runtime.inspect(ctx.target_container_id)
        assert recovered.state == "running", "process_kill: expected target to be running again after clear"

        assert details.state == "exited", "process_kill: expected target state to be exited"
        assert (details.exit_code or 0) != 0, "process_kill: expected a non-zero exit code"

        # a connection failure while rate-svc is down is as valid a signature
        # as an explicit 502/504 from ledger-api's own timeout handling.
        if response is not None:
            assert response.status_code in (502, 504), (
                f"process_kill: expected /rate/{{pair}} to surface a downstream failure, got {response.status_code}"
            )
        else:
            assert isinstance(response_error, (httpx.TimeoutException, httpx.ConnectError)), (
                f"process_kill: unexpected request error: {response_error}"
            )


@pytest.mark.asyncio
async def test_dependency_fault_produces_expected_signature(runtime: DockerRuntime):
    await _settle()
    async with _http_client() as http:
        ctx = await resolve_target(runtime, PROJECT, "ledger-cache")
        fault = DependencyFault(runtime)

        handle = await fault.inject(ctx)
        try:
            details = await runtime.inspect(ctx.target_container_id)
            try:
                response = await http.get(f"{LEDGER_URL}/balance/1")
                response_error = None
            except httpx.HTTPError as exc:
                response = None
                response_error = exc
        finally:
            await fault.clear(handle, ctx)

        await asyncio.sleep(3)
        recovered = await runtime.inspect(ctx.target_container_id)
        assert recovered.state == "running", "dependency_fault: expected ledger-cache running again after clear"

        assert details.state == "exited", "dependency_fault: expected ledger-cache to be stopped"

        if response is not None:
            assert response.status_code == 500, (
                "dependency_fault: expected /balance/{id} to fail while its Redis dependency was down"
            )
        else:
            assert isinstance(response_error, (httpx.TimeoutException, httpx.ConnectError)), (
                f"dependency_fault: unexpected request error: {response_error}"
            )
