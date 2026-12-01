#!/usr/bin/env bash
# Ensurer-silence detector (live law from 2026-11-26: the ensurer was fd-locked
# silent for 2.5 h; an internal check cannot observe internal death, so this
# runs UNFLOCKED on its own cron line). Alarm, never repairs.
LOG=/home/claudecode/bench-pro/results/konstant_on/flash_v020/ensure.log
ALARM=/home/claudecode/bench-pro/results/konstant_on/flash_v020/.ensurer_silent
if [ -f "$LOG" ] && [ -z "$(find "$LOG" -mmin -20 2>/dev/null)" ]; then
  echo "$(date -Is) SILENT >20min lock-holder: $(fuser $LOG >/dev/null 2>&1; fuser /home/claudecode/bench-pro/.ensure-konstant-flash-v020.lock 2>&1)" >> "$ALARM"
else
  rm -f "$ALARM"
fi
