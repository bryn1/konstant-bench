#!/usr/bin/env bash
cd /home/claudecode/bench-pro || exit 1
V=.venv-swe/bin/python
R=results/campaign_mellum/rows.jsonl
T=100   # baseline(vanilla)+protocol-konstant x 50 instances, n=1 (baseline arm = the vanilla number we need)
cur(){ [ -f "$R" ] && wc -l < "$R" || echo 0; }
if [ "$(cur)" -lt "$T" ] && ! kill -0 "$(cat mel.pid 2>/dev/null)" 2>/dev/null; then
  setsid nohup "$V" -m benchpro.swebench_campaign --subset 50 --n 1 --base-url http://192.168.5.230:8090/v1 --model mellum2.1-12b --label mellum --out-dir results/campaign_mellum >> campaign_mellum.log 2>&1 &
  echo $! > mel.pid
fi
BK=/home/claudecode/repo_analasys/.audits/202611191346-bench-pro/out/results-backup
mkdir -p "$BK"; cp -f "$R" "$BK/mellum.rows.jsonl" 2>/dev/null
git -C /home/claudecode/repo_analasys add -A "$BK" 2>/dev/null
git -C /home/claudecode/repo_analasys diff --cached --quiet 2>/dev/null || git -C /home/claudecode/repo_analasys -c user.name="orchestrator (12710)" -c user.email="orchestrator@agent-town.local" commit -q -m "chore(bench-pro): vanilla mellum rows (MC 12710)" 2>/dev/null
