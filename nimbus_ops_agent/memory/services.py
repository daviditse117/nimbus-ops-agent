"""Persistent session and memory service factories (Vertex AI + SQLite/Cloud SQL)."""

from __future__ import annotations

import asyncio
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence

from google.adk.events.event import Event
from google.adk.memory import BaseMemoryService, VertexAiMemoryBankService
from google.adk.memory.base_memory_service import SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.sessions import (
    BaseSessionService,
    DatabaseSessionService,
    Session,
    VertexAiSessionService,
)
from google.genai import types

from nimbus_ops_agent.config import AgentSettings, SETTINGS
from nimbus_ops_agent.observability.logging_setup import get_structured_logger
from nimbus_ops_agent.observability.pii_redactor import redact_text

logger = get_structured_logger("nimbus_ops_agent.memory")


class SqlitePersistentMemoryService(BaseMemoryService):
    """Persistent SQLite-backed long-term memory service with PII scrubbing.

    Used for local/container deployments when Vertex AI Memory Bank is not
    configured, guaranteeing cross-restart memory persistence without falling
    back to in-memory storage.
    """

    def __init__(self, db_path: str = "./nimbus_memory.db") -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_memories (
                    id TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    author TEXT,
                    content_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_memories_app_user
                ON agent_memories (app_name, user_id)
                """
            )
            conn.commit()

    def _insert_rows(self, rows: list[tuple[str, str, str, str, str, str, str]]) -> None:
        if not rows:
            return
        with sqlite3.connect(self._db_path) as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO agent_memories
                (id, app_name, user_id, session_id, author, content_text, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

    def _query_rows(
        self, app_name: str, user_id: str, query_tokens: set[str], limit: int = 8
    ) -> list[tuple[str, str, str, str]]:
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                """
                SELECT id, author, content_text, created_at
                FROM agent_memories
                WHERE app_name = ? AND user_id = ?
                ORDER BY created_at DESC
                LIMIT 100
                """,
                (app_name, user_id),
            )
            candidates = cursor.fetchall()

        if not query_tokens:
            return candidates[:limit]

        scored: list[tuple[int, tuple[str, str, str, str]]] = []
        for row in candidates:
            text_lower = row[2].lower()
            overlap = sum(1 for tok in query_tokens if tok in text_lower)
            if overlap > 0:
                scored.append((overlap, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [row for _, row in scored[:limit]]

    async def add_session_to_memory(self, session: Session) -> None:
        """Persists scrubbed text events from a completed session into SQLite."""
        await self.add_events_to_memory(
            app_name=session.app_name,
            user_id=session.user_id,
            events=session.events or [],
            session_id=session.id,
        )

    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Persists scrubbed event texts off the main event loop via thread offload."""
        del custom_metadata
        now_iso = datetime.now(tz=timezone.utc).isoformat()
        rows: list[tuple[str, str, str, str, str, str, str]] = []
        for event in events:
            if not event.content or not event.content.parts:
                continue
            fragments = [
                redact_text(part.text.strip())
                for part in event.content.parts
                if getattr(part, "text", None) and part.text.strip()
            ]
            if not fragments:
                continue
            combined = " ".join(fragments)
            rows.append(
                (
                    f"mem-{uuid.uuid4().hex[:12]}",
                    app_name,
                    user_id,
                    session_id or "",
                    event.author or "agent",
                    combined,
                    now_iso,
                )
            )
        await asyncio.to_thread(self._insert_rows, rows)

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        """Retrieves matching historical memories for the user."""
        tokens = {tok.lower() for tok in redact_text(query).split() if len(tok) >= 3}
        matched = await asyncio.to_thread(
            self._query_rows, app_name, user_id, tokens
        )
        entries = [
            MemoryEntry(
                id=row_id,
                author=author,
                timestamp=created_at,
                content=types.Content(
                    role="model" if author != "user" else "user",
                    parts=[types.Part.from_text(text=content_text)],
                ),
            )
            for row_id, author, content_text, created_at in matched
        ]
        return SearchMemoryResponse(memories=entries)


def build_session_service(
    settings: AgentSettings | None = None,
) -> BaseSessionService:
    """Builds a persistent session backend (Vertex AI Agent Engine or DatabaseSessionService)."""
    active = settings or SETTINGS
    if active.vertex_agent_engine_id:
        logger.info(
            "Using VertexAiSessionService for managed persistent sessions.",
            extra={
                "event_type": "session_service_init",
                "backend": "vertex_ai_session_service",
            },
        )
        return VertexAiSessionService(
            project=active.gcp_project,
            location=active.gcp_location,
            agent_engine_id=active.vertex_agent_engine_id,
        )

    logger.info(
        "Using DatabaseSessionService for persistent session state.",
        extra={
            "event_type": "session_service_init",
            "backend": "database_session_service",
        },
    )
    return DatabaseSessionService(db_url=active.session_db_url)


def build_memory_service(
    settings: AgentSettings | None = None,
    sqlite_path: str = "./nimbus_memory.db",
) -> BaseMemoryService:
    """Builds a persistent memory backend (Vertex AI Memory Bank or SQLite)."""
    active = settings or SETTINGS
    if active.vertex_agent_engine_id:
        logger.info(
            "Using VertexAiMemoryBankService for managed long-term memory.",
            extra={
                "event_type": "memory_service_init",
                "backend": "vertex_ai_memory_bank",
            },
        )
        return VertexAiMemoryBankService(
            project=active.gcp_project,
            location=active.gcp_location,
            agent_engine_id=active.vertex_agent_engine_id,
        )

    logger.info(
        "Using SqlitePersistentMemoryService for local persistent memory.",
        extra={
            "event_type": "memory_service_init",
            "backend": "sqlite_persistent_memory",
        },
    )
    return SqlitePersistentMemoryService(db_path=sqlite_path)
