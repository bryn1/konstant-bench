#!/usr/bin/env bash
# Watch the MC 12710 S3 SMOKE-FIRST gate: first REAL graded konstant-on row (from the
# gate episode or the S1 smoke) OR a BLOCKED/dead campaign, with a relaunch tolerance.
cd /home/claudecode/bench-pro || exit 9
R=results/konstant_on/flash/rows.jsonl
L=results/konstant_on/flash/campaign.log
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
alive(){ pgrep -f "benchpro.konstant_campaign" >/dev/null 2>&1; }
for i in $(seq 1 320); do
  if graded; then echo GATE_OPEN_GRADED_ROW; grep '"arm": "konstant-on"' "$R" | tail -1 | head -c 1200; echo; tail -4 "$L"; exit 0; fi
  if grep -q "BLOCKED" "$L" 2>/dev/null; then echo CAMPAIGN_BLOCKED; grep -h "BLOCKED\|gate:" "$L" | tail -6; exit 1; fi
  if ! alive; then sleep 420; if ! alive; then echo CAMPAIGN_DEAD_NO_GRADED_ROW; tail -10 "$L"; tail -3 results/konstant_on/flash/ensure.log 2>/dev/null; exit 2; fi; fi
  sleep 180
done
echo WATCH_TIMEOUT; exit 3
