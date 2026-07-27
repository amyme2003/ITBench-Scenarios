#!/usr/bin/env python3
import os
import sys
import time
import requests
from dotenv import load_dotenv

load_dotenv()

# -------------------------------
# Configuration from environment
# -------------------------------
BASE_URL = os.getenv("BASE_URL")
TOKEN = os.getenv("TOKEN")
TRIGGERED_EVENT_IDS = os.getenv("TRIGGERED_EVENT_IDS", "")

if not BASE_URL or not TOKEN:
    print("Missing required environment variables: BASE_URL or TOKEN")
    sys.exit(1)

HEADERS = {"Authorization": f"apiToken {TOKEN}"}

INITIAL_DELAY_S = 600    # 10 minutes initial wait before first poll
POLL_INTERVAL_S = 60     # 1 minute between polls
HARD_STOP_S     = 900    # 15 minutes total budget (initial delay + polling combined)


# -------------------------------
# Core functions
# -------------------------------
def check_investigation(event_id):
    """
    GET /api/automated-investigation/incidents/{eventId}
    Returns True if investigation is complete (200), False otherwise.
    """
    url = f"{BASE_URL}/api/automated-investigation/incidents/{event_id}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code == 200:
            return True
        if resp.status_code == 404:
            return False
        print(f"WARNING: Unexpected status {resp.status_code} for event {event_id} — will retry.")
        return False
    except requests.exceptions.RequestException as e:
        print(f"WARNING: Request error checking event {event_id}: {e} — will retry.")
        return False


# -------------------------------
# Main logic
# -------------------------------
def main():
    if not TRIGGERED_EVENT_IDS.strip():
        print("TRIGGERED_EVENT_IDS is empty — no investigations to poll. Exiting.")
        sys.exit(0)

    event_ids = [eid.strip() for eid in TRIGGERED_EVENT_IDS.split(",") if eid.strip()]
    print(f"Polling investigation status for {len(event_ids)} event(s): {event_ids}")

    # Calculate how much of the budget is left for polling after the initial delay
    poll_budget_s = max(0, HARD_STOP_S - INITIAL_DELAY_S)

    initial_delay = min(INITIAL_DELAY_S, HARD_STOP_S)
    print(f"Waiting {initial_delay}s before first poll ...")
    time.sleep(initial_delay)

    pending = set(event_ids)
    completed = set()
    poll_start = time.time()
    attempt = 0

    while pending:
        elapsed = time.time() - poll_start
        if elapsed >= poll_budget_s:
            print(f"\nHard stop reached — poll budget of {poll_budget_s}s exhausted.")
            break

        attempt += 1
        print(f"\n--- Poll attempt {attempt} (poll elapsed: {int(elapsed)}s / {poll_budget_s}s) ---")

        for event_id in list(pending):
            print(f"Checking event {event_id} ...")
            if check_investigation(event_id):
                print(f"  ✓ Investigation complete for event {event_id}.")
                completed.add(event_id)
                pending.discard(event_id)
            else:
                print(f"  ⏳ Investigation still in progress for event {event_id}.")

        if pending:
            remaining = poll_budget_s - elapsed
            if remaining <= 0:
                break
            sleep_time = min(POLL_INTERVAL_S, remaining)
            print(f"Sleeping {int(sleep_time)}s before next poll ...")
            time.sleep(sleep_time)

    # Summary
    print(f"\n=== Polling Summary ===")
    print(f"Completed ({len(completed)}): {sorted(completed) if completed else 'none'}")
    if pending:
        print(f"Timed out — did not complete ({len(pending)}): {sorted(pending)}")
        print("Continuing to next pipeline stages.")
    else:
        print("All investigations completed successfully.")

    sys.exit(0)


if __name__ == "__main__":
    main()
