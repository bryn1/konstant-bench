#!/usr/bin/env bash
# Self-heal for the bench-pro v030 flash-next campaign.
# Changes from v020 (see docs/bench-pro-v030-findings.md):
#   1. DoD: file-existence probe replaces grep-for-token (83% UNMET misalignment fix)
#   2. Env triage: probe env before dispatch (--triage flag, finding 2)
#   3. Empty-patch hint: prior-empty flag in build_brief (finding 3)
#   BRIEF_VERSION="v030" stamped on every row for analysis.
# Cron:
#   */5 * * * * flock -n /home/claudecode/bench-pro/.ensure-konstant-flash-v030.lock bash /home/claudecode/bench-pro/ensure_konstant_flash_v030.sh
#   @reboot     flock -n /home/claudecode/bench-pro/.ensure-konstant-flash-v030.lock bash /home/claudecode/bench-pro/ensure_konstant_flash_v030.sh
set -euo pipefail
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
EP=${EP:-/home/claudecode/bench-pro/results/konstant_on/flash_v030}
# Twin: shared with v020 twin (same installed konstant version; twin is pinned per .built marker)
# If you want a fresh twin (new konstant release), change TW and delete the .built marker.
TW_DEF=/home/claudecode/bench-pro-konstant/flash_v020
TW=$(cat "$EP/.konstant_ws" 2>/dev/null || echo "$TW_DEF")
BOARD_PORT=$(grep -oP '(?<=^port = )[0-9]+' "$TW/konstant.toml" 2>/dev/null || echo 8481)
ROWS=$EP/rows.jsonl
# Subset: v030 targets the same 100-instance set as v020 (--subset-file)
TARGET=100
SUBSET_FILE=/home/claudecode/bench-pro/results/subset_ids_100.txt
SUBSET_ARG="--subset-file $SUBSET_FILE"

if [ "${ENSURE_NO_LAUNCH:-0}" = "1" ]; then
  mkdir -p "$EP"; echo "$(date -Is) ensure: ENSURE_NO_LAUNCH=1 — checks-only tick" >> "$EP/ensure.log"; exit 0
fi

dead(){ ! kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
rows(){ if [ -f "$1" ]; then grep -c '"status": "ok"' "$1" 2>/dev/null || true; else echo 0; fi; }

mkdir -p "$EP"
echo "$(date -Is) ensure: tick rows=$(rows "$ROWS") pool=$(cat "$EP/campaign.pid" 2>/dev/null || echo none)$(dead "$EP/campaign.pid" && echo ' [dead]' || echo ' [alive]')" >> "$EP/ensure.log"

# Node dir for PATH (from twin machinery.json — same logic as v020)
ND=$(KWS="$TW" /home/claudecode/bench-pro/.venv/bin/python -c "
import json, os
from pathlib import Path
f = json.loads((Path(os.environ['KWS']) / 'var' / 'machinery.json').read_text())['programs']['dsh']['files']
print(str(next(Path(p) for p in f if '/bin/node' in p).parent))
" 2>/dev/null || true)
[ -n "$ND" ] && [ -x "$ND/node" ] && export PATH="$TW/bin-local:$ND:$PATH"

# Board liveness (same as v020)
if ! "$TW/bin/konstant" project list >/dev/null 2>&1; then
  squatter=$(ss -tlnp 2>/dev/null | grep ":$BOARD_PORT " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1)
  [ -n "$squatter" ] && { kill -TERM "$squatter" 2>/dev/null; sleep 2; }
  PATH="$TW/bin-local:$PATH" "$TW/bin/konstant" board start >> "$EP/ensure.log" 2>&1 || true
fi

# Stale-code guard
if ! dead "$EP/campaign.pid"; then
  pid=$(cat "$EP/campaign.pid")
  sha_now=$(git -C /home/claudecode/bench-pro rev-parse HEAD 2>/dev/null || true)
  sha_run=$(cat "$EP/campaign.sha" 2>/dev/null || true)
  if [ "$sha_run" != "$sha_now" ] && ! pgrep -f "$TW.*[t]ask run" >/dev/null; then
    echo "$(date -Is) ensure: stale pool pid=$pid, QUIESCENT — kill+refire" >> "$EP/ensure.log"
    kill -TERM "$pid" 2>/dev/null; sleep 3
  fi
fi

# Launch guard
if [ ! -f "$EP/.budget_stopped" ] && [ ! -f "$EP/.gate_blocked" ] && \
   [ "$(rows "$ROWS")" -lt "$TARGET" ] && dead "$EP/campaign.pid"; then
  # Token proxy: set KONSTANT_TOKENS_ROOT so tokens land in flash_v030 dir.
  TOKENV="KONSTANT_TOKENS_ROOT=$EP/_tokens"
  # If proxy is running (from v020 ensure), use it; otherwise run lane-direct.
  if pgrep -f "token_proxy --port 8896.*flash_v020" >/dev/null; then
    # v020 proxy is on :8896 — launch v030 on :8897 to avoid cross-contamination.
    if ! pgrep -f "token_proxy --port 8897.*$EP/_tokens" >/dev/null; then
      mkdir -p "$EP/_tokens"
      setsid nohup "$VENV" -m benchpro.token_proxy --port 8897 \
        --upstream 192.168.5.223:8888 --tokens-root "$EP/_tokens" \
        >> "$EP/_tokens/proxy.log" 2>&1 3<&- &
      echo "$(date -Is) ensure: v030 token_proxy launched pid=$! port=8897" >> "$EP/ensure.log"
    fi
    TOKENV="KONSTANT_PROXY_PORT=8897 KONSTANT_TOKENS_ROOT=$EP/_tokens"
  fi
  env KONSTANT_WS="$TW" $TOKENV \
    setsid nohup "$VENV" -m benchpro.konstant_campaign \
      --ep-root "$EP" $SUBSET_ARG --k 8 3<&- >> "$EP/campaign.log" 2>&1 &
  echo "$(date -Is) ensure: launched flash-v030 campaign rows=$(rows "$ROWS")" >> "$EP/ensure.log"
fi

# Backup rows
BK=/home/claudecode/repo_analasys/.audits/202611191346-bench-pro/out/results-backup
mkdir -p "$BK"
cp -f "$ROWS" "$BK/konstant-on-flash-v030.rows.jsonl" 2>/dev/null || true
