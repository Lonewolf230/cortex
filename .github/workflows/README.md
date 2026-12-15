# Cortex workflows

Two workflows live here. GitHub runs every `.yaml` file in this folder and ignores this one.

| File | Runs when | What it does |
|---|---|---|
| `ci.yaml` | every push to `main` and every pull request into `main` | tests, frontend build, Docker build |
| `evals.yaml` | only when started by hand (Actions tab, "Run workflow") | the poison eval suite against the real OpenAI API |

## ci.yaml

Three jobs run at the same time, each on its own fresh Ubuntu machine. One failing job does not stop the others.

**backend**
1. Checks out the repository.
2. Installs uv (cached on `uv.lock`) and runs `uv sync --frozen`: the exact locked versions, and an error if `pyproject.toml` and the lock disagree.
3. Starts Postgres, Redis and Weaviate with the repository's own `docker-compose.yaml`, so CI uses the same images, ports and Redis password as local development. It waits for Weaviate's `/v1/.well-known/ready` because that service has no healthcheck.
4. Runs `uv run pytest tests/`.
5. If any step failed, prints the last 100 log lines of the three services.

The tests need no real keys. The `env:` block holds made-up values for the settings that have no default, and `tests/conftest.py` replaces the one OpenAI call the tests would make (the moderation check in `check_input`).

LocalStack is not started. The API still starts without S3, so the tests pass, but uploads are not tested here.

**frontend**: `npm ci`, `npm run lint`, `npm run build` (the build runs `tsc`, so a type error fails it), all inside `web/`.

**images**: `docker build` of the API image and the web image, to catch a broken Dockerfile. Nothing is pushed.

## evals.yaml

Starts the same three services, ingests the poison documents, runs `evals/run.py --suite poison`, and uploads `evals/results/` as an artifact. `run.py` exits with code 1 when any case fails, so the job turns red. Every case calls OpenAI, so it costs money and never runs on its own.

Needs two repository secrets (Settings, Secrets and variables, Actions): `OPENAI_API_KEY` and `TAVILY_API_KEY`.

## Run summary

Each run shows a summary on its own page (Actions tab, click the run), so nobody has to download an artifact. A step writes markdown to the file named by `$GITHUB_STEP_SUMMARY` and GitHub renders it.

- `ci.yaml`, backend job: the pass/fail line of pytest plus every `FAILED` or `ERROR` line. The step has `if: always()`, so it also runs when the tests failed.
- `evals.yaml`: `evals/run.py` writes a table of every case (id, type, pass or FAIL, why it failed) when it sees `GITHUB_STEP_SUMMARY`. Locally the variable is unset and nothing is written. The results file is still uploaded as an artifact for the full detail.

## Reading the `$` and `${{ }}` in the files

There are three different things, evaluated by different programs at different times.

| Written as | Evaluated by | When | Example |
|---|---|---|---|
| `${{ ... }}` | GitHub | before the step starts, text is replaced | `${{ github.workspace }}` becomes `/home/runner/work/cortex/cortex` |
| `$NAME`, `$(...)` | bash on the runner | while the step's script runs | `$VAULT_DIR`, `$i`, `$(seq 1 30)` |
| `${NAME}` inside `docker-compose.yaml` | docker compose | when compose reads the file | `${LOCALSTACK_API_KEY}` |

- `github.ref` is the branch or pull request being tested (`refs/heads/main`, `refs/pull/12/merge`).
- `github.workspace` is the folder the repository was checked out into.
- `secrets.NAME` is a repository secret. GitHub hides its value in logs. Pull requests from forks do not receive secrets.
- Every key under `env:` becomes an environment variable for the steps. That is why bash can read `$VAULT_DIR` and why Python's settings can read `OPENAI_API_KEY`.
- `"$VAULT_DIR"` is quoted so a path with a space cannot split into two arguments.

## concurrency

```yaml
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
```

Runs with the same group name are the same queue. The group is `ci-` plus the branch, so a new push to a branch cancels the older run of that branch that is still going. Different branches have different groups and do not affect each other. It saves runner minutes and avoids waiting on or reading results for a commit that is already outdated. It is not needed for correctness: every job gets its own machine and its own databases, so two runs cannot collide.

## VAULT_DIR

`settings.VAULT_DIR` defaults to a folder on the author's Mac. On the runner that path does not exist, and the Obsidian tools (used by the auth tests) expect the folder to be there. CI points it at `${{ github.workspace }}/ci-vault` and creates it empty with `mkdir -p`. The tests only need an empty vault. The eval scripts set their own throwaway vault (`evals/.vault_tmp`) on top of this.

## Merge protection

To make these checks block a merge: repository Settings, Branches, add a rule for `main`, tick "Require status checks to pass", and select `backend` and `frontend`.
