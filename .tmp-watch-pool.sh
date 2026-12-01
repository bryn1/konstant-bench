#!/usr/bin/env bash
# S3 pool watcher: campaign liveness (ensure-refire tolerant) + row progress heartbeat.
cd /home/claudecode/bench-pro || exit 9
EP=results/konstant_on/flash; L=$EP/campaign.log
prev=$(wc -l < "$EP/rows.jsonl" 2>/dev/null || echo 0)
for i in $(seq 1 340); do
  cur=$(wc -l < "$EP/rows.jsonl" 2>/dev/null || echo 0)
  if [ "$cur" != "$prev" ]; then echo "ROWS $prev->$cur $(date -u +%FT%TZ)"; tail -1 "$EP/rows.jsonl" | cut -c1-160; prev=$cur; fi
  if [ -f "$EP/.gate_blocked" ]; then echo GATE_BLOCKED_MARKER; exit 1; fi
  if [ -f "$EP/.budget_stopped" ]; then echo BUDGET_STOPPED; exit 0; fi
  if ! pgrep -f "benchpro.konstant_campaign" >/dev/null 2>&1; then
    sleep 420
    if ! pgrep -f "benchpro.konstant_campaign" >/dev/null 2>&1; then
      cur=$(wc -l < "$EP/rows.jsonl" 2>/dev/null || echo 0)
      [ "$cur" -ge 50 ] && { echo CAMPAIGN_DONE_ROWS=$cur; exit 0; }
      echo CAMPAIGN_DEAD rows=$cur/50; tail -6 "$L" | cut -c1-190; exit 2
    fi
  fi
  sleep 300
done
echo WATCH_TIMEOUT rows=$prev; exit 3
