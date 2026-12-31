# Engineering and deployment

## Local verification

Run the same blocking source gate used by CI:

```bash
bash scripts/quality_gate.sh
```

Run the API regression suite while the application is running:

```bash
python3 -m pytest -q tests
```

The quality gate uses containers and a clean copy of the source. It does not rely on
host `node_modules`, host Python packages, or an already-built frontend.

## Deployment

Pushing `main` to GitHub (`git push origin main`) triggers the `Deploy to R7000` GitHub Actions workflow. The repository-level self-hosted runner on R7000 invokes `/data/ci/deploy.sh <project>`, which fetches `main` from GitHub, acquires the per-project lock, skips already-deployed commits, and runs `/data/ci/pipeline.sh`.
The pipeline uses a per-project lock and performs these steps in order:

1. Blocking quality gate: Python ruff + syntax check, frontend lint + typecheck + production build, mobile lint + typecheck + Expo web export (`scripts/quality_gate.sh`).
2. A consistent database backup for word-pk before migrations can run.
3. Docker image builds for `backend`, `ai_service`, `frontend`, and `frontend_mobile` without replacing running containers.
4. Container startup and HTTP health checks (`/`, `/api/health`, `/ai/health`).
5. The complete post-deploy API regression suite.

A quality or image-build failure leaves the current deployment untouched. A startup,
health, or post-deploy test failure checks out the previous Git commit, rebuilds it,
and verifies its health. Databases are never automatically rolled back because doing
so could delete new user data; backups are retained for manual recovery.

Status: `/data/ci/status/carprice.status`
Logs: `/data/ci/logs/`
JUnit reports: `/data/ci/reports/`

## Configuration and secrets

Keep secrets only in the server-side `.env` file with mode `600`. Never commit API
keys, JWT signing keys, database passwords, or production cookies. Demo credentials
shown in the UI are intentionally separate from internal signing credentials.

## Health endpoints

- Backend: `GET /api/health` (via Nginx) / `GET :8000/health` (localhost only)
- AI service: `GET /ai/health` (via Nginx) / `GET :8080/health` (localhost only)
- Debug config (no secrets): `GET /ai/debug/config`

## Manual deployment

```bash
bash deploy.sh                 # build, start, health-check
RUN_TESTS=1 bash deploy.sh     # also run API regression tests
```

## Port exposure

Only Nginx binds `0.0.0.0:80/443`. MySQL, Redis, MongoDB, Qdrant, backend, AI service and ClickHouse ports bind `127.0.0.1` only for host-side debugging. Container logs use json-file rotation (20 MB × 5).
