#!/bin/bash
# MC 12710 load-test: ornith-1.5-35b-a3b via :8090, ~400 tok completion, measure t/s + VRAM.
set -u
BODY='{"model":"ornith-1.5-35b-a3b","messages":[{"role":"user","content":"Count from 1 to 300, one number per line, nothing else."}],"max_tokens":400,"temperature":0.2,"stream":false}'

echo "=== CALL 1 (cold: evicts preload 27b if resident, loads ornith) ==="
curl -sS -m 900 -o /tmp/mc12710-load1.json -w "http=%{http_code} wall=%{time_total}s\n" \
  -H "Content-Type: application/json" -X POST http://127.0.0.1:8090/v1/chat/completions --data "$BODY"

echo "=== nvidia-smi after cold call ==="
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
pgrep -af llama-server | grep -o "\-m [^ ]*" | sed 's/^/resident model: /'
grep -o '"load_time":[^,}]*' /tmp/mc12710-load1.json 2>/dev/null | head -1

echo "=== CALL 2 (warm decode measurement) ==="
curl -sS -m 300 -o /tmp/mc12710-load2.json -w "http=%{http_code} wall=%{time_total}s\n" \
  -H "Content-Type: application/json" -X POST http://127.0.0.1:8090/v1/chat/completions --data "$BODY"

echo "=== nvidia-smi after warm call ==="
USED=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
echo "vram_used_mib=$USED"

echo "=== PARSE ==="
python3 - <<'PY'
import json
for n in (1,2):
    try:
        d = json.load(open(f"/tmp/mc12710-load{n}.json"))
    except Exception as e:
        print(f"call{n}: UNPARSEABLE {e}: {open(f'/tmp/mc12710-load{n}.json').read()[:300]}")
        continue
    if "error" in d:
        print(f"call{n}: ERROR {json.dumps(d['error'])[:300]}"); continue
    ch = d.get("choices",[{}])[0]
    txt = (ch.get("message") or {}).get("content","")
    u = d.get("usage",{})
    t = d.get("timings",{})
    tps = t.get("predicted_per_second")
    print(f"call{n}: completion_tokens={u.get('completion_tokens')} "
          f"predict_tps={tps if tps is None else round(tps,1)} "
          f"predict_ms={round(t.get('predicted_ms',0)) if t else None} "
          f"content_tail={txt[-40:]!r}")
    if n==2 and tps is not None:
        print(f"WARM_TPS={tps:.1f}")
PY
echo "=== journal last 2 min (upstream health) ==="
journalctl -u llama-swap.service --since "-2 min" --no-pager 2>/dev/null | grep -iE "error|oom|exit|swap" | tail -8
