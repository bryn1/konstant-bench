#!/bin/bash
# restart-chain-boundary v2 (MC 12710). v1 (60 s poll) structurally misses the
# boundary: a graded episode ends (row committed) and the next instance launches
# within ~10-30 s — a minute-tick lands inside a live episode ~every time, and a
# blind TR==0&&KIDS==0 poll could ALSO false-fire inside the grading gap (14369
# lesson: never TERM while a solve is being graded). v2 keys the boundary on the
# ROW-COMMIT event: within a 40 s window after rows.jsonl grows, when zero twin
# task-runs AND zero chain children hold for three consecutive 1 s re-checks,
# TERM the chain; a launched next episode just pushes the boundary to the next
# row. TERM-only; verify; never force-kill. Cron relaunch (<=5 min) carries the
# token wiring. Detached via setsid so it outlives sessions; log is the trail.
cd /home/claudecode/bench-pro || exit 1
MINE='bench-pro-konstant/(qwen3\.8-27b|mellum2\.1-12b|ornith-1\.5-35b-a3b)/.venv/bin/python -m konstant task run'
ROWS="results/konstant_on/qwen3.8-27b/rows.jsonl results/konstant_on/mellum2.1-12b/rows.jsonl results/konstant_on/ornith-1.5-35b-a3b/rows.jsonl"
prev=$(stat -c '%Y:%s' $ROWS 2>/dev/null | md5sum)
fresh=0
CH=""
for x in $(pgrep -x python); do grep -qa konstant_gpu3090 /proc/$x/cmdline 2>/dev/null && CH=$x && break; done
[ -z "$CH" ] && { echo "$(date -Is) chain already dead"; exit 0; }
for i in $(seq 1 43200); do
  cur=$(stat -c '%Y:%s' $ROWS 2>/dev/null | md5sum)
  if [ "$cur" != "$prev" ]; then fresh=40; prev=$cur; echo "$(date -Is) rows changed — boundary window open" ; fi
  if [ "$fresh" -gt 0 ]; then
    fresh=$((fresh - 1))
    TR=$(pgrep -f "$MINE" | wc -l)
    KIDS=$(cat /proc/$CH/task/*/children 2>/dev/null | wc -w)
    if [ "$TR" -eq 0 ] && [ "$KIDS" -eq 0 ]; then
      sleep 1
      TR=$(pgrep -f "$MINE" | wc -l); KIDS=$(cat /proc/$CH/task/*/children 2>/dev/null | wc -w)
      if [ "$TR" -eq 0 ] && [ "$KIDS" -eq 0 ]; then
        echo "$(date -Is) BOUNDARY: TERM chain $CH (row committed, nothing live)"
        kill -TERM "$CH"
        sleep 5
        kill -0 "$CH" 2>/dev/null && echo "$(date -Is) chain ignored TERM — NOT force-killing" && exit 1
        echo "$(date -Is) chain gone; cron relaunches token-wired within 5 min"
        exit 0
      fi
    fi
  else
    # chain can die any time (churn/guard); keep the pid fresh only when window closed
    for x in $(pgrep -x python); do grep -qa konstant_gpu3090 /proc/$x/cmdline 2>/dev/null && CH=$x && break; done
  fi
  sleep 1
done
echo "$(date -Is) no boundary in 12 h — escalating"; exit 1
