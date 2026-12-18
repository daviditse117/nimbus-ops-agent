"""Unit tests for persistent sessions, async memory, model routing, and secrets."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from google.adk.events.event import Event
from google.adk.sessions import DatabaseSessionService, Session
from google.genai import types

from nimbus_ops_agent.agent import app, root_agent
from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.memory import (
    SqlitePersistentMemoryService,
    build_session_service,
    schedule_async_memory_consolidation,
)
from nimbus_ops_agent.runtime import fastapi_app
from nimbus_ops_agent.secrets import SecretManagerClient
from nimbus_ops_agent.sub_agents import (
    action_executor_agent,
    remediation_critic_agent,
    remediation_drafter_agent,
    telemetry_analyst_agent,
)


def test_app_wiring_and_strategic_model_routing() -> None:
    assert app.root_agent is root_agent
    assert app.events_compaction_config is not None
    assert app.events_compaction_config.compaction_interval == 4
    assert app.context_cache_config is not None
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True
    assert len(app.plugins) >= 4

    # Verify Flash vs. Pro strategic routing split.
    assert telemetry_analyst_agent.model == SETTINGS.models.fast_model
    assert action_executor_agent.model == SETTINGS.models.fast_model
    assert remediation_drafter_agent.model == SETTINGS.models.reasoning_model
    assert remediation_critic_agent.model == SETTINGS.models.reasoning_model
    assert SETTINGS.models.fast_model != SETTINGS.models.reasoning_model


def test_persistent_database_session_service_factory(tmp_path: Path) -> None:
    db_file = tmp_path / "sessions.db"
    custom_settings = SETTINGS.__class__(
        **{
            **SETTINGS.__dict__,
            "session_db_url": f"sqlite+aiosqlite:///{db_file}",
            "vertex_agent_engine_id": "",
        }
    )
    svc = build_session_service(custom_settings)
    assert isinstance(svc, DatabaseSessionService)


@pytest.mark.asyncio
async def test_async_memory_consolidation_persists_scrubbed_memories(
    tmp_path: Path,
) -> None:
    memory_db = tmp_path / "memory.db"
    memory_service = SqlitePersistentMemoryService(db_path=str(memory_db))

    event = Event(
        author="user",
        content=types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text="Checkout INC-2026-1001 rollback verified by alice@example.com."
                )
            ],
        ),
    )
    session = Session(
        id="sess-mem-01",
        app_name="nimbus_ops_agent",
        user_id="sre-01",
        events=[event],
    )
    callback_ctx = SimpleNamespace(
        _invocation_context=SimpleNamespace(
            memory_service=memory_service,
            session=session,
        )
    )

    await schedule_async_memory_consolidation(callback_ctx)
    # Yield to allow the background asyncio task to persist to SQLite.
    await asyncio.sleep(0.15)

    search_res = await memory_service.search_memory(
        app_name="nimbus_ops_agent",
        user_id="sre-01",
        query="checkout rollback INC-2026-1001",
    )
    assert len(search_res.memories) == 1
    stored_text = search_res.memories[0].content.parts[0].text
    assert "INC-2026-1001" in stored_text
    assert "alice@example.com" not in stored_text
    assert "[REDACTED_EMAIL]" in stored_text


def test_secret_manager_client_reads_secret_payload() -> None:
    sm_settings = SETTINGS.__class__(
        **{
            **SETTINGS.__dict__,
            "use_secret_manager": True,
            "secret_manager_project_id": "synthetic-project",
        }
    )
    client = SecretManagerClient(settings=sm_settings)
    mock_gcp = MagicMock()
    mock_gcp.access_secret_version.return_value = SimpleNamespace(
        payload=SimpleNamespace(data=b"https://pager.nimbus-commerce.example/hook")
    )
    client._client = mock_gcp

    value = client.get_pager_webhook_url()
    assert value == "https://pager.nimbus-commerce.example/hook"
    mock_gcp.access_secret_version.assert_called_once()


def test_fastapi_healthz_includes_security_headers() -> None:
    with TestClient(fastapi_app) as client:
        resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
