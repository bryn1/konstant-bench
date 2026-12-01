#!/usr/bin/env bash
# VANILLA (baseline+harness-konstant pair) campaign over the NEW-50 extension
# (owner n=100 scope 2026-11-27). Own lockfile, own pidfile, own results dir.
# FD law: nohup launch carries 3<&- (flock-fd inheritance family, 3 witnesses).
# k=2 per-try per lead dispatch (old-50 vanilla keeps its k~4; both ks disclosed;
# per-try rate is the k-neutral comparator).
set -u
# export law: flock bash -c inherits ONLY exported vars (assignment alone =
# empty strings inside — caught by dry-run read-back before install)
export R=/home/claudecode/bench-pro
export EP="$R/results/vanilla_flash_new50"
export VENV="$R/.venv/bin/python"
export CARRIER="$R/results/subset_ids_100.txt"
export LOCK="$R/.ensure-vanilla-flash-new50.lock"
mkdir -p "$EP"

flock -n "$LOCK" bash -c '
set -u
# carrier law (lead ruling): names ONLY from the verified 100-list, lines 51+;
# missing carrier = loud exit, NEVER a silent legacy fallback.
if [ ! -f "$CARRIER" ] || [ "$(wc -l < "$CARRIER")" -ne 100 ]; then
  echo "$(date -u +%FT%TZ) ABORT carrier missing/malformed" >> "$EP/ensure.log"; exit 1
fi
NEW50=$(tail -n +51 "$CARRIER")
N50=$(printf "%s\n" "$NEW50" | grep -c "")
if [ "$N50" -ne 50 ]; then
  echo "$(date -u +%FT%TZ) ABORT new50 slice size $N50" >> "$EP/ensure.log"; exit 1
fi
remaining(){ "$VENV" - "$EP" <<PY
import json, sys
from pathlib import Path
ep = Path(sys.argv[1])
rows = ep / "vanilla_flash_new50" / "rows.jsonl"
done = set()
if rows.exists():
    for l in rows.read_text().splitlines():
        try:
            r = json.loads(l)
            done.add((r["instance_id"], r["arm"], r["repeat"]))
        except Exception:
            pass
ids = (ep.parent.parent / "results/subset_ids_100.txt").read_text().split()[50:]
plan = {(i, a, r) for i in ids for a in ("baseline", "konstant") for r in (0, 1)}
print(len(plan - done))
PY
}
REM=$(remaining)
if [ "$REM" -le 0 ]; then touch "$EP/.done"; echo "$(date -u +%FT%TZ) ALL-SCORED rem=0" >> "$EP/ensure.log"; exit 0; fi
if [ -f "$EP/campaign.pid" ] && kill -0 "$(cat "$EP/campaign.pid")" 2>/dev/null; then
  exit 0   # alive
fi
rm -f "$EP/campaign.pid"
echo "$(date -u +%FT%TZ) LAUNCH rem=$REM" >> "$EP/ensure.log"
cd "$R"
setsid nohup "$VENV" -m benchpro.swebench_campaign \
  --only-instances "$(printf "%s" "$NEW50" | paste -sd, -)" \
  --n 2 --label flash --base-url http://192.168.5.223:8888/v1 \
  --max-episodes 10 --results "$EP/vanilla_flash_new50" \
  3<&- >> "$EP/campaign.log" 2>&1 & echo $! > "$EP/campaign.pid"
' 
