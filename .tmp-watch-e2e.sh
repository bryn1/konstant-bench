#!/usr/bin/env bash
# E2E gate watcher: requests-1724 graded ok row (green E2E) / smoke death / timeout.
cd /home/claudecode/bench-pro || exit 9
R=results/konstant_on/flash/rows.jsonl; L=results/konstant_on/flash/smoke_e2e.log
graded(){ .venv-swe/bin/python -c "
import json,sys
for l in open('$R'):
    try: r=json.loads(l)
    except Exception: continue
    if r.get('instance_id')=='psf__requests-1724' and r.get('status')=='ok' and (r.get('f2p_total',0)>0 or r.get('resolved')):
        sys.exit(0)
sys.exit(1)"; }
for i in $(seq 1 120); do
  if graded; then echo E2E_GREEN; grep requests-1724 "$R" | tail -1 | head -c 1200; echo; exit 0; fi
  if ! pgrep -f "[k]onstant_on_smoke" >/dev/null && ! pgrep -f "[k]onstant task run" >/dev/null; then echo E2E_DEAD; tail -8 "$L" | cut -c1-200; exit 1; fi
  sleep 180
done
echo E2E_WATCH_TIMEOUT; exit 3
