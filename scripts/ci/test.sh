#!/usr/bin/env bash
# Run the Carprice automated test suite (API + permissions + flows).
set -euo pipefail
cd "$(dirname "$0")/../.."
export CARPRICE_BASE_URL="${CARPRICE_BASE_URL:-http://127.0.0.1}"
exec /usr/bin/python3 -m pytest -q tests "$@"