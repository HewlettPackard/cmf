# MAT Framework (Minimum Acceptance Testing)

## Description

The MAT framework validates the essential functionality of CMF before a PR is merged.
It covers cmf-client storage backends and cmf-server API endpoints.
All tests are discovered and run automatically by pytest from a single command.

## Structure

```
test/minimum_acceptance_testing/
├── conftest.py                   # Shared fixtures for client workspace, cmf-server lifecycle, and server reachability
├── config.json                   # All runtime credentials and URLs for every backend
├── helpers.py                   # assert_cmf_success() — detects CMF failure return strings
├── client/
│   ├── test_local.py             # Local storage backend tests
│   ├── test_amazons3.py          # Amazon S3 backend tests
│   ├── test_sshremote.py         # SSH remote backend tests
│   └── test_osdf.py              # OSDF remote backend tests
└── server/
    ├── test_ui_api_endpoints.py  # cmf-server UI REST API validation (HTTP calls to live server)
    └── test_cmfquery_api_endpoint.py # cmf-server CMFQuery REST API validation (HTTP calls to live server)
```

## Prerequisites

### 1. Install CMF
Follow the [CMF installation guide](../../docs/index.md#installation).

### 2. Install test dependencies
```bash
cd cmf
pip install .[test]
```

### 3. Start required external services

#### cmf-server
The MAT framework will **automatically start** cmf-server via docker compose if it is not already running, and stop it when all tests finish. If it is already running, it is reused and left running after tests.

If you prefer to start it manually before running tests:
```bash
cd cmf
docker compose -f docker-compose-server.yml up -d
```

---

## Configuration

Edit `test/minimum_acceptance_testing/config.json` with your environment values:

```json
{
    "cmf_server_url": "http://<host>:80",

    "local_path": "/path/to/local-storage",

    "aws_url": "s3://<bucket-name>",
    "aws_access_key_id": "<aws-access-key-id>",
    "aws_secret_key": "<aws-secret-key>",
    "aws_session_token": "<aws-session-token>",

    "ssh_path": "ssh://<host>/path/to/storage",
    "ssh_user": "<username>",
    "ssh_port": "22",
    "ssh_password": "<password>",

    "osdf_path": "https://<osdf-origin>/repo",
    "osdf_cache": "https://<osdf-director>/",
    "osdf_access_token": "~/.fdp/osdf_token"
}
```

**Required fields per backend:**

| Backend | Required config keys |
|---|---|
| Local | `cmf_server_url`, `local_path` |
| AmazonS3 | `cmf_server_url`, `aws_url`, `aws_access_key_id`, `aws_secret_key`, `aws_session_token` |
| SSH remote | `cmf_server_url`, `ssh_path`, `ssh_user`, `ssh_password` (optional: `ssh_port`, defaults to `22`) |
| OSDF | `cmf_server_url`, `osdf_path`, `osdf_cache`, `osdf_access_token` |

> Note: Set `local_path` to an absolute writable path, for example `/tmp/cmf-mat-local-storage/cmf-data`. 

If any required field is empty, `test_cmf_init_<backend>` will immediately FAIL with: `config.json: '<key>' is not set. Required for <backend> backend.` All downstream tests in that module will then fail with `'cmf' is not configured.`

---

## Running Tests

### Run the full MAT suite (all backends + server)
```bash
cd cmf
python -m pytest test/minimum_acceptance_testing/ -v
```

### Run a single backend
```bash
# Local storage
python -m pytest test/minimum_acceptance_testing/client/test_local.py -v

# Amazon S3
python -m pytest test/minimum_acceptance_testing/client/test_amazons3.py -v

# SSH remote
python -m pytest test/minimum_acceptance_testing/client/test_sshremote.py -v

# OSDF
python -m pytest test/minimum_acceptance_testing/client/test_osdf.py -v
```

### Run only server API tests
```bash
python -m pytest test/minimum_acceptance_testing/server/ -v
```
> Server tests fail if cmf-server is not reachable at the configured URL.

### Run only UI API endpoint tests
```bash
python -m pytest test/minimum_acceptance_testing/server/test_ui_api_endpoints.py -v
```

### Run only CMFQuery API endpoint tests
```bash
python -m pytest test/minimum_acceptance_testing/server/test_cmfquery_api_endpoint.py -v
```

### Run only client tests (all backends)
```bash
python -m pytest test/minimum_acceptance_testing/client/ -v
```

---

## GitHub Actions CI

The `CMF Python CI` workflow runs on pushes to `master`, pull requests targeting
`master`, and manual dispatch. It runs Python lint and library unit tests on
Python 3.9, 3.10, and 3.11; local-backend and server API acceptance tests; MCP
lint and byte-compilation checks; and UI tests and a production build. The
server API tests run with Python 3.10 because the server uses Python 3.10
syntax. The remote-backend acceptance tests still require separate credentials.

```bash
python -m pip install -e ".[test]" flake8 pytest-mock
python -m flake8 cmflib server test --count --select=E9,F63,F7,F82 --show-source --statistics
python -m pytest -q cmflib/tests/
python -m pytest -v test/minimum_acceptance_testing/client/test_local.py test/minimum_acceptance_testing/server/
python -m pip install -r mcp/requirements.txt
python -m flake8 mcp --count --select=E9,F63,F7,F82 --show-source --statistics
python -m compileall -q mcp
npm ci --prefix ui
npm test --prefix ui -- --watchAll=false --passWithNoTests
npm run build --prefix ui
```

Run remote backend acceptance tests separately after configuring
`test/minimum_acceptance_testing/config.json` and the required credentials.

---

## Test Order (all backends follow the same sequence)

Each backend module runs 8 tests in this fixed order:

| # | Test | What it does |
|---|---|---|
| 1 | `test_cmf_init_<backend>` | Initializes CMF with the backend credentials from config.json |
| 2 | `test_cmf_init_show` | Displays the current CMF configuration |
| 3 | `test_script` | Runs `test_script.sh` to create the sample pipeline and `mlmd` file |
| 4 | `test_metadata_push` | Pushes `mlmd` metadata to cmf-server |
| 5 | `test_metadata_pull` | Pulls metadata from cmf-server into `mlmd_pull` |
| 6 | `test_artifact_push` | Pushes artifacts to the configured remote storage |
| 7 | `test_artifact_pull` | Pulls all artifacts from remote storage |
| 8 | `test_artifact_pull_single` | Pulls a single artifact (`data.xml.gz`) from remote storage |

---

## UI API Endpoint Testing (`server/test_ui_api_endpoints.py`)

Tests make HTTP calls to the live running cmf-server. No direct Postgres connection is required.
The UI endpoint tests use the versioned `/api/v1` API base.

| Test | Endpoint | Notes |
|---|---|---|
| `test_read_root` | `GET /` | Health check — expects HTTP 200 |
| `test_display_pipelines` | `GET /api/v1/pipelines` | Expects a list in the standard response data field (may be empty) |
| `test_display_artifact_types` | `GET /api/v1/artifacts/types` | Accepts 200 or 404 (404 when no mlmd pushed yet) |
| `test_display_executions` | `GET /api/v1/pipelines/{pipeline}/stages` then `POST /api/v1/pipelines/{pipeline}/stages/{stage}/executions` | Iterates over all stages; skipped automatically if pipeline has no stages yet |
| `test_display_artifacts` | `GET /api/v1/pipelines/{pipeline}/stages` then `POST /api/v1/pipelines/{pipeline}/stages/{stage}/artifacts` | Iterates over all stages; skipped automatically if pipeline has no stages yet |
| `test_display_artifact_types_by_stage` | `POST /api/v1/pipelines/{pipeline}/stages/{stage}/artifacts/types` | Iterates over all stages; skipped automatically if pipeline has no stages yet |
| `test_display_pipeline_artifacts` | `GET /api/v1/pipelines/{pipeline}/artifacts` | Expects a list in the standard response data field |
| `test_display_pipeline_executions` | `GET /api/v1/pipelines/{pipeline}/executions` | Expects a list in the standard response data field |
| `test_display_pipeline_execution_list` | `GET /api/v1/pipelines/{pipeline}/executions/list` | Expects a list in the standard response data field |
| `test_display_artifact_lineage` | `GET /api/v1/pipelines/{pipeline}/artifacts/lineage` | Validates artifact lineage response |
| `test_display_artifact_execution_lineage` | `GET /api/v1/pipelines/{pipeline}/artifact-executions/lineage` | Validates artifact-execution lineage response |
| `test_display_hierarchical_lineage` | `GET /api/v1/pipelines/{pipeline}/hierarchical-lineage` | Validates hierarchical lineage response |
| `test_display_execution_lineage` | `GET /api/v1/pipelines/{pipeline}/executions/{execution_uuid}/lineage` | Skipped automatically if no execution UUID is found |
| `test_display_execution_python_env` | `GET /api/v1/pipelines/{pipeline}/executions/{execution_uuid}/python-env` | Accepts 200 or 404; skipped automatically if no execution UUID is found |

## CMFQuery API Endpoint Testing (`server/test_cmfquery_api_endpoint.py`)

The CMFQuery endpoint tests validate the REST APIs backed by `CmfQuery`. They use live metadata when it exists and fallback values when a record is absent, so the checks still validate that each route returns the standard API response envelope.

| Area | Method | Endpoint |
|---|---|---|
| Pipelines | GET | `/api/v1/pipelines/names` |
| Pipelines | GET | `/api/v1/pipelines/{pipeline}/id` |
| Pipelines | GET | `/api/v1/pipelines/{pipeline}/json` |
| Pipelines | GET | `/api/v1/pipelines/sync/{last_sync_time}/json` |
| Artifacts | GET | `/api/v1/artifacts` |
| Artifacts | GET | `/api/v1/artifacts/{pipeline}` |
| Artifacts | POST | `/api/v1/artifacts/batch-get` |
| Artifacts | GET | `/api/v1/artifacts/name/{artifact}/dataframe` |
| Artifacts | GET | `/api/v1/artifacts/name/{artifact}` |
| Artifact lineage | GET | `/api/v1/artifacts/name/{artifact}/children` |
| Artifact lineage | GET | `/api/v1/artifacts/name/{artifact}/descendants` |
| Artifact lineage | GET | `/api/v1/artifacts/name/{artifact}/parents` |
| Artifact lineage | GET | `/api/v1/artifacts/name/{artifact}/ancestors` |
| Artifact lineage | GET | `/api/v1/artifacts/id/{artifact_id}/parents` |
| Artifact executions and metrics | GET | `/api/v1/artifacts/name/{artifact}/executions` |
| Artifact executions and metrics | GET | `/api/v1/artifacts/id/{artifact_id}/executions` |
| Artifact executions and metrics | GET | `/api/v1/artifacts/name/{artifact}/parent-executions` |
| Artifact executions and metrics | GET | `/api/v1/artifacts/name/{artifact}/producer-execution` |
| Artifact executions and metrics | GET | `/api/v1/artifacts/metrics/{metrics}` |
| Executions | GET | `/api/v1/executions/stages/name/{stage}/list` |
| Executions | GET | `/api/v1/executions/stages/name/{stage}` |
| Executions | GET | `/api/v1/executions/pipeline/{pipeline}` |
| Executions | GET | `/api/v1/executions/stages/id/{stage_id}` |
| Executions | GET | `/api/v1/executions/id/{execution_id}/artifacts` |
| Execution batches | POST | `/api/v1/executions/batch-get` |
| Execution batches | POST | `/api/v1/executions/batch-summary` |
| Execution batches | POST | `/api/v1/executions/artifacts/batch-get` |
| Execution batches | POST | `/api/v1/executions/parents/batch-get` |
| Execution batches | POST | `/api/v1/executions/ancestors/batch-get` |
| Execution batches | GET | `/api/v1/executions/id/{execution_id}/parents/ids` |
