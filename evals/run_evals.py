"""Automated ADK evaluation harness for Nimbus Commerce Incident & Ops Agent.

Supports two execution modes:
- ``--mode validate``: Offline CI validation verifying the ADK ``EvalSet``
  schema, ``EvalConfig`` thresholds, and tool coverage without network calls.
- ``--mode live``: Invokes ``AgentEvaluator.evaluate(...)`` against Vertex AI
  using the configured golden evalset and threshold file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

from nimbus_ops_agent.observability import configure_logging, get_structured_logger

configure_logging()
logger = get_structured_logger("nimbus_ops_agent.evals")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EVALSET_PATH = REPO_ROOT / "evals" / "nimbus_ops.evalset.json"
DEFAULT_CONFIG_PATH = REPO_ROOT / "evals" / "test_config.json"


def validate_eval_artifacts(
    evalset_path: Path = DEFAULT_EVALSET_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> tuple[EvalSet, EvalConfig]:
    """Validates golden evalset JSON and threshold config against ADK Pydantic models."""
    evalset_payload = json.loads(evalset_path.read_text(encoding="utf-8"))
    config_payload = json.loads(config_path.read_text(encoding="utf-8"))

    eval_set = EvalSet.model_validate(evalset_payload)
    eval_config = EvalConfig.model_validate(config_payload)

    if len(eval_set.eval_cases) < 3:
        raise ValueError("Golden evalset must contain at least 3 test cases.")
    if not eval_config.criteria or "tool_trajectory_avg_score" not in eval_config.criteria:
        raise ValueError("test_config.json must configure tool_trajectory_avg_score threshold.")

    logger.info(
        "Validated ADK golden evaluation dataset and thresholds.",
        extra={
            "event_type": "eval_artifacts_validated",
            "eval_set_id": eval_set.eval_set_id,
            "case_count": len(eval_set.eval_cases),
            "criteria": eval_config.criteria,
        },
    )
    return eval_set, eval_config


async def run_live_evaluation(
    evalset_path: Path = DEFAULT_EVALSET_PATH,
    num_runs: int = 1,
) -> None:
    """Executes the ADK AgentEvaluator against the live configured model backend."""
    validate_eval_artifacts(evalset_path=evalset_path)
    await AgentEvaluator.evaluate(
        agent_module="nimbus_ops_agent",
        eval_dataset_file_path_or_dir=str(evalset_path),
        num_runs=num_runs,
        print_detailed_results=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run or validate the Nimbus Ops ADK golden evaluation suite."
    )
    parser.add_argument(
        "--mode",
        choices=["validate", "live"],
        default="validate",
        help="validate checks schemas offline; live invokes ADK AgentEvaluator.",
    )
    parser.add_argument(
        "--num-runs",
        type=int,
        default=1,
        help="Number of evaluation runs per golden case in live mode.",
    )
    args = parser.parse_args()

    if args.mode == "validate":
        validate_eval_artifacts()
    else:
        asyncio.run(run_live_evaluation(num_runs=args.num_runs))


if __name__ == "__main__":
    main()
