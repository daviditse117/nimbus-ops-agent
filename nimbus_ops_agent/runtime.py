"""Production FastAPI & Vertex AI Agent Engine runtime entry points."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Request, Response
from google.adk.runners import Runner
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from nimbus_ops_agent.agent import app, root_agent
from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.memory import (
    build_memory_service,
    build_session_service,
    consolidate_session_memory_async,
)
from nimbus_ops_agent.observability import (
    configure_logging,
    configure_tracing,
    get_structured_logger,
    redact_text,
    trace_operation,
)

configure_logging(SETTINGS)
configure_tracing(SETTINGS)
logger = get_structured_logger("nimbus_ops_agent.runtime")


class ChatTurnRequest(BaseModel):
    """Strict input payload for the FastAPI agent endpoint."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(
        ...,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9._-]+$",
        description="Synthetic operator identifier.",
    )
    session_id: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9._-]+$",
        description="Optional existing persistent session identifier.",
    )
    message: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="Operator message sent to the Nimbus Ops coordinator.",
    )


class ChatTurnResponse(BaseModel):
    """Structured response payload returned by the FastAPI agent endpoint."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    response_text: str
    events_processed: int


def build_runner() -> Runner:
    """Constructs a Runner wired to persistent session and memory services."""
    session_service = build_session_service(SETTINGS)
    memory_service = build_memory_service(SETTINGS)
    return Runner(
        app=app,
        session_service=session_service,
        memory_service=memory_service,
        auto_create_session=True,
    )


def build_vertex_adk_app() -> Any:
    """Returns a Vertex AI Agent Engine AdkApp wrapper with Cloud Trace enabled."""
    from vertexai.agent_engines import AdkApp  # pylint: disable=import-outside-toplevel

    return AdkApp(
        agent=root_agent,
        enable_tracing=True,
    )


fastapi_app = FastAPI(
    title="Nimbus Commerce Incident & Ops Agent",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
)


@fastapi_app.middleware("http")
async def add_security_headers(request: Request, call_next: Any) -> Response:
    """Applies strict web security headers to every HTTP response."""
    response: Response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'"
    )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@fastapi_app.get("/healthz")
async def health_check() -> dict[str, str]:
    """Liveness probe for Cloud Run."""
    return {"status": "ok", "app": SETTINGS.app_name}


@fastapi_app.post("/v1/chat", response_model=ChatTurnResponse)
async def handle_chat_turn(
    body: ChatTurnRequest,
    background_tasks: BackgroundTasks,
) -> ChatTurnResponse:
    """Runs a single operator turn and schedules async memory consolidation."""
    runner = build_runner()
    session_id = body.session_id or f"sess-{uuid.uuid4().hex[:12]}"
    scrubbed_message = redact_text(body.message)

    with trace_operation(
        "http.chat_turn",
        {"nimbus.session_id": session_id, "nimbus.user_id": body.user_id},
    ):
        user_content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=scrubbed_message)],
        )
        final_chunks: list[str] = []
        event_count = 0

        async for event in runner.run_async(
            user_id=body.user_id,
            session_id=session_id,
            new_message=user_content,
        ):
            event_count += 1
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if getattr(part, "text", None):
                        final_chunks.append(part.text)

        # Offload post-turn memory consolidation to FastAPI BackgroundTasks.
        session = await runner.session_service.get_session(
            app_name=SETTINGS.app_name,
            user_id=body.user_id,
            session_id=session_id,
        )
        if session is not None and runner.memory_service is not None:
            background_tasks.add_task(
                consolidate_session_memory_async,
                runner.memory_service,
                session,
            )

        logger.info(
            "Completed operator chat turn.",
            extra={
                "event_type": "chat_turn_complete",
                "session_id": session_id,
                "user_id": body.user_id,
                "events_processed": event_count,
            },
        )
        return ChatTurnResponse(
            session_id=session_id,
            response_text="\n".join(final_chunks).strip(),
            events_processed=event_count,
        )
