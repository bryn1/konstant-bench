#!/usr/bin/env bash
# Robust single-GPU (vm100 3090) SWE-bench A/B orchestrator: 27b -> mellum -> ornith.
# Content-gated (gates on rows.jsonl reaching 500) + crash-robust (re-fires the resume on any crash),
# so a disk-full kill or PID change never desyncs it. Each model = same 50 subset, n=5, konstant OFF/ON.
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
BASE=http://192.168.5.230:8090/v1
LOG=bench3090.log
say(){ echo "$(date -Is) $*" >> "$LOG"; }
rows(){ [ -f "$1" ] && wc -l < "$1" 2>/dev/null || echo 0; }
alive(){ [ -f "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }
TARGET=500

fire(){ # $1=out-dir $2=model $3=label $4=pidfile  [--max-context N as $5]
  local mc=""; [ -n "${5:-}" ] && mc="--max-context $5"
  nohup "$VENV" -m benchpro.swebench_campaign --subset 50 --n 5 --base-url "$BASE" \
    --model "$2" --label "$3" --out-dir "$1" $mc >> "campaign_${3}.log" 2>&1 &
  echo $! > "$4"
}
run_until(){ # out-dir model label pidfile [maxctx]
  local d="$1" m="$2" l="$3" pf="$4" mc="${5:-}"
  while [ "$(rows "$d/rows.jsonl")" -lt "$TARGET" ]; do
    alive "$pf" || { fire "$d" "$m" "$l" "$pf" "$mc"; say "fire/resume $l rows=$(rows "$d/rows.jsonl")"; }
    sleep 300
  done
  "$VENV" -m benchpro.campaign_report --results "$d/rows.jsonl" > "campaign_report_final_${l}.md" 2>&1
  say "$l DONE rows=$(rows "$d/rows.jsonl")"
}

# 1) 27b (resume the crashed run; skips its 290 terminal rows)
run_until results/campaign_27b qwen3.8-27b-150k 27b 27b.pid 150000
# 2) mellum (auto-swaps in; profile already live)
run_until results/campaign_mellum mellum2.1-12b mellum mellum.pid
# 3) ornith — 3090 idle here: apply staged config (sudo), prewarm-load (real fit/speed test), run
say "3090 idle -> apply ornith config (sudo restart; impact nil, 27b+mellum done)"
ssh -o BatchMode=yes a3090@192.168.5.230 'sudo cp -p /etc/llama-swap/vm100.yaml /home/a3090/vm100.yaml.bak-$(date -u +%Y%m%dT%H%M%SZ)-mc12710-apply && sudo cp /home/a3090/mc12710-vm100.yaml.staged /etc/llama-swap/vm100.yaml && sudo systemctl restart llama-swap'
sleep 20
PREWARM=$(curl -s --max-time 1800 "$BASE/chat/completions" -H 'content-type: application/json' -d '{"model":"ornith-1.5-35b-a3b","messages":[{"role":"user","content":"say OK"}],"max_tokens":16}')
say "ORNITH_PREWARM: ${PREWARM:0:160}"
if echo "$PREWARM" | grep -q '"content"'; then
  run_until results/campaign_ornith ornith-1.5-35b-a3b ornith ornith.pid
else
  say "ORNITH_LOAD_FAILED: prewarm no content; skipping ornith campaign (honest, not faked)"
fi
say "ALL_DONE 27b=$(rows results/campaign_27b/rows.jsonl) mellum=$(rows results/campaign_mellum/rows.jsonl) ornith=$(rows results/campaign_ornith/rows.jsonl)"
