#!/bin/bash
# MC 12710 APPLY — owner-authorized idle window 2026-11-21 (lead message).
# Steps: pre-state -> backup -> install staged -> restart llama-swap -> verify model list.
set -u
TS=$(date -u +%Y%m%dT%H%M%SZ)
BAK=/etc/llama-swap/vm100.yaml.bak-mc12710-apply-$TS
echo "=== PRE-STATE ==="
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
pgrep -af llama-server | sed 's/^/loaded: /' | head -3
systemctl is-active llama-swap.service

echo "=== BACKUP -> $BAK ==="
sudo cp -a /etc/llama-swap/vm100.yaml "$BAK" && sudo ls -la "$BAK" || { echo "BACKUP_FAILED"; exit 1; }

echo "=== INSTALL staged -> /etc/llama-swap/vm100.yaml ==="
sudo install -m 0644 /home/a3090/mc12710-vm100.yaml.staged /etc/llama-swap/vm100.yaml || { echo "INSTALL_FAILED"; exit 1; }
sudo diff /home/a3090/mc12710-vm100.yaml.staged /etc/llama-swap/vm100.yaml && echo "DEPLOYED==STAGED"
sha256sum /home/a3090/mc12710-vm100.yaml.staged | awk '{print "staged sha:",$1}'
sudo sha256sum /etc/llama-swap/vm100.yaml | awk '{print "deployed sha:",$1}'

echo "=== RESTART llama-swap.service ==="
sudo systemctl restart llama-swap.service
sleep 4
systemctl is-active llama-swap.service

echo "=== WAIT :8090 + VERIFY MODEL LIST ==="
for i in $(seq 1 30); do
  curl -s --max-time 5 http://127.0.0.1:8090/v1/models >/tmp/mc12710-apply-models.json && break
  sleep 3
done
python3 - <<'PY'
import json
d = json.load(open("/tmp/mc12710-apply-models.json"))
ids = sorted(x["id"] for x in d["data"])
print("SERVED:", ids)
need = ["ornith-1.5-35b-a3b","mellum2.1-12b","qwen3.8-27b","qwen3.8-27b-150k","qwen3.8-27b-np3","qwen3.8-27b-np4"]
missing = [m for m in need if m not in ids]
print("MISSING:", missing if missing else "none")
print("LIST_OK" if not missing else "LIST_INCOMPLETE")
PY
journalctl -u llama-swap.service --since "-1 min" --no-pager 2>/dev/null | grep -iE "error|fatal|failed" | head -5 || echo "(no error lines in journal)"
echo "APPLY_DONE ts=$TS"
