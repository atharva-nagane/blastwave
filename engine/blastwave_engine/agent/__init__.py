"""§13 — the verify-then-conclude RCA loop. The loop is read-only: it
queries metrics, logs, and container state to reason about a root cause
and never acts on anything. Two reasoners drive the same tools and caps:
an LLM reasoner (§13.4, when an API key is present) and a deterministic
signature-matching reasoner (§15 keyless fallback). Neither is told which
fault was injected, so the eval harness measures honest accuracy (§13.5)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from pydantic import BaseModel


class AgentError(Exception):
    """Base class for all RCA-agent errors."""


class LlmError(AgentError):
    def __init__(self, message: str) -> None:
        super().__init__(f"llm error: {message}")


class ObservabilityWrappedError(AgentError):
    def __init__(self, cause: Exception) -> None:
        super().__init__(str(cause))
        self.cause = cause


class DockerWrappedError(AgentError):
    def __init__(self, cause: Exception) -> None:
        super().__init__(str(cause))
        self.cause = cause


class BlastRadiusError(AgentError):
    def __init__(self, project: str) -> None:
        super().__init__(f"blast-radius violation: tool target outside active project {project}")
        self.project = project


class InconclusiveError(AgentError):
    def __init__(self) -> None:
        super().__init__("agent produced no supportable conclusion")


class EvidenceEntry(BaseModel):
    tool: str
    input: Any
    result: Any
    inference: str


class Investigation(BaseModel):
    incident_id: str
    root_cause: Optional[str] = None
    fault_kind: Optional[str] = None
    confidence: float = 0.0
    evidence_chain: list[EvidenceEntry] = []


@dataclass(frozen=True)
class TimeWindow:
    start_unix: int
    end_unix: int


@dataclass(frozen=True)
class Caps:
    """§13.4: hard caps so an investigation can never run away in steps or
    tokens."""

    max_steps: int = 8
    max_tokens: int = 40_000


class AgentTools(ABC):
    """§13.3 tool schema. Kept as an ABC so the loop and tests can
    substitute a fake tool surface; agent.tools.Tools is the concrete
    Docker/Prom/Loki impl."""

    @abstractmethod
    async def query_metrics(self, promql: str, start: int, end: int, step: str) -> dict: ...

    @abstractmethod
    async def query_logs(self, logql: str, start: int, end: int, limit: int) -> dict: ...

    @abstractmethod
    async def list_containers(self, project: str) -> dict: ...

    @abstractmethod
    async def container_stats(self, container_id: str) -> dict: ...

    @abstractmethod
    async def what_changed(self, window_start: int, window_end: int) -> dict: ...

    @abstractmethod
    async def describe_topology(self) -> dict: ...


def conclude(
    incident_id: str,
    root_cause: Optional[str],
    fault_kind: Optional[str],
    confidence: float,
    evidence_chain: list[EvidenceEntry],
) -> Investigation:
    """§13.2: root cause + evidence chain. Enforces §18.4 — a stated root
    cause must rest on at least two real evidence items, otherwise it is
    withheld."""
    supported = len(evidence_chain) >= 2
    return Investigation(
        incident_id=incident_id,
        root_cause=root_cause if supported else None,
        fault_kind=fault_kind if supported else None,
        confidence=confidence if supported else 0.0,
        evidence_chain=evidence_chain,
    )


def default_reasoner(
    llm_api_key: Optional[str],
    llm_api_url: Optional[str] = None,
    llm_model: Optional[str] = None,
) -> "Reasoner":  # noqa: F821
    """§13.4 primary path when a key + provider config are present, §15
    keyless fallback otherwise."""
    from blastwave_engine.agent.llm import LlmClient
    from blastwave_engine.agent.reasoner import HeuristicReasoner, LlmReasoner

    client = LlmClient.from_config(llm_api_key, llm_api_url, llm_model)
    if client is not None:
        return LlmReasoner(client)
    return HeuristicReasoner()


def write_postmortem(inv: Investigation) -> str:
    cause = inv.root_cause or "inconclusive — insufficient evidence"
    out = f"# Postmortem\n\n## Root cause\n{cause} (confidence {inv.confidence:.2f})\n\n"
    out += "## Evidence chain\n"
    for i, e in enumerate(inv.evidence_chain, start=1):
        out += f"{i}. `{e.tool}` — {e.inference}\n"
    return out
