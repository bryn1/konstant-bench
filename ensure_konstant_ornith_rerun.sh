#!/bin/bash
# CLEAN ornith re-run trigger (MC 12710, lead GO 2026-11-23 17:4x). The ornith ep-root
# was WIPED (contaminated ledger: crash-window + 16:20 kill-storm rows; real story = 2
# honest UNMET attempts per board DB). This cron fires a SINGLE-MODEL chain for ornith
# ONLY, and ONLY when it cannot evict a live solve:
#   1. main chain finished 27b AND mellum: results/konstant_on/.chain_done exists;
#   2. no gpu3090 chain alive (pidfile cmdline-verified dead — covers a rerun still going);
#   3. NO task-run of ANY of our twins is live (the single-slot holder = proof-of-busyness;
#      a live 27b/mellum solve means we WAIT, never swap-serve over it);
#   4. no operator .gate_blocked on ornith (resume-safe: after a BLOCKED the operator
#      clears it and this resumes firing).
# Eviction math: our serve-probe only ever swaps when guards 1-3 hold = GPU idle; an
# idle slot has nothing to evict (lead constraint, verbatim: never "evict a live solve").
cd /home/claudecode/bench-pro || exit 0
V=/home/claudecode/bench-pro/.venv-swe/bin/python
D=results/konstant_on
SEQ=$D/gpu3090.sequencer.pid
MODEL=ornith-1.5-35b-a3b
TWINS="ornith-1.5-35b-a3b qwen3.8-27b mellum2.1-12b"
EL=$D/gpu3090.ornith-rerun.log
dead(){ local p; p=$(cat "$1" 2>/dev/null) || return 0
        ! kill -0 "$p" 2>/dev/null && return 0
        ! grep -qa konstant_gpu3090 "/proc/$p/cmdline" 2>/dev/null; }
twins_busy(){ local m; for m in $TWINS; do
                pgrep -f "bench-pro-konstant/$m/(bin/konstant|\.venv/bin/python -m konstant task run)" >/dev/null && return 0
              done; return 1; }
model_done(){ "$V" -c "
import sys; sys.path.insert(0, '/home/claudecode/bench-pro')
from benchpro.konstant_gpu3090 import ep_root_of, model_done
sys.exit(0 if model_done(ep_root_of('$MODEL'), 20) else 1)" 2>/dev/null; }
[ -f "$D/.ornith_rerun_done" ] && exit 0                    # ledger complete; stay silent
if model_done; then
  touch "$D/.ornith_rerun_done"
  # HONESTY FIX (premature-CHAIN_DONE 11:03Z: .budget_stopped makes model_done TRUE and
  # this line once claimed "20/20 terminal" over ONE graded row). model_done is NOT
  # proof of 20 grades; count the terminal rows and say which world ended.
  NT=$(grep -c '"status": "ok"' "results/konstant_on/ornith-1.5-35b-a3b/rows.jsonl" 2>/dev/null || echo 0)
  if [ "${NT:-0}" -ge 20 ]; then
    echo "$(date -Is) rerun: ornith DONE — $NT graded rows (20/20) — CLEAN RE-RUN COMPLETE" >> "$EL"
  else
    echo "$(date -Is) rerun: ornith model_done via BUDGET/STOP, only $NT graded rows — NOT clean completion; decision-B follow-up proceeds but the truth stands logged" >> "$EL"
  fi
  # Decision-B follow-up (lead 2026-11-23 20:4x): 27b's .budget_stopped is a DISK-FLOOR
  # artifact of 19:15 (free 20G < 30G), NOT a code fault — its 3 graded rows are clean
  # (1 SOLVE + 2 honest UNMET). Once the main pass is done and disk has margin, archive
  # the stale marker and drop .chain_done so ensure refires: MODELS order then completes
  # 27b 4->20 (resume-skip never re-runs the 3) before anything else. Disk-guarded: the
  # floor may be real again; clearing then would just re-stop. One-shot by design.
  B=results/konstant_on/qwen3.8-27b/.budget_stopped
  FREE=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
  if [ -f "$B" ] && [ "$FREE" -ge 40 ]; then
    mv "$B" "$B.diskfloor-20261123" && rm -f "$D/.chain_done"
    echo "$(date -Is) rerun: archived stale 27b .budget_stopped (disk ${FREE}G) + dropped .chain_done — ensure refires for 27b 4->20" >> "$EL"
  elif [ -f "$B" ]; then
    echo "$(date -Is) rerun: 27b stale marker KEPT — disk ${FREE}G < 40G margin (floor would recur)" >> "$EL"
  fi
  exit 0
fi
if [ ! -f "$D/.chain_done" ]; then
  echo "$(date -Is) rerun: waiting — main chain has not finished 27b+mellum (.chain_done absent)" >> "$EL"; exit 0
fi
if ! dead "$SEQ"; then
  echo "$(date -Is) rerun: waiting — a gpu3090 chain is live (pid $(cat "$SEQ"))" >> "$EL"; exit 0
fi
if twins_busy; then
  echo "$(date -Is) rerun: waiting — twin task-run LIVE on the slot (adopt-or-wait; never swap over it)" >> "$EL"; exit 0
fi
if [ -f "$D/$MODEL/.gate_blocked" ]; then
  echo "$(date -Is) rerun: ornith .gate_blocked present — operator stop, NOT firing" >> "$EL"; exit 0
fi
setsid nohup "$V" -m benchpro.konstant_gpu3090 --model "$MODEL" 3<&- >> "$D/gpu3090.sequencer.log" 2>&1 &
echo "$(date -Is) rerun: launched CLEAN ornith single-model chain (GPU idle, chain done, no live task-run)" >> "$EL"
