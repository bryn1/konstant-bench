#!/usr/bin/env bash
# Self-heal for the MC 12710 sequential-3090 konstant chain (ornith -> qwen3.8-27b ->
# mellum2.1-12b on vm100 :8090). Modeled on ensure_konstant_flash.sh (pidfile relaunch,
# visible-tick heartbeat, stale-code guard v2) with NAMESPACED files of its own:
#   lock      .ensure-gpu3090.lock      (cron: flock -n)
#   pidfile   results/konstant_on/gpu3090.sequencer.pid   (the CHAIN process)
#   logs      gpu3090.ensure.log / gpu3090.sequencer.log
# It NEVER reads or writes flash's campaign.pid / .gate_blocked / locks / ledgers; the
# gate-marker checks below are scoped to the three 3090 ep_dirs only.
# FD-SAFE launch: `3<&-` closes the inherited cron-flock fd BEFORE the setsid launch —
# the flash 2026-11-21 17:28 incident: an un-closed fd 3 made the launched pool hold
# .ensure-konstant-flash.lock forever, silently killing every later tick. konstant-
# campaign.main() also drops fd 3 defensively (inherited through our chain process).
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
D=results/konstant_on
# CRON-PATH LAW (agent-20's wave-#2 root cause; lead ruling 2026-11-25 07:4x): pins.py
# resolves node via the CALLING PROCESS PATH and 'agents sync' records the dsh exe FROM
# that PATH. Cron's PATH carries NO node dir; manual launches mask it (flash burned 149
# rows that way). The node dir is DERIVED FROM THE TWIN'S OWN MACHINERY (its bin-local/
# dsh shim pin) — never hardcoded, never the lying ~/.local/bin/node -> current symlink.
# Launch order per law: bin-local FIRST, then the node dir. Future 'agents sync' runs
# inherit this same PATH through the chain process.
TWIN0=$HOME/bench-pro-konstant/mellum2.1-12b
[ -f "$TWIN0/bin-local/dsh" ] || TWIN0=$HOME/bench-pro-konstant/ornith-1.5-35b-a3b
NDIR=$(awk -F'"' '/^export PATH=/{split($2,a,":"); gsub(/^\$HOME/, ENVIRON["HOME"], a[1]); print a[1]; exit}' "$TWIN0/bin-local/dsh")
SEQ=$D/gpu3090.sequencer.pid
EL=$D/gpu3090.ensure.log
MODELS="ornith-1.5-35b-a3b qwen3.8-27b mellum2.1-12b"
dead(){ local p; p=$(cat "$1" 2>/dev/null) || return 0
        ! kill -0 "$p" 2>/dev/null && return 0
        ! grep -qa konstant_gpu3090 "/proc/$p/cmdline" 2>/dev/null; }   # recycled pid = dead
rows(){ [ -f "$1" ] && grep -c . "$1" 2>/dev/null || echo 0; }
gate_blocked(){ local m; for m in $MODELS; do [ -f "$D/$m/.gate_blocked" ] && return 0; done
                return 1; }
# task-runs INSIDE OUR twins only — flash's/haiku's in-flight episodes are never "ours".
# Pattern covers BOTH worker shapes: the bin/konstant wrapper AND the real cmdline seen
# live 2026-11-23 ('<twin>/.venv/bin/python -m konstant task run' — the wrapper exec's it).
twins_busy(){ local m; for m in $MODELS; do
                pgrep -f "bench-pro-konstant/$m/(bin/konstant|\.venv/bin/python -m konstant task run)" >/dev/null && return 0
              done; return 1; }
vanilla(){ local p; p=$(cat campaign_ornith.pid 2>/dev/null)
           [ -n "$p" ] && grep -qa swebench_campaign "/proc/$p/cmdline" 2>/dev/null && echo ALIVE || echo DEAD; }
# GENERAL in-flight detector (ornith-14369 lesson 2026-11-23: a chain GRADING a finished
# run has NO task-run visible — twins_busy missed it and the stale-sha kill ate a real
# UNMET attempt mid-grading). A live chain with ANY child process (task-run OR grading
# harness) is mid-episode and untouchable, whatever the code sha says.
chain_children(){ local p; p=$(cat "$1" 2>/dev/null) || return 1; local t c
                  for t in /proc/"$p"/task/*/children; do c=$(cat "$t" 2>/dev/null) || continue
                    [ -n "$c" ] && return 0; done; return 1; }
# Heartbeat every executed tick (flash doctrine: ticks must be VISIBLE).
echo "$(date -Is) ensure: tick chain=$(dead "$SEQ" && echo dead || echo alive) vanilla=[$(vanilla) rows=$(wc -l < results/campaign_ornith/rows.jsonl 2>/dev/null || echo 0)] rows=[$(for m in $MODELS; do printf '%s:%s ' "$m" "$(rows "$D/$m/rows.jsonl")"; done)]" >> "$EL"
# CHURN PAUSE (P0 ruling 2026-11-25 06:2x, node/harness churn wave #2): while $D/.pause
# exists this script is READ-ONLY by law: pin-check + log, NEVER launch, NEVER kill — a
# live task-run survives its chain (unix orphan) and the dsh guard will fail episodes
# closed anyway; NO agents sync during the loop (could pin a half-materialized node).
# Resume condition: SIX consecutive identical pin-checks spanning >= 25 min, no GONE (lead tightening 06:4x).
pin_state(){ local cur js nd
  cur=$(readlink -f "$HOME/.local/node/current" 2>/dev/null || echo GONE)
  js=$(sha256sum "$HOME/opt/deepseek-harness/apps/cli/lib/bin.js" 2>/dev/null | cut -c1-16 || echo GONE)
  nd=$([ -x "$HOME/.local/node/node-v24.22.2-linux-x64/bin/node" ] && echo PRESENT || echo GONE)
  echo "current=$cur node24=$nd binjs=$js"; }
if [ -f "$D/.pause" ]; then
  NOW=$(pin_state); STAMP="$(date +%s) $NOW"
  echo "$STAMP" >> "$D/.pin_history"
  T6=$(tail -6 "$D/.pin_history")
  N=$(echo "$T6" | grep -c .)
  SAME=$(echo "$T6" | awk '{$1=""; print}' | sort -u | grep -c .)
  GONE=$(echo "$T6" | grep -c GONE)
  AGE=$(( $(date +%s) - $(echo "$T6" | head -1 | awk '{print $1}') ))
  echo "$(date -Is) ensure: PAUSED pin-check: $NOW (consecutive-match ${N}/6, window ${AGE}s)" >> "$EL"
  # RESUME LEASH (lead ruling 2026-11-25 06:4x, tightened from 2): SIX consecutive
  # identical pin-checks spanning >= 25 min of real time, none GONE — churn returns on
  # minute-scales and a false start costs a guard-death per episode + queue churn.
  if [ "$N" -ge 6 ] && [ "$SAME" -eq 1 ] && [ "$GONE" -eq 0 ] && [ "$AGE" -ge 1500 ]; then
    rm -f "$D/.pause" "$D/.pin_history"
    echo "$(date -Is) ensure: pins matched 6 consecutive ticks over ${AGE}s, no GONE — churn quiet, NORMAL ticks resume (chain refire allowed below)" >> "$EL"
  else
    exit 0
  fi
fi
# Stale-code guard v2 (flash ruling 2026-11-21, binding): a chain with ANY in-flight
# episode is untouchable (kill-on-any-drift was a death loop). sha drift => ALERT ONLY
# while busy; kill+refire only at a quiescent point (resume-safe ledgers).
if ! dead "$SEQ"; then
  pid=$(cat "$SEQ")
  sha_now=$(git -C /home/claudecode/bench-pro rev-parse HEAD 2>/dev/null)
  sha_run=$(cat "$D/gpu3090.chain.sha" 2>/dev/null)
  if [ "$sha_run" != "$sha_now" ]; then
    if twins_busy || chain_children "$SEQ"; then
      echo "$(date -Is) ensure: sha drift (run=${sha_run:-none} now=${sha_now:0:8}) but pid=$pid has IN-FLIGHT episodes (task-run or grading child) — ALERT ONLY, not touching" >> "$EL"
    elif [ $(( $(date +%s) - $(stat -c %Y "$D/gpu3090.sequencer.log" 2>/dev/null || echo 0) )) -ge 1800 ]; then
      echo "$(date -Is) ensure: stale chain pid=$pid sha=${sha_run:-none} != HEAD=${sha_now:0:8}, QUIESCENT (no child AND log silent 30m+) — kill+refire" >> "$EL"
      kill -TERM "$pid" 2>/dev/null; sleep 3
    else
      # childless does NOT mean idle: env builds and ledger flushes run in-process with no
      # child and minutes of log silence (the 19:45:05 kill of the 27b chain landed in
      # exactly such a window). Only a truly wedged chain (childless AND 30m+ silent) dies.
      echo "$(date -Is) ensure: sha drift but pid=$pid log-active — in-process work (env build?), ALERT ONLY" >> "$EL"
    fi
  fi
fi
# Refire iff: chain dead, not CHAIN_DONE, no operator .gate_blocked stop on OUR models.
# (GPU-contention gating is the sequencer's job — it blocks in-process on the vanilla
# baseline and logs heartbeats; launching it early is how the hold stays VISIBLE.)
if dead "$SEQ" && [ ! -f "$D/.chain_done" ] && ! gate_blocked; then
  if twins_busy; then
    # ADOPT-OR-WAIT (lead fix B3 2026-11-23): a predecessor's episode still HOLDS the
    # single GPU slot — a competing chain would over-book it (the 429 stop-loop). Wait
    # for the task-run to finish; its ledger row then drives resume-skip.
    echo "$(date -Is) ensure: chain dead BUT a twin task-run is LIVE — adopt-or-wait, NOT launching" >> "$EL"
  else
  # The sequencer writes its OWN pidfile (verified singleton); do not echo $! here —
  # that records the setsid wrapper and races the singleton check (flash lesson).
    # env PATH per CRON-PATH LAW (derivation + rationale at top of this script).
    [ -x "$NDIR/node" ] || { echo "$(date -Is) ensure: machinery node MISSING ($NDIR/node) — NOT launching (churn)" >> "$EL"; exit 0; }
    # SCOPE LAW (owner 2026-11-27 'ornith to do 50 tests' -> 11-27 'increase to n=100'):
    # refires keep the single-model scope, the EXPLICIT 100-carrier (legacy list frozen
    # as old-50 comparability anchor — lead ruling: switch by path, never by mutating
    # the shared file) and the 96 h owner-created clock; revert to bare (multi-model
    # defaults) when the matrix close-out retires this scope.
    env G3090_SUBSET_FILE=/home/claudecode/bench-pro/results/subset_ids_100.txt \
        PATH="$TWIN0/bin-local:$NDIR:$PATH" setsid nohup "$VENV" -m benchpro.konstant_gpu3090 \
      --model ornith-1.5-35b-a3b --n 100 --budget-h 96 3<&- >> "$D/gpu3090.sequencer.log" 2>&1 &
    echo "$(date -Is) ensure: launched gpu3090 konstant chain" >> "$EL"
  fi
fi
