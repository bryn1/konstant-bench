#!/usr/bin/env bash
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
BASE=http://192.168.5.230:8090/v1
LOG=sequencer_3090.log
wait_pid(){ while kill -0 "$1" 2>/dev/null; do sleep 300; done; }
run_wait(){ local rlog="$1"; shift; echo "$(date -Is) START $*" >> "$LOG"; "$@" >> "$rlog" 2>&1 & local p=$!; while kill -0 "$p" 2>/dev/null; do sleep 180; done; echo "$(date -Is) END pid=$p" >> "$LOG"; }
# 1) wait for the running 27b campaign to finish (don't evict it)
wait_pid 430105
# 2) mellum A/B (llama-swap auto-swaps mellum2.1-12b in)
run_wait campaign_mellum.log "$VENV" -m benchpro.swebench_campaign --subset 50 --n 5 --base-url "$BASE" --model mellum2.1-12b --label mellum --out-dir results/campaign_mellum
"$VENV" -m benchpro.campaign_report --results results/campaign_mellum/rows.jsonl > campaign_report_final_mellum.md 2>&1
# 3) ornith A/B only if a llama-swap profile exists (else skip honestly, do not fake)
if curl -s --max-time 60 "$BASE/models" | grep -qi ornith; then
  run_wait campaign_ornith.log "$VENV" -m benchpro.swebench_campaign --subset 50 --n 5 --base-url "$BASE" --model ornith-1.5-35b-a3b --label ornith --out-dir results/campaign_ornith
  "$VENV" -m benchpro.campaign_report --results results/campaign_ornith/rows.jsonl > campaign_report_final_ornith.md 2>&1
else
  echo "$(date -Is) ORNITH SKIPPED: no llama-swap profile for ornith-1.5-35b-a3b on :8090 (needs CPU-offload MoE experts profile)" >> "$LOG"
fi
echo "$(date -Is) SEQUENCER_DONE" >> "$LOG"
