#!/usr/bin/env bash
# S3 gate watcher v2: first graded ok row / .gate_blocked / campaign dead (refire-tolerant).
cd /home/claudecode/bench-pro || exit 9
R=results/konstant_on/flash/rows.jsonl; L=results/konstant_on/flash/campaign.log
EP=results/konstant_on/flash
graded(){ .venv-swe/bin/python -c "
import json,sys
try: lines=open('$R').read().splitlines()
except OSError: sys.exit(1)
for l in lines:
    try: r=json.loads(l)
    except Exception: continue
    if r.get('arm')=='konstant-on' and r.get('status')=='ok' and (r.get('f2p_total',0)>0 or r.get('resolved')):
        sys.exit(0)
sys.exit(1)"; }
for i in $(seq 1 340); do
  if graded; then echo GATE_OPEN_GRADED_ROW; grep '"arm": "konstant-on"' "$R" | tail -1 | head -c 1400; echo; exit 0; fi
  if [ -f "$EP/.gate_blocked" ]; then echo GATE_BLOCKED_MARKER; grep -h "BLOCKED" "$L" | tail -3; exit 1; fi
  if ! pgrep -f "benchpro.konstant_campaign" >/dev/null 2>&1; then sleep 420; if ! pgrep -f "benchpro.konstant_campaign" >/dev/null 2>&1; then echo CAMPAIGN_DEAD_NO_GRADED_ROW; tail -10 "$L" | cut -c1-200; exit 2; fi; fi
  sleep 180
done
echo WATCH_TIMEOUT; exit 3
