#!/usr/bin/env python3
"""
run_eval_for_all_events.py

AWX pipeline entry point for the Eval-Investigation stage.

Reads a comma-separated list of triggered event IDs and a scenario ID from
environment variables, then runs the agentic investigation evaluator for each
event ID in sequence.  All failures are logged and the script always exits 0
so that the evaluation stage never blocks downstream teardown.

Environment variables (injected by the AWX role):
    TRIGGERED_EVENT_IDS  Comma-separated Instana event IDs (e.g. "abc,def,ghi")
    SCENARIO_ID          Numeric scenario identifier (e.g. "1", "42")
    INSTANA_URL          Base URL of the Instana SaaS instance
    API_TOKEN            Instana API token (apiToken auth)
    WATSONX_API_KEY      IBM WatsonX API key     (injected by WatsonX credential)
    WATSONX_PROJECT_ID   IBM WatsonX project ID  (injected by WatsonX credential)
    WATSONX_URL          IBM WatsonX endpoint    (injected by WatsonX credential)
    OUTPUT_DIR           Directory for all eval output files (default: ./eval_outputs)
"""

import os
import sys
import logging
from pathlib import Path

# ---------------------------------------------------------------------------
# Ensure sibling packages (prompts/, utils/, common/) are importable.
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent))

from agentic_investigation_evaluator import evaluate_agentic_investigation
from common.config import config
import asyncio
import httpx
import json

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _output_dir() -> str:
    """Return the output directory, creating it if necessary."""
    path = os.environ.get("OUTPUT_DIR", os.path.join(os.path.dirname(__file__), "eval_outputs"))
    os.makedirs(path, exist_ok=True)
    return path


def _ground_truth_path(scenario_id: str) -> str:
    """Return the absolute path to the ground-truth file for *scenario_id*."""
    ground_truth_dir = os.path.join(os.path.dirname(__file__), "ground_truth")
    return os.path.join(ground_truth_dir, f"scenario-{scenario_id}.json")


async def _fetch_investigation(event_id: str, dest_path: str) -> bool:
    """
    Fetch the completed investigation payload from the Instana API and write
    it to *dest_path*.  Returns True on success, False on any error.
    """
    api_url = f"{config.INSTANA_URL}/api/automated-investigation/incidents/{event_id}"
    headers = {
        "Authorization": f"apiToken {config.API_TOKEN}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(api_url, headers=headers)
            response.raise_for_status()
            data = response.json()
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "w") as f:
            json.dump(data, f, indent=2)
        logger.info(f"Fetched investigation for event {event_id} → {dest_path}")
        return True
    except httpx.HTTPStatusError as e:
        logger.error(f"HTTP {e.response.status_code} fetching event {event_id}: {e.response.text}")
    except httpx.RequestError as e:
        logger.error(f"Request error fetching event {event_id}: {e}")
    except Exception as e:
        logger.error(f"Unexpected error fetching event {event_id}: {e}")
    return False


def _run_single_evaluation(event_id: str, scenario_id: str, output_dir: str) -> bool:
    """
    Run the full evaluation pipeline for one event ID.
    Returns True if evaluation completed (even with partial scores), False if
    a hard error prevented any evaluation from running.
    """
    investigation_file = os.path.join(output_dir, "investigation_outputs", f"inc-{scenario_id}-{event_id}.json")
    ground_truth_file = _ground_truth_path(scenario_id)

    # Validate ground truth exists
    if not os.path.exists(ground_truth_file):
        logger.error(f"Ground truth file not found for scenario {scenario_id}: {ground_truth_file}")
        return False

    # Fetch investigation data from Instana API
    print(f"\n{'='*60}")
    print(f"Evaluating event: {event_id}  (scenario: {scenario_id})")
    print(f"{'='*60}")
    success = asyncio.run(_fetch_investigation(event_id, investigation_file))
    if not success:
        logger.error(f"Failed to fetch investigation data for event {event_id}. Skipping.")
        return False

    # Verify file has valid content
    try:
        with open(investigation_file) as f:
            data = json.load(f)
        if not data:
            logger.error(f"Empty investigation file for event {event_id}.")
            return False
    except (json.JSONDecodeError, OSError) as e:
        logger.error(f"Cannot read investigation file for event {event_id}: {e}")
        return False

    # Run transform → optimize → evaluate
    from utils.transform_investigation_data import transform_investigation_json
    from utils.optimize_investigation_data import optimize_investigation_json

    transformed_file = investigation_file.replace(".json", "-transformed.json")
    try:
        transform_investigation_json(investigation_file, transformed_file)
    except Exception as e:
        logger.warning(f"JSON transformation failed for event {event_id}: {e}. Using raw file.")
        transformed_file = investigation_file

    optimized_file = investigation_file.replace(".json", "-optimized.json")
    try:
        optimize_investigation_json(transformed_file, optimized_file)
        eval_input_file = optimized_file
    except Exception as e:
        logger.warning(f"Data optimization failed for event {event_id}: {e}. Using transformed file.")
        eval_input_file = transformed_file

    try:
        evaluate_agentic_investigation(ground_truth_file, eval_input_file)
        return True
    except Exception as e:
        logger.error(f"Evaluation failed for event {event_id}: {e}")
        import traceback
        traceback.print_exc()
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    triggered_ids_raw = os.environ.get("TRIGGERED_EVENT_IDS", "").strip()
    scenario_id = os.environ.get("SCENARIO_ID", "").strip()

    if not triggered_ids_raw:
        print("TRIGGERED_EVENT_IDS is empty — no investigations to evaluate. Exiting cleanly.")
        sys.exit(0)

    if not scenario_id:
        logger.error("SCENARIO_ID environment variable is not set. Cannot locate ground truth.")
        sys.exit(0)  # Non-fatal — do not block teardown

    # Validate config (Instana + WatsonX credentials)
    is_valid, missing = config.validate()
    if not is_valid:
        logger.error(f"Missing required configuration: {', '.join(missing)}. Skipping evaluation.")
        sys.exit(0)  # Non-fatal — do not block teardown

    event_ids = [eid.strip() for eid in triggered_ids_raw.split(",") if eid.strip()]
    output_dir = _output_dir()

    print(f"\n{'='*60}")
    print(f"Eval-Investigation: {len(event_ids)} event(s) to evaluate")
    print(f"Scenario ID : {scenario_id}")
    print(f"Output dir  : {output_dir}")
    print(f"{'='*60}\n")

    succeeded = 0
    failed = 0
    for event_id in event_ids:
        ok = _run_single_evaluation(event_id, scenario_id, output_dir)
        if ok:
            succeeded += 1
        else:
            failed += 1

    print(f"\n{'='*60}")
    print(f"Eval-Investigation complete: {succeeded} succeeded, {failed} failed.")
    print(f"{'='*60}\n")

    # Always exit 0 — evaluation is non-fatal to the pipeline
    sys.exit(0)


if __name__ == "__main__":
    main()
