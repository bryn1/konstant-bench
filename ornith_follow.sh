#!/usr/bin/env bash
# Chains ornith AFTER the main 3090 sequencer (27b->mellum) completes, i.e. when the single 3090 is idle.
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
LOG=sequencer_3090.log
until grep -q 'SEQUENCER_DONE' "$LOG" 2>/dev/null; do sleep 300; done
echo "$(date -Is) ORNITH_FOLLOW: 3090 idle -> apply staged ornith config (sudo restart)" >> "$LOG"
ssh -o BatchMode=yes a3090@192.168.5.230 'sudo cp -p /etc/llama-swap/vm100.yaml /home/a3090/vm100.yaml.bak-$(date -u +%Y%m%dT%H%M%SZ)-mc12710-apply && sudo cp /home/a3090/mc12710-vm100.yaml.staged /etc/llama-swap/vm100.yaml && sudo systemctl restart llama-swap'
sleep 20
# PREWARM = the real fit/speed test the infra child could not run (loads 22GiB + cpu-moe). Fail-fast if it can't serve.
PREWARM=$(curl -s --max-time 1800 http://192.168.5.230:8090/v1/chat/completions -H 'content-type: application/json' -d '{"model":"ornith-1.5-35b-a3b","messages":[{"role":"user","content":"say OK"}],"max_tokens":16}')
echo "$(date -Is) ORNITH_PREWARM: ${PREWARM:0:160}" >> "$LOG"
echo "$PREWARM" | grep -q '"content"' || { echo "$(date -Is) ORNITH_LOAD_FAILED: aborting ornith campaign (honest, not faked)" >> "$LOG"; exit 1; }
# run ornith A/B (same deterministic 50 subset, n=5, same seeds -> comparable)
"$VENV" -m benchpro.swebench_campaign --subset 50 --n 5 --base-url http://192.168.5.230:8090/v1 --model ornith-1.5-35b-a3b --label ornith --out-dir results/campaign_ornith >> campaign_ornith.log 2>&1
"$VENV" -m benchpro.campaign_report --results results/campaign_ornith/rows.jsonl > campaign_report_final_ornith.md 2>&1
echo "$(date -Is) ORNITH_FOLLOW_DONE" >> "$LOG"
