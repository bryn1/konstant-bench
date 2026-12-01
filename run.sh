#!/usr/bin/env bash
# bench-pro entry point. Examples:
#   ./run.sh cell --dataset humaneval --tasks HumanEval/0,HumanEval/2 --arm konstant --n 2 --out results/smoke
#   ./run.sh report --results results/smoke/results.jsonl --out results/smoke
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -x "$PY" ] || { echo "venv missing: python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2; exit 1; }
CMD=${1:-help}; shift || true
case "$CMD" in
  cell)   exec "$PY" -m benchpro.run_cell "$@";;
  report) exec "$PY" -m benchpro.report "$@";;
  test)   exec "$PY" -m pytest tests -q "$@";;
  help|*) sed -n '2,5p' "$0"; exit 0;;
esac
