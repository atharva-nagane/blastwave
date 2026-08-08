from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any, Optional

from blastwave_engine.agent import AgentError, AgentTools, Caps, EvidenceEntry, Investigation, TimeWindow, conclude
from blastwave_engine.agent.llm import LlmClient, TextTurn, ToolSpec, ToolUseTurn
from blastwave_engine.fault import describe_kind

KINDS = ["net_latency", "net_loss", "cpu_pressure", "mem_pressure", "process_kill", "dependency_fault"]


class Reasoner(ABC):
    @abstractmethod
    async def investigate(
        self, incident_id: str, tools: AgentTools, window: TimeWindow, caps: Caps
    ) -> Investigation: ...

    @property
    @abstractmethod
    def name(self) -> str: ...


def root_cause_of(kind: str) -> str:
    d = describe_kind(kind)
    return d.true_root_cause if d else ""


def _ledger_api_id(list_result: dict) -> Optional[str]:
    for c in list_result.get("containers") or []:
        name = c.get("name") or ""
        if "ledger-api" in name:
            return c.get("id")
    return None


class HeuristicReasoner(Reasoner):
    """Deterministic signature matcher over the §9.2 table. It is never
    told which fault was injected — it queries the same read-only tools a
    human would and classifies from what it observes, so its measured
    accuracy is honest."""

    @property
    def name(self) -> str:
        return "heuristic"

    async def _run(
        self, tools: AgentTools, w: TimeWindow
    ) -> tuple[Optional[str], float, list[EvidenceEntry]]:
        chain: list[EvidenceEntry] = []

        changed = await tools.what_changed(w.start_unix, w.end_unix)
        changes = changed.get("changes") or []
        suspect = changes[0].get("target_service") if changes else None
        chain.append(
            EvidenceEntry(
                tool="what_changed",
                input={"start": w.start_unix, "end": w.end_unix},
                result=changed,
                inference=(
                    f"a change touched {suspect} in the window" if suspect else "no recorded change in the window"
                ),
            )
        )

        list_result = await tools.list_containers("ledger")
        containers = list_result.get("containers") or []
        down = next((c for c in containers if c.get("state") == "exited"), None)
        if down is not None:
            exit_code = down.get("exit_code") or 0
            name = down.get("name") or ""
            kind = "process_kill" if exit_code == 137 else "dependency_fault"
            chain.append(
                EvidenceEntry(
                    tool="list_containers",
                    input={"project": "ledger"},
                    result={"exited": name, "exit_code": exit_code},
                    inference=f"{name} is exited (code {exit_code}) → {kind}",
                )
            )
            return kind, 0.9, chain

        chain.append(
            EvidenceEntry(
                tool="list_containers",
                input={"project": "ledger"},
                result={"all_running": True},
                inference="every container is running; not an availability fault",
            )
        )

        api_id = _ledger_api_id(list_result)
        if api_id is not None:
            stats = await tools.container_stats(api_id)
            throttled = stats.get("throttled_periods") or 0
            mem_limit = stats.get("memory_limit_bytes") or 0
            if throttled > 0:
                chain.append(
                    EvidenceEntry(
                        tool="container_stats",
                        input={"id": api_id},
                        result=stats,
                        inference=f"ledger-api CPU throttled ({throttled} periods) → cpu_pressure",
                    )
                )
                return "cpu_pressure", 0.85, chain
            if mem_limit and 0 < mem_limit <= 256 * 1024 * 1024:
                chain.append(
                    EvidenceEntry(
                        tool="container_stats",
                        input={"id": api_id},
                        result=stats,
                        inference=f"ledger-api memory limit is low ({mem_limit} bytes) → mem_pressure",
                    )
                )
                return "mem_pressure", 0.85, chain
            chain.append(
                EvidenceEntry(
                    tool="container_stats",
                    input={"id": api_id},
                    result=stats,
                    inference="no CPU throttling or memory cap on ledger-api",
                )
            )

        mean_q = (
            'sum(rate(http_request_duration_seconds_sum{job="ledger-api", handler="/rate/{pair}"}[1m])) / '
            'sum(rate(http_request_duration_seconds_count{job="ledger-api", handler="/rate/{pair}"}[1m]))'
        )
        bucket_q = (
            "histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket"
            '{job="ledger-api", handler="/rate/{pair}"}[1m])) by (le))'
        )

        mean = await tools.query_metrics(mean_q, w.start_unix, w.end_unix, "15s")
        p99 = await tools.query_metrics(bucket_q, w.start_unix, w.end_unix, "15s")

        mean_v = mean.get("max") or 0.0
        p99_v = p99.get("max") or 0.0
        chain.append(
            EvidenceEntry(
                tool="query_metrics",
                input={"promql": mean_q},
                result=mean,
                inference=f"ledger-api /rate mean latency peaks at {mean_v:.3f}s",
            )
        )

        # A near-uniform delay pushes the mean up with p99 close behind;
        # packet loss leaves the mean lower but drags a long p99 tail (§9.2).
        kind: Optional[str]
        if mean_v < 0.05 and p99_v < 0.05:
            kind, confidence = None, 0.0
        elif p99_v > mean_v * 3.0:
            kind, confidence = "net_loss", 0.6
        else:
            kind, confidence = "net_latency", 0.6

        chain.append(
            EvidenceEntry(
                tool="query_metrics",
                input={"promql": bucket_q},
                result=p99,
                inference=f"p99 {p99_v:.3f}s vs mean {mean_v:.3f}s → {kind or 'no latency anomaly'}",
            )
        )

        return kind, confidence, chain

    async def investigate(self, incident_id: str, tools: AgentTools, window: TimeWindow, caps: Caps) -> Investigation:
        kind, confidence, chain = await self._run(tools, window)
        root = root_cause_of(kind) if kind else None
        return conclude(incident_id, root, kind, confidence, chain)


def _tool_specs() -> list[ToolSpec]:
    return [
        ToolSpec(
            "query_metrics",
            "Prometheus range query; returns samples/max/min/mean.",
            {
                "type": "object",
                "properties": {
                    "promql": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                    "step": {"type": "string"},
                },
                "required": ["promql", "start", "end", "step"],
            },
        ),
        ToolSpec(
            "query_logs",
            "Loki range query; returns a count and a small sample of lines.",
            {
                "type": "object",
                "properties": {
                    "logql": {"type": "string"},
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
                "required": ["logql", "start", "end", "limit"],
            },
        ),
        ToolSpec(
            "list_containers",
            "Container names, states, restart counts, exit codes for the project.",
            {"type": "object", "properties": {"project": {"type": "string"}}, "required": ["project"]},
        ),
        ToolSpec(
            "container_stats",
            "CPU %, memory usage, memory limit, and throttled periods for a container id.",
            {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
        ),
        ToolSpec(
            "what_changed",
            "Recent operational changes in the window (deploy/config feed).",
            {
                "type": "object",
                "properties": {"window_start": {"type": "integer"}, "window_end": {"type": "integer"}},
                "required": ["window_start", "window_end"],
            },
        ),
        ToolSpec(
            "describe_topology", "Static service dependency map.", {"type": "object", "properties": {}, "required": []}
        ),
    ]


async def _dispatch(tools: AgentTools, name: str, input_: dict[str, Any]) -> dict:
    def s(key: str) -> str:
        v = input_.get(key)
        return v if isinstance(v, str) else ""

    def i(key: str) -> int:
        v = input_.get(key)
        return int(v) if isinstance(v, (int, float)) else 0

    if name == "query_metrics":
        return await tools.query_metrics(s("promql"), i("start"), i("end"), s("step"))
    if name == "query_logs":
        limit_v = input_.get("limit")
        limit = int(limit_v) if isinstance(limit_v, (int, float)) else 50
        return await tools.query_logs(s("logql"), i("start"), i("end"), limit)
    if name == "list_containers":
        return await tools.list_containers(s("project"))
    if name == "container_stats":
        return await tools.container_stats(s("id"))
    if name == "what_changed":
        return await tools.what_changed(i("window_start"), i("window_end"))
    if name == "describe_topology":
        return await tools.describe_topology()
    return {"error": f"unknown tool {name}"}


def _parse_verdict(text: str) -> Optional[tuple[str, float]]:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        v = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    kind = v.get("fault_kind")
    if not isinstance(kind, str) or kind not in KINDS:
        return None
    confidence = v.get("confidence", 0.6)
    if not isinstance(confidence, (int, float)):
        confidence = 0.6
    return kind, float(confidence)


class LlmReasoner(Reasoner):
    """§13.4 primary path: the model chooses tool calls; the loop executes
    them and feeds results back, bounded by both a step and a token
    budget. It concludes when the model returns a final JSON verdict or a
    cap is hit."""

    def __init__(self, client: LlmClient) -> None:
        self.client = client

    @property
    def name(self) -> str:
        return "llm"

    @staticmethod
    def _system(window: TimeWindow) -> str:
        kinds = ", ".join(KINDS)
        return (
            f"You are an SRE diagnosing an incident in the `ledger` stack between unix {window.start_unix} "
            f"and {window.end_unix}. Use the read-only tools to gather evidence, then identify the single "
            f"root cause. The fault is exactly one of: {kinds}. When confident, reply with ONLY a JSON object "
            '{"fault_kind":<one>,"confidence":<0..1>} and no tool call.'
        )

    async def investigate(self, incident_id: str, tools: AgentTools, window: TimeWindow, caps: Caps) -> Investigation:
        specs = _tool_specs()
        system = self._system(window)
        messages: list[dict[str, Any]] = [{"role": "user", "content": "Begin the investigation."}]
        chain: list[EvidenceEntry] = []
        tokens_used = 0

        for _ in range(caps.max_steps):
            if tokens_used >= caps.max_tokens:
                break
            completion = await self.client.complete(system, messages, specs, 1024, 0.0)
            tokens_used += completion.tokens

            assistant_content: list[dict[str, Any]] = []
            tool_results: list[dict[str, Any]] = []
            verdict: Optional[tuple[str, float]] = None

            for turn in completion.turns:
                if isinstance(turn, TextTurn):
                    assistant_content.append({"type": "text", "text": turn.text})
                    v = _parse_verdict(turn.text)
                    if v is not None:
                        verdict = v
                elif isinstance(turn, ToolUseTurn):
                    assistant_content.append(
                        {"type": "tool_use", "id": turn.id, "name": turn.name, "input": turn.input}
                    )
                    try:
                        result = await _dispatch(tools, turn.name, turn.input)
                    except AgentError as exc:
                        result = {"error": str(exc)}
                    chain.append(
                        EvidenceEntry(
                            tool=turn.name,
                            input=turn.input,
                            result=result,
                            inference=f"tool {turn.name} returned evidence",
                        )
                    )
                    tool_results.append(
                        {"type": "tool_result", "tool_use_id": turn.id, "content": json.dumps(result)}
                    )

            if verdict is not None:
                kind, confidence = verdict
                root = root_cause_of(kind)
                return conclude(incident_id, root, kind, confidence, chain)

            if not tool_results:
                break
            messages.append({"role": "assistant", "content": assistant_content})
            messages.append({"role": "user", "content": tool_results})

        return conclude(incident_id, None, None, 0.0, chain)
