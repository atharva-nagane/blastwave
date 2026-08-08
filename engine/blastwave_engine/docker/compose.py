from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path


class ComposeError(Exception):
    @classmethod
    def spawn(cls, cause: Exception) -> "ComposeError":
        return cls(f"failed to run docker compose: {cause}")

    @classmethod
    def failed(cls, op: str, project: str, stderr: str) -> "ComposeError":
        return cls(f"docker compose {op} failed (project {project}): {stderr}")


@dataclass
class Compose:
    """Thin wrapper over the `docker compose` CLI. Every drill sandbox is
    its own project (§8.2), and the reaper (§8.3) needs to enumerate/tear
    down orphans; both are far simpler through the CLI's project machinery
    than the Docker Engine API directly."""

    project: str
    dir: Path
    file: str
    profiles: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.dir = Path(self.dir)

    def with_profile(self, profile: str) -> "Compose":
        self.profiles.append(profile)
        return self

    def _base_args(self) -> list[str]:
        args = ["compose", "-p", self.project, "-f", self.file]
        for p in self.profiles:
            args += ["--profile", p]
        return args

    async def _run(self, op: str, extra: list[str]) -> None:
        args = self._base_args() + extra
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker",
                *args,
                cwd=str(self.dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
        except OSError as exc:
            raise ComposeError.spawn(exc) from exc

        if proc.returncode != 0:
            raise ComposeError.failed(op, self.project, stderr.decode("utf-8", errors="replace").strip())

    async def boot(self, timeout_seconds: float) -> None:
        await self._run("up", ["up", "-d"])
        await self._wait_healthy(timeout_seconds)

    async def _wait_healthy(self, timeout_seconds: float) -> None:
        """Polls `compose ps` rather than using `up --wait`, which gives up
        too early on a loaded host. A service is ready when its healthcheck
        reports healthy, or it has no healthcheck but is running."""
        deadline = time.monotonic() + timeout_seconds
        while True:
            args = self._base_args() + ["ps", "--format", "json"]
            proc = await asyncio.create_subprocess_exec(
                "docker",
                *args,
                cwd=str(self.dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            text = stdout.decode("utf-8", errors="replace")

            all_ready = True
            any_service = False
            for line in (l for l in text.splitlines() if l.strip()):
                try:
                    v = json.loads(line)
                except json.JSONDecodeError:
                    continue
                any_service = True
                state = v.get("State", "")
                health = v.get("Health", "")
                ready = health == "healthy" or (health == "" and state == "running")
                if health == "unhealthy" or state == "exited" or not ready:
                    all_ready = False

            if any_service and all_ready:
                return
            if time.monotonic() >= deadline:
                raise ComposeError.failed(
                    "wait_healthy", self.project, "sandbox did not become healthy in time"
                )
            await asyncio.sleep(3)

    async def recreate(self, service: str) -> None:
        await self._run("recreate", ["up", "-d", "--force-recreate", "--no-deps", service])

    async def down(self, remove_volumes: bool) -> None:
        extra = ["down", "--remove-orphans"]
        if remove_volumes:
            extra.append("-v")
        await self._run("down", extra)


async def list_drill_projects() -> list[str]:
    """§8.3 reaper: compose projects whose name starts with `drill-`."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "compose",
            "ls",
            "--all",
            "--format",
            "json",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
    except OSError:
        return []

    if proc.returncode != 0:
        return []

    try:
        projects = json.loads(stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return []

    if not isinstance(projects, list):
        return []
    return [p["Name"] for p in projects if isinstance(p, dict) and str(p.get("Name", "")).startswith("drill-")]
