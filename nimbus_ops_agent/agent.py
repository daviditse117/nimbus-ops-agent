"""Root ADK App and Coordinator Agent for Nimbus Commerce Incident & Ops."""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig, ResumabilityConfig
from google.adk.plugins.global_instruction_plugin import GlobalInstructionPlugin
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.plugins.reflect_retry_tool_plugin import ReflectAndRetryToolPlugin
from google.adk.tools import load_memory
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from nimbus_ops_agent.config import SETTINGS
from nimbus_ops_agent.guardrails import (
    DEFAULT_GENERATE_CONTENT_CONFIG,
    NimbusPolicyGuardrailPlugin,
)
from nimbus_ops_agent.memory import schedule_async_memory_consolidation
from nimbus_ops_agent.observability import configure_logging, configure_tracing
from nimbus_ops_agent.prompts import (
    COORDINATOR_INSTRUCTION,
    GLOBAL_OPERATIONS_CONSTITUTION,
)
from nimbus_ops_agent.sub_agents import (
    action_executor_agent,
    incident_investigation_pipeline,
)

# Initialize structured JSON logging and OpenTelemetry tracing on package import.
configure_logging(SETTINGS)
configure_tracing(SETTINGS)

root_agent = LlmAgent(
    name="nimbus_ops_coordinator",
    model=SETTINGS.models.fast_model,
    description=(
        "Primary operations coordinator for Nimbus Commerce. Routes incident "
        "investigations to the multi-agent triage pipeline and operational "
        "mutations to the HITL-gated action executor."
    ),
    instruction=COORDINATOR_INSTRUCTION,
    generate_content_config=DEFAULT_GENERATE_CONTENT_CONFIG,
    tools=[PreloadMemoryTool(), load_memory],
    sub_agents=[incident_investigation_pipeline, action_executor_agent],
    after_agent_callback=schedule_async_memory_consolidation,
)

app = App(
    name=SETTINGS.app_name,
    root_agent=root_agent,
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=4,
        overlap_size=1,
    ),
    context_cache_config=ContextCacheConfig(
        min_tokens=2048,
        ttl_seconds=1800,
        cache_intervals=10,
    ),
    resumability_config=ResumabilityConfig(is_resumable=True),
    plugins=[
        GlobalInstructionPlugin(
            global_instruction=GLOBAL_OPERATIONS_CONSTITUTION,
            name="nimbus_global_constitution",
        ),
        NimbusPolicyGuardrailPlugin(),
        LoggingPlugin(name="nimbus_adk_logging_plugin"),
        ReflectAndRetryToolPlugin(
            name="nimbus_reflect_retry_plugin",
            max_retries=2,
            throw_exception_if_retry_exceeded=False,
        ),
    ],
)
