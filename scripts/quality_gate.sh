#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NODE_IMAGE="docker.m.daocloud.io/library/node:20"
PYTHON_IMAGE="python:3.13-slim"

echo "[quality] Python lint and syntax"
docker run --rm \
  -v "$ROOT/backend:/backend:ro" -v "$ROOT/ai_service:/ai_service:ro" \
  -v carprice-pip-cache:/root/.cache/pip "$PYTHON_IMAGE" sh -c '
    pip install -q ruff==0.15.9 -i https://pypi.tuna.tsinghua.edu.cn/simple &&
    ruff check --config /backend/pyproject.toml /backend/app /ai_service/app &&
    python -c "import ast,pathlib; files=list(pathlib.Path(\"/backend/app\").rglob(\"*.py\"))+list(pathlib.Path(\"/ai_service/app\").rglob(\"*.py\")); [ast.parse(p.read_text(), filename=str(p)) for p in files]; print(f\"Python syntax: {len(files)} files OK\")"
  '

echo "[quality] Frontend install, lint, typecheck and production build"
docker run --rm -v "$ROOT/frontend:/src:ro" \
  -v carprice-npm-cache:/root/.npm "$NODE_IMAGE" sh -c '
    mkdir -p /quality && cp -a /src/. /quality/ && cd /quality &&
    npm ci --registry=https://registry.npmmirror.com --no-audit --no-fund &&
    npm run lint && npm run typecheck && npm run build
  '
echo "[quality] carprice PASS"
