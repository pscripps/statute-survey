#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ -x "$ROOT/.venv/bin/pytest" ]; then
  exec "$ROOT/.venv/bin/pytest" tests -q
fi
if [ -x "$ROOT/.venv/bin/python" ]; then
  exec "$ROOT/.venv/bin/python" -m unittest discover -s tests
fi
exec python3 -m unittest discover -s tests
