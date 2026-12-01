#!/usr/bin/env bash
# Self-healer for the bench-pro SWE-bench A/B stack. Survives reboots/process-kills via cron (*/5 + @reboot).
# Idempotent: re-launches only what is dead. Never double-fires (pidfiles + cron flock).
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
rows(){ [ -f "$1" ] && wc -l < "$1" 2>/dev/null || echo 0; }
dead(){ ! kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
TARGET=500

# 1) 3090 chain orchestrator (27b -> mellum -> ornith). It owns those campaigns; we only keep IT alive.
if dead bench3090.pid; then
  setsid nohup bash /home/claudecode/bench-pro/bench3090.sh >/dev/null 2>&1 & echo $! > bench3090.pid
  echo "$(date -Is) ensure: launched orchestrator $(cat bench3090.pid)" >> ensure.log
fi
# 2) flash-next campaign (Lane E) — independent of the 3090, managed here directly.
if [ "$(rows results/campaign/rows.jsonl)" -lt "$TARGET" ] && dead flash.pid; then
  setsid nohup "$VENV" -m benchpro.swebench_campaign --subset 50 --n 5 >> campaign.log 2>&1 & echo $! > flash.pid
  echo "$(date -Is) ensure: launched flash $(cat flash.pid) rows=$(rows results/campaign/rows.jsonl)" >> ensure.log
fi

# 3) Continuous deliverable protection: mirror rows+reports into the git-tracked audit dir; commit ONLY if changed.
BK=/home/claudecode/repo_analasys/.audits/202611191346-bench-pro/out/results-backup
mkdir -p "$BK"
cp -f results/campaign/rows.jsonl      "$BK/flash.rows.jsonl"  2>/dev/null
cp -f results/campaign_27b/rows.jsonl  "$BK/27b.rows.jsonl"    2>/dev/null
[ -f results/campaign_mellum/rows.jsonl ]  && cp -f results/campaign_mellum/rows.jsonl  "$BK/mellum.rows.jsonl"  2>/dev/null
[ -f results/campaign_ornith/rows.jsonl ]  && cp -f results/campaign_ornith/rows.jsonl  "$BK/ornith.rows.jsonl"  2>/dev/null
cp -f campaign_report_final*.md "$BK/" 2>/dev/null
git -C /home/claudecode/repo_analasys add -A "$BK" 2>/dev/null
if ! git -C /home/claudecode/repo_analasys diff --cached --quiet 2>/dev/null; then
  git -C /home/claudecode/repo_analasys -c user.name="orchestrator (12710)" -c user.email="orchestrator@agent-town.local" \
    commit -q -m "chore(bench-pro): guard-copy rows+reports (MC 12710)" 2>/dev/null
fi
