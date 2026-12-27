#!/usr/bin/env sh
# Quick setup and environment check for web-test on macOS / Linux.
# Default mode only diagnoses requirements and runs `webtest.py doctor`.
# Pass --install to install @playwright/cli@0.1.27 globally via npm.
set -eu

PINNED="@playwright/cli@0.1.27"
MIN_NODE_MAJOR=22
RECOMMENDED_NODE_MAJOR=26
DO_INSTALL=0

for arg in "$@"; do
  case "$arg" in
    --install) DO_INSTALL=1 ;;
    -h|--help)
      echo "Usage: sh scripts/setup.sh [--install]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PY=""
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  echo "[FAIL] Python 3.10+ not found on PATH" >&2
  exit 1
fi

"$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "[FAIL] Python 3.10+ is required ($($PY --version 2>&1))" >&2
  exit 1
}
echo "[ok] $($PY --version 2>&1)"

if ! command -v node >/dev/null 2>&1; then
  echo "[FAIL] Node.js ${MIN_NODE_MAJOR}+ (node > 25) not found on PATH" >&2
  exit 1
fi
NODE_VER="$(node --version)"
NODE_MAJOR="$(printf '%s' "$NODE_VER" | sed 's/^v//' | cut -d. -f1)"
if [ "${NODE_MAJOR:-0}" -lt "$MIN_NODE_MAJOR" ]; then
  echo "[FAIL] Node.js $NODE_VER found; ${MIN_NODE_MAJOR}+ is required (${RECOMMENDED_NODE_MAJOR}+ recommended)" >&2
  exit 1
elif [ "${NODE_MAJOR:-0}" -lt "$RECOMMENDED_NODE_MAJOR" ]; then
  echo "[warn] node $NODE_VER (LTS supported; Node.js ${RECOMMENDED_NODE_MAJOR}+ is recommended)"
else
  echo "[ok] node $NODE_VER"
fi

if ! command -v playwright-cli >/dev/null 2>&1; then
  if [ "$DO_INSTALL" -eq 1 ]; then
    echo "[info] Installing $PINNED globally..."
    npm install -g "$PINNED"
  else
    echo "[info] Global playwright-cli not found (optional speed boost)."
    echo "       To install: npm install -g $PINNED  (or re-run: sh scripts/setup.sh --install)"
  fi
fi

exec "$PY" -B "$SCRIPT_DIR/webtest.py" doctor
