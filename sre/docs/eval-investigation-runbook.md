# Eval-Investigation Runbook

This document covers everything needed to run the agentic investigation evaluation,
both locally via `make` and through the full AWX pipeline.

---

## Overview

The evaluation stage (`Eval-Investigation`) runs after `Poll-Investigation` completes.
It fetches the finished investigation payload from the Instana API, passes it through
a WatsonX LLM judge against a ground truth file, and writes structured results to disk
and optionally to S3.

```
node-trigger-investigation
  └── node-poll-investigation
        ├── node-eval-investigation   ← this stage
        ├── node-prc
        ├── node-remediation
        └── node-recommended-actions
```

### Credential and storage responsibilities

The evaluation stage involves three separate systems. Each has a distinct owner:

```
Python script (run_eval_for_all_events.py)
  ├── Instana API  →  INSTANA_URL, API_TOKEN
  └── WatsonX LLM →  WATSONX_API_KEY, WATSONX_PROJECT_ID, WATSONX_URL
      └── writes output files to OUTPUT_DIR on local disk only — no S3 code

Ansible role (tasks/main.yaml)
  └── S3 upload   →  storage.s3.bucket, storage.s3.endpoint,
                     storage.s3.access_key_id, storage.s3.secret_access_key
      └── reads files from OUTPUT_DIR and uploads them after the script exits
```

S3 credentials are **never passed into the Python script**. The script only writes
files to disk. The Ansible role handles S3 independently.

---

## Files you may need to edit

| File | What it controls |
|------|-----------------|
| `group_vars/runner/credentials.yaml` | WatsonX credentials (and AWS credentials for AWX) |
| `group_vars/runner/instana.yaml` | Instana base URL + API token |
| `group_vars/runner/experiments.yaml` | Which scenarios to run, number of trials |
| `group_vars/all/storage.yaml` | S3 bucket, endpoint, credentials, directory prefix |

---

## Part A — Run locally via `make`

Use this path to test the evaluator against a known event ID without running the
full pipeline.

### A1 — Prerequisites

**Install Ansible AWS collection** (needed for the S3 upload task):
```bash
ansible-galaxy collection install amazon.aws
```

> The Python venv for the eval script is created automatically by the Ansible role
> the first time you run `make eval_investigation`. You do not need to create it manually.

---

### A2 — Configure credentials

All credentials are read from files — no `export` commands needed.

#### Instana — `group_vars/runner/instana.yaml`

```yaml
instana:
  base_url: "https://your-tenant.instana.io"   # ← edit
  application_id: "your-app-id"                # ← optional for eval
  api_token: "your-instana-api-token"           # ← edit
```

The `make` target reads `base_url` and `api_token` directly from this file.

#### WatsonX + AWS — `group_vars/runner/credentials.yaml`

```yaml
credentials:
  aws:
    access_key_id: "your-aws-or-minio-key"       # ← edit (used for S3 upload)
    secret_access_key: "your-aws-or-minio-secret" # ← edit
  watsonx:
    api_key: "your-watsonx-api-key"              # ← edit (used by Python script)
    project_id: "your-watsonx-project-id"        # ← edit
    # url: "https://us-south.ml.cloud.ibm.com"   # optional, this is the default
```

The `make` target reads `api_key` and `project_id` from this file and passes them
as Ansible extra-vars. The Ansible role then injects them into the Python script's
environment as `WATSONX_API_KEY` and `WATSONX_PROJECT_ID`.

The `aws.access_key_id` and `aws.secret_access_key` are used by the Ansible role's
S3 upload task — they never reach the Python script.

---

### A3 — Configure storage (`group_vars/all/storage.yaml`)

#### Option 1 — Skip S3 (outputs stay local only)

```yaml
storage:
  s3:
    bucket: "your-bucket"
    directory: ""          # ← leave empty — S3 upload is skipped automatically
    endpoint: "https://s3.us-east-1.amazonaws.com"
    access_key_id: "your-key"
    secret_access_key: "your-secret"
```

Output files are written to:
```
ITBench-Scenarios/sre/roles/eval_investigation/eval_outputs/
```

#### Option 2 — Upload to AWS S3

```yaml
storage:
  s3:
    bucket: "your-bucket"
    directory: "2025-08-05/16"   # ← set to YYYY-MM-DD/{scenario_number}
    region: "us-east-1"          # ← omit to auto-detect; required for non-us-east-1 buckets
    # no endpoint key → boto3 uses native AWS routing
    access_key_id: "your-aws-access-key-id"
    secret_access_key: "your-aws-secret-access-key"
```

#### Option 3 — Upload to MinIO (local Docker)

```yaml
storage:
  s3:
    bucket: "eval-test"
    directory: "2025-08-05/16"   # ← set to YYYY-MM-DD/{scenario_number}
    endpoint: "http://localhost:9002"
    access_key_id: "minioadmin"
    secret_access_key: "minioadmin"
```

> **MinIO note:** When `endpoint` is set, the role automatically disables the SSE
> encryption header that MinIO does not support. No extra configuration needed.

> **AWS note:** When `endpoint` is absent, the role uses real AWS S3 with default
> SSE-S3 encryption behaviour.

---

### A4 — Run the evaluation

```bash
cd ITBench-Scenarios/sre

make eval_investigation \
  INCIDENT_NUMBER=16 \
  TRIGGERED_EVENT_IDS="your-event-id"
```

For multiple event IDs (comma-separated):
```bash
make eval_investigation \
  INCIDENT_NUMBER=16 \
  TRIGGERED_EVENT_IDS="event-id-1,event-id-2,event-id-3"
```

What the `make` target does internally:
1. Reads `base_url` and `api_token` from `instana.yaml`
2. Reads `api_key` and `project_id` from `credentials.yaml`
3. Passes all of them to `ansible-playbook` as extra-vars
4. The Ansible role creates a Python venv, injects all credentials as environment
   variables, and runs the eval script
5. After the script exits, the role uploads output files to S3 (if `directory` is set)

---

### A5 — Check outputs

**Local files** (always written regardless of S3 config):
```
roles/eval_investigation/eval_outputs/
├── investigation_outputs/
│   ├── inc-16-{eventid}.json               ← raw Instana API response
│   ├── inc-16-{eventid}-transformed.json   ← parsed state array
│   └── inc-16-{eventid}-optimized.json     ← token-reduced eval input
└── evaluation_results/
    ├── inc-16-{eventid}.json               ← LLM judgment per event
    ├── aggregate_evaluations.jsonl          ← all results appended (one line per event)
    └── aggregate_evaluations.csv           ← same data as CSV
```

**S3** (only if `storage.s3.directory` is non-empty):
```
s3://{bucket}/{directory}/eval_investigation/
├── investigation_outputs/...
└── evaluation_results/...
```

Verify S3 upload:
```bash
# MinIO
aws s3 ls s3://your-bucket/2025-08-05/16/eval_investigation/ --recursive \
  --endpoint-url http://localhost:9002

# AWS S3
aws s3 ls s3://your-bucket/2025-08-05/16/eval_investigation/ --recursive
```

---

## Part B — Run through AWX pipeline

Use this path for production runs. The evaluation node runs automatically as
part of every scenario workflow after investigations complete.

### B1 — One-time AWX setup

This only needs to be done once (or after credentials change).

#### Step 1 — Edit `group_vars/runner/credentials.yaml`

```yaml
credentials:
  aws:
    access_key_id: "your-aws-access-key-id"
    secret_access_key: "your-aws-secret-access-key"
  watsonx:
    api_key: "your-watsonx-api-key"
    project_id: "your-watsonx-project-id"
    # url: "https://us-south.ml.cloud.ibm.com"   # optional
```

In AWX, WatsonX credentials are stored as an encrypted AWX credential (type `WatsonX`)
and injected into the job runner environment as `WATSONX_API_KEY`, `WATSONX_PROJECT_ID`,
`WATSONX_URL`. The AWS credential is similarly stored as an `Amazon Web Services`
credential type and used by the S3 upload task.

#### Step 2 — Edit `group_vars/all/storage.yaml`

For AWS S3:
```yaml
storage:
  s3:
    bucket: "your-prod-bucket"
    directory: ""    # ← always leave empty — set dynamically at launch time
    # no endpoint key for real AWS S3
```

For MinIO:
```yaml
storage:
  s3:
    bucket: "your-bucket"
    directory: ""    # ← always leave empty
    endpoint: "http://your-minio-host:9000"
    access_key_id: "your-key"
    secret_access_key: "your-secret"
```

> **Important:** Always leave `directory: ""` in `storage.yaml` for AWX runs.
> The directory is set automatically to `YYYY-MM-DD/{scenario_number}` at
> workflow launch time. If you hardcode a value here it will be overridden anyway
> because the workflow passes `storage` as an extra_var at launch time.

#### Step 3 — Edit `group_vars/runner/experiments.yaml`

```yaml
experiments:
  scenarios:
    - 16    # ← list every scenario number you want to evaluate
    - 1
    - 20
  trials: 1
```

#### Step 4 — Register everything in AWX

```bash
cd ITBench-Scenarios/sre
make -f Makefile.runner configure_awx_pipeline
```

This creates / updates in AWX:
- `WatsonX` credential type (defines the 3 env var injections)
- `WatsonX` credential (stores your actual keys, encrypted)
- `Eval-Investigation` job template
- All `Scenario-N-Incident-Management` workflows with the `node-eval-investigation`
  node wired in after `node-poll-investigation`

Re-run this command any time you change credentials or add new scenarios.

---

### B2 — Launch the full pipeline

```bash
cd ITBench-Scenarios/sre
make -f Makefile.runner launch_full_workflow
```

This launches one `Scenario-N-Incident-Management` workflow per scenario in
`experiments.yaml`. Each workflow runs the complete sequence:

```
disable-alerts → deploy → enable-alerts → inject-faults → wait
  → trigger-investigation → poll-investigation
      ├── eval-investigation  ← uploads to s3://bucket/YYYY-MM-DD/{scenario}/eval_investigation/
      ├── prc
      ├── remediation
      └── recommended-actions
          → remove-faults → disable-alerts → undeploy
```

The S3 directory for each scenario run is set automatically:
```
storage.s3.directory = YYYY-MM-DD/{scenario_number}
```

---

### B3 — Launch just the eval node on AWX (without re-running the full pipeline)

Use this when you already have completed event IDs and want to re-evaluate without
re-running the entire scenario.

**Via AWX UI:**
1. Go to **Templates → Eval-Investigation**
2. Click **Launch**
3. Attach the **WatsonX** credential when prompted (provides `WATSONX_*` env vars)
4. In the extra variables prompt enter:

```yaml
incident_id: "16"
base_url: "https://your-tenant.instana.io"
instana_api_token: "your-token"
triggered_event_ids: "your-event-id"
storage:
  s3:
    bucket: "your-bucket"
    directory: "2025-08-05/16"
    endpoint: "http://your-minio-host:9000"   # omit for real AWS
    access_key_id: "your-key"                 # omit for real AWS (comes from AWS credential)
    secret_access_key: "your-secret"          # omit for real AWS
```

**Via AWX CLI:**
```bash
awx job_templates launch \
  --name "Eval-Investigation" \
  --credentials "WatsonX" \
  --extra_vars '{
    "incident_id": "16",
    "base_url": "https://your-tenant.instana.io",
    "instana_api_token": "your-token",
    "triggered_event_ids": "your-event-id",
    "storage": {
      "s3": {
        "bucket": "your-bucket",
        "directory": "2025-08-05/16",
        "endpoint": "http://your-minio-host:9000"
      }
    }
  }' \
  --monitor
```

---

### B4 — Check outputs in S3 after an AWX run

```bash
# MinIO
aws s3 ls s3://your-bucket/ --recursive --endpoint-url http://your-minio-host:9000 \
  | grep eval_investigation

# AWS S3
aws s3 ls s3://your-bucket/ --recursive | grep eval_investigation
```

Expected structure:
```
2025-08-05/16/eval_investigation/investigation_outputs/inc-16-{eventid}.json
2025-08-05/16/eval_investigation/investigation_outputs/inc-16-{eventid}-transformed.json
2025-08-05/16/eval_investigation/investigation_outputs/inc-16-{eventid}-optimized.json
2025-08-05/16/eval_investigation/evaluation_results/inc-16-{eventid}.json
2025-08-05/16/eval_investigation/evaluation_results/aggregate_evaluations.jsonl
2025-08-05/16/eval_investigation/evaluation_results/aggregate_evaluations.csv
```

---

## Part C — Understanding the evaluation output

Each `inc-{scenario}-{eventid}.json` in `evaluation_results/` contains:

```json
{
  "incident_id": "9_Fh7rbnR_2vSlrq7pmt-w",
  "scenario_id": "scenario-16",
  "localization_score": "Exact Match",
  "mechanism_specificity": "Precise",
  "propagation_score": 0.75,
  "propagation_total_ground_truth_entities": 4,
  "propagation_correctly_identified_entities": ["entity-a", "entity-b", "entity-c"],
  "propagation_missed_entities": ["entity-d"],
  "propagation_false_positives": [],
  "reasoning_quality": "Solid",
  "hallucination_details": "",
  "summary_analysis": "The agent correctly identified...",
  "missing_critical_details": []
}
```

| Field | Values | Meaning |
|-------|--------|---------|
| `localization_score` | `Exact Match`, `Proximate Match`, `Broad Match`, `Mismatch` | Did the agent find the right root cause entity? |
| `mechanism_specificity` | `Precise`, `Symptomatic`, `Incorrect` | Did the agent identify the technical failure mechanism? |
| `propagation_score` | `0.0` – `1.0` | Fraction of propagation chain correctly identified (penalties for false positives) |
| `reasoning_quality` | `Solid`, `Flawed Logic`, `Hallucinated` | Was the evidence cited real and correctly reasoned? |

The `aggregate_evaluations.csv` contains one row per evaluated event and can be
opened directly in Excel or any spreadsheet tool for cross-scenario analysis.

---

## Part D — Credential flow summary

| Credential | Local `make` source | AWX source |
|------------|--------------------|-----------:|
| `INSTANA_URL` | `instana.yaml` → Makefile `--extra-vars` | workflow node `extra_data` |
| `API_TOKEN` | `instana.yaml` → Makefile `--extra-vars` | workflow node `extra_data` |
| `WATSONX_API_KEY` | `credentials.yaml` → Makefile `--extra-vars` → Ansible var | AWX `WatsonX` credential → env var |
| `WATSONX_PROJECT_ID` | `credentials.yaml` → Makefile `--extra-vars` → Ansible var | AWX `WatsonX` credential → env var |
| `WATSONX_URL` | `credentials.yaml` (optional) or default | AWX `WatsonX` credential → env var |
| S3 `access_key` | `storage.yaml` → Ansible `s3_object` task | AWX `AWS` credential → env var |
| S3 `secret_key` | `storage.yaml` → Ansible `s3_object` task | AWX `AWS` credential → env var |

> The Python script only ever sees `INSTANA_URL`, `API_TOKEN`, `WATSONX_*`, and
> `OUTPUT_DIR`. S3 credentials are never passed into the script.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `Missing required configuration: WATSONX_API_KEY` | `credentials.yaml` missing `watsonx:` block | Add `watsonx.api_key` and `watsonx.project_id` to `credentials.yaml` |
| `Permission denied accessing bucket` | Wrong S3 credentials | Check `access_key_id` / `secret_access_key` in `storage.yaml` |
| `KMS not configured` | MinIO rejects SSE header | Ensure `endpoint` is set in `storage.yaml` — role auto-disables SSE when endpoint is present |
| `stop_reason: max_tokens` | LLM truncated before producing JSON | Set `LLM_MAX_NEW_TOKENS=8192` as env var or increase default in `common/config.py` |
| `Failed to parse LLM response` | LLM output in prose, no JSON block | Model using old generation API — `use_chat_api: True` must be set in `get_model()` |
| S3 upload silently skipped | `storage.s3.directory` is empty | Set `directory: "YYYY-MM-DD/scenario"` in `storage.yaml` for local testing |
| `Recursive loop detected in template` | `storage` passed through role `vars:` | Fixed — role reads `storage` directly from inventory scope, not via `vars:` |
| `base_url` assertion fails | `instana.yaml` has empty values | Fill in `base_url` and `api_token` in `group_vars/runner/instana.yaml` |
| `encrypt: false` / `encryption_mode` error | Wrong `amazon.aws` collection version | Use `encrypt: false` parameter — confirmed working with boto3 1.42+ |
