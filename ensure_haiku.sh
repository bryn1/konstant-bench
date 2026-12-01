#!/usr/bin/env bash
# Self-heal for the MC 12710 haiku konstant ON campaign (claude-haiku-4-5, subscription).
# Modeled on ensure_konstant_flash.sh. cron */5 + @reboot.
# K=1 (sequential) for subscription rate-limit safety.
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
EP=results/konstant_on/haiku
ROWS=$EP/rows.jsonl
TARGET=50
dead(){ ! kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
rows(){ [ -f "$1" ] && grep -c . "$1" 2>/dev/null || echo 0; }
# STALE-CODE guard: on sha drift with BUSY pool = alert only; kill+refire only when quiescent.
if ! dead "$EP/campaign.pid"; then
  pid=$(cat "$EP/campaign.pid")
  sha_now=$(git -C /home/claudecode/bench-pro rev-parse HEAD 2>/dev/null)
  sha_run=$(cat "$EP/campaign.sha" 2>/dev/null)
  if [ "$sha_run" != "$sha_now" ]; then
    if pgrep -f "[k]onstant task run" >/dev/null; then
      echo "$(date -Is) ensure-haiku: sha drift (run=${sha_run:-none} now=${sha_now:0:8}) but IN-FLIGHT — ALERT ONLY" >> "$EP/ensure.log"
    else
      echo "$(date -Is) ensure-haiku: stale pool pid=$pid sha=${sha_run:-none} != HEAD=${sha_now:0:8}, QUIESCENT — kill+refire" >> "$EP/ensure.log"
      kill -TERM "$pid" 2>/dev/null; sleep 3
    fi
  fi
fi
if [ ! -f "$EP/.budget_stopped" ] && [ ! -f "$EP/.gate_blocked" ] && [ "$(rows "$ROWS")" -lt "$TARGET" ] && dead "$EP/campaign.pid"; then
  setsid nohup "$VENV" -m benchpro.konstant_haiku_campaign --k 1 >> "$EP/campaign.log" 2>&1 &
  echo "$(date -Is) ensure-haiku: launched haiku campaign rows=$(rows "$ROWS")" >> "$EP/ensure.log"
fi
