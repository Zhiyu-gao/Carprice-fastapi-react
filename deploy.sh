#!/usr/bin/env bash
# Safe manual deploy for Carprice. For production, pushing main triggers /data/ci/pipeline.sh.
set -euo pipefail
cd "$(dirname "$0")"

echo "[deploy] build images"
docker compose build backend ai_service frontend frontend_mobile

echo "[deploy] start services"
docker compose up -d backend ai_service frontend frontend_mobile
docker compose up -d nginx

echo "[deploy] health checks"
for url in "http://127.0.0.1/" "http://127.0.0.1/api/health" "http://127.0.0.1/ai/health"; do
  for i in $(seq 1 30); do
    code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "$url" || true)"
    if [ "$code" = "200" ]; then
      echo "  OK $url"
      break
    fi
    if [ "$i" = "30" ]; then
      echo "  FAIL $url (last HTTP $code)"
      exit 1
    fi
    sleep 2
  done
done

if [ "${RUN_TESTS:-0}" = "1" ]; then
  echo "[deploy] API regression tests"
  python3 -m pytest -q tests
fi

echo "[deploy] done"
