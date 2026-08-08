from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import httpx

from blastwave_engine.agent import Caps, TimeWindow, default_reasoner
from blastwave_engine.agent.reasoner import Reasoner
from blastwave_engine.agent.tools import InjectionLog, Tools
from blastwave_engine.docker import Compose, DockerRuntime, Runtime
from blastwave_engine.fault import FaultInjector, resolve_target
from blastwave_engine.fault.dependency_fault import DependencyFault
from blastwave_engine.fault.net_latency import NetLatency
from blastwave_engine.fault.net_loss import NetLoss
from blastwave_engine.fault.process_kill import ProcessKill
from blastwave_engine.fault.resource_pressure import ResourcePressure

logger = logging.getLogger(__name__)

PROJECT = "ledger"
FAULTS = ["net_latency", "net_loss", "cpu_pressure", "mem_pressure", "process_kill", "dependency_fault"]


@dataclass
class EvalConfig:
    runs_per_fault: int = 1
    settle_seconds: float = 14.0
    prometheus_url: str = "http://localhost:9090"
    loki_url: str = "http://localhost:3100"
    ledger_url: str = "http://localhost:8000"
    demo_dir: str = "demo"
    compose_file: str = "docker-compose.yml"


async def _wait_healthy(url: str, timeout_seconds: float) -> None:
    """ledger-api can be slow to pass its healthcheck after a recreate on a
    loaded host, and compose --wait gives up too early; poll it
    ourselves."""
    deadline = time.monotonic() + timeout_seconds
    async with httpx.AsyncClient(timeout=3.0) as client:
        while True:
            try:
                resp = await client.get(f"{url}/health")
                if resp.status_code < 400:
                    return
            except httpx.HTTPError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError(f"ledger-api did not become healthy within {timeout_seconds}s")
            await asyncio.sleep(2)


@dataclass
class EvalOutcome:
    kind: str
    predicted: Optional[str]
    correct: bool
    evidence_len: int


@dataclass
class EvalReport:
    reasoner: str
    outcomes: list[EvalOutcome] = field(default_factory=list)

    def overall_accuracy(self) -> float:
        if not self.outcomes:
            return 0.0
        return sum(1 for o in self.outcomes if o.correct) / len(self.outcomes)

    def table(self) -> str:
        out = f"Agent RCA accuracy ({self.reasoner} reasoner)\n\n"
        out += f"{'fault':<18} {'accuracy':>8} {'runs':>6} {'avg_evid':>10}\n"
        out += "-" * 46 + "\n"
        for kind in FAULTS:
            runs = [o for o in self.outcomes if o.kind == kind]
            if not runs:
                continue
            acc = sum(1 for o in runs if o.correct) / len(runs)
            avg_evid = sum(o.evidence_len for o in runs) / len(runs)
            out += f"{kind:<18} {acc * 100:>7.0f}% {len(runs):>6} {avg_evid:>10.1f}\n"
        out += "-" * 46 + "\n"
        out += f"{'overall':<18} {self.overall_accuracy() * 100:>7.0f}% {len(self.outcomes):>6}\n"
        return out


def _injector(kind: str, runtime: Runtime) -> tuple[FaultInjector, str]:
    if kind == "net_latency":
        return NetLatency(runtime, 400, 20), "rate-svc"
    if kind == "net_loss":
        return NetLoss(runtime, 40), "rate-svc"
    if kind == "cpu_pressure":
        return ResourcePressure.cpu(runtime, 10_000_000), "ledger-api"
    if kind == "mem_pressure":
        return ResourcePressure.memory(runtime, 134_217_728), "ledger-api"
    if kind == "process_kill":
        return ProcessKill(runtime), "rate-svc"
    if kind == "dependency_fault":
        return DependencyFault(runtime), "ledger-cache"
    raise ValueError(f"unknown eval fault {kind}")


def _now() -> int:
    return int(datetime.now(timezone.utc).timestamp())


async def run(runtime: Runtime, reasoner: Reasoner, cfg: EvalConfig) -> EvalReport:
    compose = Compose(project=PROJECT, dir=cfg.demo_dir, file=cfg.compose_file).with_profile("demo")
    outcomes: list[EvalOutcome] = []

    for kind in FAULTS:
        for run_ix in range(cfg.runs_per_fault):
            logger.info("eval run kind=%s run_ix=%d", kind, run_ix)
            # Fresh ledger-api zeroes the cgroup throttle counter so a prior
            # cpu_pressure run cannot bleed into this one's diagnosis.
            await compose.recreate("ledger-api")
            await _wait_healthy(cfg.ledger_url, 90)

            log = InjectionLog()
            fault_injector, service = _injector(kind, runtime)
            ctx = await resolve_target(runtime, PROJECT, service)

            injected_at = _now()
            log.record(PROJECT, service, injected_at)
            handle = await fault_injector.inject(ctx)
            await asyncio.sleep(cfg.settle_seconds)

            window = TimeWindow(start_unix=injected_at - 30, end_unix=_now())
            tools = Tools(PROJECT, runtime, cfg.prometheus_url, cfg.loki_url, log)

            try:
                investigation = await reasoner.investigate("eval", tools, window, Caps())
                predicted = investigation.fault_kind
                evidence_len = len(investigation.evidence_chain)
            except Exception as exc:  # eval must survive a single bad run
                logger.warning("investigation errored for kind=%s: %s", kind, exc)
                predicted, evidence_len = None, 0

            try:
                await fault_injector.clear(handle, ctx)
            except Exception:
                pass

            outcomes.append(
                EvalOutcome(kind=kind, predicted=predicted, correct=predicted == kind, evidence_len=evidence_len)
            )

    try:
        await compose.recreate("ledger-api")
    except Exception:
        pass

    return EvalReport(reasoner=reasoner.name, outcomes=outcomes)


def _env_or(key: str, default: str) -> str:
    return os.environ.get(key) or default


async def _main_async() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))

    cfg = EvalConfig(
        prometheus_url=_env_or("BLASTWAVE_PROMETHEUS_URL", "http://localhost:9090"),
        loki_url=_env_or("BLASTWAVE_LOKI_URL", "http://localhost:3100"),
    )
    runs_raw = os.environ.get("EVAL_RUNS")
    if runs_raw:
        try:
            cfg.runs_per_fault = int(runs_raw)
        except ValueError:
            pass

    socket = os.environ.get("BLASTWAVE_DOCKER_SOCKET") or None
    api_key = os.environ.get("BLASTWAVE_LLM_API_KEY") or None
    api_url = os.environ.get("BLASTWAVE_LLM_API_URL") or None
    model = os.environ.get("BLASTWAVE_LLM_MODEL") or None

    runtime = await DockerRuntime.connect(socket)
    reasoner = default_reasoner(api_key, api_url, model)

    print(f"running eval: {cfg.runs_per_fault} run(s) per fault, {reasoner.name} reasoner\n")

    try:
        report = await run(runtime, reasoner, cfg)
    finally:
        await runtime.close()
    print(f"\n{report.table()}")


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
