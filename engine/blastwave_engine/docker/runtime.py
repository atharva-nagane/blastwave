from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

import aiodocker
from aiodocker.containers import DockerContainer
from pydantic import BaseModel


class DockerError(Exception):
    """Base class for all Docker-layer errors."""


class DaemonError(DockerError):
    def __init__(self, cause: Exception) -> None:
        super().__init__(f"docker daemon error: {cause}")
        self.cause = cause


class NotFoundError(DockerError):
    def __init__(self, container_id: str) -> None:
        super().__init__(f"container {container_id} not found")
        self.container_id = container_id


class BlastRadiusError(DockerError):
    def __init__(self, target: str, project: str) -> None:
        super().__init__(f"blast-radius violation: target {target} is not in project {project}")
        self.target = target
        self.project = project


class ContainerInfo(BaseModel):
    id: str
    name: str
    state: str
    restart_count: int = 0
    exit_code: Optional[int] = None


class ContainerStats(BaseModel):
    cpu_percent: float
    memory_bytes: int
    throttled_periods: int


class ContainerDetails(BaseModel):
    state: str
    restart_count: int
    exit_code: Optional[int] = None
    memory_limit_bytes: Optional[int] = None


@dataclass
class SidecarSpec:
    """Spec for a short-lived, tightly capped sidecar. Used by the fault
    engine for the one case that needs elevated capability (§8.4: NET_ADMIN
    for tc/netem, scoped to a sidecar sharing the target's netns, never to
    the application container itself)."""

    image: str
    cmd: list[str]
    network_mode: str
    cap_add: list[str] = field(default_factory=list)


class Runtime(Protocol):
    """Abstracts container orchestration so a K8sRuntime can slot in later
    (§14) without touching the fault engine or sandbox orchestrator above
    it. v1 only implements DockerRuntime."""

    async def list_containers(self, project: str) -> list[ContainerInfo]: ...

    async def inspect(self, container_id: str) -> ContainerDetails: ...

    async def container_stats(self, container_id: str) -> ContainerStats: ...

    async def kill_container(self, container_id: str) -> None: ...

    async def stop_container(self, container_id: str) -> None: ...

    async def start_container(self, container_id: str) -> None: ...

    async def update_container(self, container_id: str, host_config: dict[str, Any]) -> None: ...

    async def exec(self, container_id: str, cmd: list[str]) -> str: ...

    async def run_sidecar(self, spec: SidecarSpec) -> str:
        """Runs spec to completion, capturing combined stdout/stderr, then removes it."""
        ...


def _wrap_daemon_error(exc: Exception) -> DockerError:
    if isinstance(exc, DockerError):
        return exc
    return DaemonError(exc)


class DockerRuntime:
    def __init__(self, docker: aiodocker.Docker) -> None:
        self._docker = docker

    @classmethod
    async def connect(cls, socket: Optional[str] = None) -> "DockerRuntime":
        """async because aiohttp's Windows named-pipe connector (used by
        aiodocker's default Windows transport) grabs the running event loop
        at construction time — calling this with no loop running raises
        `RuntimeError: no running event loop`."""
        try:
            docker = aiodocker.Docker(url=socket) if socket else aiodocker.Docker()
        except Exception as exc:  # pragma: no cover - connection wiring
            raise _wrap_daemon_error(exc) from exc
        return cls(docker)

    async def close(self) -> None:
        await self._docker.close()

    async def list_containers(self, project: str) -> list[ContainerInfo]:
        try:
            filters = json.dumps({"label": [f"com.docker.compose.project={project}"]})
            containers = await self._docker.containers.list(all=True, filters=filters)
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

        infos: list[ContainerInfo] = []
        for c in containers:
            raw = c._container  # aiodocker stashes the /containers/json entry here
            names = raw.get("Names") or []
            infos.append(
                ContainerInfo(
                    id=raw.get("Id", ""),
                    name=(names[0] if names else ""),
                    state=raw.get("State", ""),
                    restart_count=0,
                    exit_code=None,
                )
            )
        return infos

    async def container_stats(self, container_id: str) -> ContainerStats:
        try:
            container = self._docker.containers.container(container_id)
            snapshots = await container.stats(stream=False)
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

        if not snapshots:
            raise NotFoundError(container_id)
        stats = snapshots[0] if isinstance(snapshots, list) else snapshots

        cpu_stats = stats.get("cpu_stats", {}) or {}
        precpu_stats = stats.get("precpu_stats", {}) or {}
        cpu_delta = (cpu_stats.get("cpu_usage", {}).get("total_usage", 0) or 0) - (
            precpu_stats.get("cpu_usage", {}).get("total_usage", 0) or 0
        )
        system_delta = (cpu_stats.get("system_cpu_usage", 0) or 0) - (
            precpu_stats.get("system_cpu_usage", 0) or 0
        )
        cpu_percent = (cpu_delta / system_delta) * 100.0 if system_delta > 0 else 0.0

        memory_bytes = (stats.get("memory_stats", {}) or {}).get("usage", 0) or 0
        throttled_periods = (
            (cpu_stats.get("throttling_data", {}) or {}).get("throttled_periods", 0) or 0
        )

        return ContainerStats(
            cpu_percent=cpu_percent,
            memory_bytes=memory_bytes,
            throttled_periods=throttled_periods,
        )

    async def inspect(self, container_id: str) -> ContainerDetails:
        try:
            container = self._docker.containers.container(container_id)
            details = await container.show()
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

        state = details.get("State") or {}
        host_config = details.get("HostConfig") or {}
        return ContainerDetails(
            state=state.get("Status", ""),
            restart_count=details.get("RestartCount", 0) or 0,
            exit_code=state.get("ExitCode"),
            memory_limit_bytes=host_config.get("Memory"),
        )

    async def kill_container(self, container_id: str) -> None:
        try:
            await self._docker.containers.container(container_id).kill()
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

    async def stop_container(self, container_id: str) -> None:
        try:
            await self._docker.containers.container(container_id).stop()
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

    async def start_container(self, container_id: str) -> None:
        try:
            await self._docker.containers.container(container_id).start()
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

    async def update_container(self, container_id: str, host_config: dict[str, Any]) -> None:
        update_body = {
            k: host_config[k]
            for k in ("Memory", "MemorySwap", "NanoCpus", "PidsLimit")
            if k in host_config
        }
        try:
            await self._docker._query_json(
                f"containers/{container_id}/update",
                method="POST",
                data=json.dumps(update_body).encode("utf-8"),
            )
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc

    async def exec(self, container_id: str, cmd: list[str]) -> str:
        try:
            container = self._docker.containers.container(container_id)
            ex = await container.exec(cmd, stdout=True, stderr=True)
            output = await ex.start(detach=True)
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc
        if isinstance(output, bytes):
            return output.decode("utf-8", errors="replace")
        return str(output or "")

    async def run_sidecar(self, spec: SidecarSpec) -> str:
        try:
            await self._docker.images.pull(from_image=spec.image)

            host_config = {
                "NetworkMode": spec.network_mode,
                "CapAdd": spec.cap_add,
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges"],
                "Privileged": False,
                "PidsLimit": 64,
            }
            config = {
                "Image": spec.image,
                "Cmd": spec.cmd,
                "HostConfig": host_config,
            }
            container: DockerContainer = await self._docker.containers.create(config=config)
            await container.start()
            await container.wait()

            log_lines = await container.log(stdout=True, stderr=True)
            logs = "".join(log_lines) if isinstance(log_lines, list) else str(log_lines or "")

            await container.delete(force=True)
            return logs
        except Exception as exc:
            raise _wrap_daemon_error(exc) from exc
