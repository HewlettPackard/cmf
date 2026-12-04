# GitHub Actions CI

The **CMF Python CI** workflow runs automated checks for CMF whenever a
contribution is proposed or changes are pushed to `master`. Its goal is to
catch Python, server, MCP, and UI test/build failures before code is merged.

## When it runs

- On every push to `master`.
- For pull requests whose target branch is `master`.
- Manually, using **Run workflow** in the repository's Actions tab.

## What it checks

| Check | Environment | What it does |
|---|---|---|
| Python lint and library tests | Python 3.10 and 3.11 | Installs CMF test dependencies, runs the configured flake8 error checks, tests `cmflib/tests/`, and uploads JUnit and coverage reports. Each Python version runs as a separate matrix job. |
| Security scans | Python 3.10 | Runs Bandit against changed Python files for high-severity findings and audits the library, server, and MCP dependencies with pip-audit. |
| Documentation build | Python 3.10 | Builds the MkDocs site with strict mode to fail on documentation warnings. |
| MAT: local client and server API | Python 3.10 | Builds and starts the Docker Compose server stack, runs the local-backend acceptance tests and server API tests, and reports Docker logs on failure. |
| MCP server checks | Python 3.10 | Installs `mcp/requirements.txt`, runs flake8 checks, and byte-compiles `mcp/`. |
| UI tests and production build | Node.js 18 | Installs the locked UI dependencies, runs available Jest tests, and builds the production UI. |

The server API tests use Python 3.10 because the server code requires Python
3.10 syntax. The workflow runs the local storage backend; Amazon S3, SSH, and
OSDF acceptance tests are not included because they require external
credentials and services. The MAT job builds and starts the server Docker
Compose stack, including its server, UI, MCP, nginx, and TensorBoard images.

## Reproduce checks locally

Run commands from the repository root. Python commands should use the version
shown for that check.

### Python library (Python 3.10 or 3.11)

```bash
python -m pip install -e ".[test]" pytest-mock flake8
python -m flake8 cmflib server test --count --select=E9,F63,F7,F82 --show-source --statistics
python -m pip install pytest-cov
python -m pytest -q cmflib/tests/ --cov=cmflib --cov-report=term-missing --cov-report=xml
```

### Security scans (Python 3.10)

```bash
python -m pip install -e ".[test]" pytest-mock bandit pip-audit
bandit -lll path/to/changed_file.py
pip-audit --local
pip-audit -r server/requirements.txt
pip-audit -r mcp/requirements.txt
```

The workflow scans only Python files changed in the pull request (or push) so
existing findings elsewhere in the codebase do not block unrelated changes.

### Documentation build (Python 3.10)

```bash
python -m pip install -r docs/requirements.txt
mkdocs build --strict --theme material --site-dir /tmp/cmf-docs-site
```

### MAT: local backend and server API (Python 3.10)

```bash
python -m pip install -e ".[test]" pytest-mock
python -m pytest -v \
  test/minimum_acceptance_testing/client/test_local.py \
  test/minimum_acceptance_testing/server/
```

The MAT setup reads
`test/minimum_acceptance_testing/config.json`. For a local run, set a reachable
`cmf_server_url` and a writable `local_path`. The test fixtures can start the
Docker Compose server when it is not already running. The example pipeline also
needs a Git author identity; configure one in the repository before running:

```bash
git config user.name "CMF test runner"
git config user.email "cmf-test@example.com"
```

### MCP server (Python 3.10)

```bash
python -m pip install flake8
python -m pip install -r mcp/requirements.txt
python -m flake8 mcp --count --select=E9,F63,F7,F82 --show-source --statistics
python -m compileall -q mcp
```

### UI (Node.js 18)

```bash
npm ci --prefix ui
npm test --prefix ui -- --watchAll=false --passWithNoTests
npm run build --prefix ui
```

## Test reports

The Python library job uploads JUnit and coverage reports, and the MAT job
uploads its JUnit report. Open a completed workflow run, select **Artifacts**,
and download the report bundle for the job you want to inspect. If a job fails,
open its log to find the failing command; the MAT job also prints Docker
Compose logs on failure.

For running the complete MAT suite or configuring remote backends, see the
[MAT testing guide](../../test/minimum_acceptance_testing/README.md).
