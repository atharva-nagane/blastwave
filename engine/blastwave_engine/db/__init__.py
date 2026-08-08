from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import aiosqlite

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d+)_.*\.sql$")


def _resolve_sqlite_path(database_url: str) -> str:
    """Accepts URL-style SQLite paths (sqlite://path?mode=rwc,
    sqlite::memory:) and returns a plain filesystem path (or ':memory:')."""
    if database_url in ("sqlite::memory:", ":memory:"):
        return ":memory:"
    url = database_url
    if url.startswith("sqlite://"):
        url = url[len("sqlite://") :]
    elif url.startswith("sqlite:"):
        url = url[len("sqlite:") :]
    path = url.split("?", 1)[0]
    return path or ":memory:"


class SqlitePool:
    """A small fixed-size connection pool, capped at max_connections(5).
    In-memory databases collapse to a single shared connection since each
    aiosqlite ':memory:' connection is otherwise its own empty database."""

    def __init__(self, path: str, max_connections: int = 5) -> None:
        self._path = path
        self._max_connections = 1 if path == ":memory:" else max_connections
        self._idle: asyncio.Queue[aiosqlite.Connection] = asyncio.Queue()
        self._size = 0
        self._lock = asyncio.Lock()

    async def _create_connection(self) -> aiosqlite.Connection:
        conn = await aiosqlite.connect(self._path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("pragma foreign_keys = ON")
        if self._path != ":memory:":
            await conn.execute("pragma journal_mode = WAL")
        await conn.commit()
        return conn

    async def acquire(self) -> aiosqlite.Connection:
        if not self._idle.empty():
            return await self._idle.get()
        async with self._lock:
            if self._size < self._max_connections:
                self._size += 1
                return await self._create_connection()
        return await self._idle.get()

    async def release(self, conn: aiosqlite.Connection) -> None:
        await self._idle.put(conn)

    @asynccontextmanager
    async def acquire_cm(self) -> AsyncIterator[aiosqlite.Connection]:
        conn = await self.acquire()
        try:
            yield conn
        finally:
            await self.release(conn)

    async def close(self) -> None:
        while not self._idle.empty():
            conn = await self._idle.get()
            await conn.close()
        self._size = 0


async def _migrate(pool: SqlitePool) -> None:
    async with pool.acquire_cm() as conn:
        await conn.execute(
            """
            create table if not exists _migrations (
                version integer primary key,
                name text not null,
                applied_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """
        )
        await conn.commit()

        cursor = await conn.execute("select version from _migrations")
        applied = {row[0] for row in await cursor.fetchall()}

        for migration_path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            match = _MIGRATION_RE.match(migration_path.name)
            if not match:
                continue
            version = int(match.group(1))
            if version in applied:
                continue
            sql = migration_path.read_text(encoding="utf-8")
            await conn.executescript(sql)
            await conn.execute(
                "insert into _migrations (version, name) values (?, ?)",
                (version, migration_path.name),
            )
            await conn.commit()


async def connect(database_url: str) -> SqlitePool:
    path = _resolve_sqlite_path(database_url)
    pool = SqlitePool(path, max_connections=5)
    await _migrate(pool)
    return pool
