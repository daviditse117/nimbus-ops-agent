"""Asynchronous, PII-scrubbed memory consolidation off the request path."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.memory import BaseMemoryService
from google.adk.sessions import Session

from nimbus_ops_agent.observability.logging_setup import get_structured_logger
from nimbus_ops_agent.observability.pii_redactor import redact_text

logger = get_structured_logger("nimbus_ops_agent.memory.async")

# Track background tasks to avoid premature garbage collection during consolidation.
_BACKGROUND_MEMORY_TASKS: set[asyncio.Task[Any]] = set()


def sanitize_session_for_memory(session: Session) -> Session:
    """Returns a deep copy of the session with all text parts scrubbed of PII."""
    sanitized = deepcopy(session)
    for event in sanitized.events or []:
        if event.content and event.content.parts:
            for part in event.content.parts:
                if getattr(part, "text", None):
                    part.text = redact_text(part.text)
    return sanitized


async def consolidate_session_memory_async(
    memory_service: BaseMemoryService,
    session: Session,
) -> None:
    """Background coroutine that scrubs PII and writes session memories asynchronously."""
    try:
        sanitized_session = sanitize_session_for_memory(session)
        await memory_service.add_session_to_memory(sanitized_session)
        logger.info(
            "Async session memory consolidation completed.",
            extra={
                "event_type": "memory_consolidation_complete",
                "session_id": session.id,
                "user_id": session.user_id,
                "event_count": len(sanitized_session.events or []),
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "Async session memory consolidation failed.",
            extra={
                "event_type": "memory_consolidation_error",
                "session_id": session.id,
                "error_type": type(exc).__name__,
            },
        )


def _track_task(task: asyncio.Task[Any]) -> None:
    _BACKGROUND_MEMORY_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_MEMORY_TASKS.discard)


async def schedule_async_memory_consolidation(
    callback_context: CallbackContext,
) -> None:
    """ADK ``after_agent_callback`` scheduling memory ingestion via ``asyncio.create_task``.

    Prevents UI/response latency blocking by offloading PII redaction and
    memory persistence to a background asyncio task after the turn completes.
    """
    invocation_ctx = callback_context._invocation_context
    memory_service = getattr(invocation_ctx, "memory_service", None)
    session = getattr(invocation_ctx, "session", None)
    if memory_service is None or session is None:
        return None

    task = asyncio.create_task(
        consolidate_session_memory_async(memory_service, session),
        name=f"nimbus-memory-{session.id}",
    )
    _track_task(task)
    logger.info(
        "Scheduled background async memory consolidation task.",
        extra={
            "event_type": "memory_consolidation_scheduled",
            "session_id": session.id,
            "user_id": session.user_id,
        },
    )
    return None
