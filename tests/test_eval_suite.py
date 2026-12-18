"""Pytest harness for the ADK golden evaluation suite."""

from __future__ import annotations

import pytest

from evals.run_evals import run_live_evaluation, validate_eval_artifacts


def test_golden_evalset_and_thresholds_are_valid() -> None:
    eval_set, eval_config = validate_eval_artifacts()
    assert eval_set.eval_set_id == "nimbus_ops_golden_v1"
    assert len(eval_set.eval_cases) == 4
    assert eval_config.criteria["tool_trajectory_avg_score"] >= 0.8
    assert eval_config.criteria["response_match_score"] >= 0.65


@pytest.mark.live_eval
@pytest.mark.asyncio
async def test_live_adk_agent_evaluator() -> None:
    """Runs live ADK AgentEvaluator against Vertex AI when explicitly enabled."""
    await run_live_evaluation(num_runs=1)
