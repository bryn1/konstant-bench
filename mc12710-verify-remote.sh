#!/bin/bash
# MC 12710 rev2 verification battery on vm100. Non-disruptive: touches no
# llama-swap.service, no model load on :8090, GPU untouched.
set -u
F=/home/a3090/models/ornith/Ornith-1.5-35B-A3B-MTP-APEX-I-Compact.gguf
EXP_SHA=70097f726bfe87e7046e560fe5de5abd593f768d176124061f8d1244acf9122b
EXP_SIZE=17437861472

echo "=== SIZE ==="
SZ=$(stat -c %s "$F"); echo "size=$SZ expect=$EXP_SIZE"
[ "$SZ" = "$EXP_SIZE" ] && echo "SIZE_OK" || echo "SIZE_MISMATCH"

echo "=== SHA256 (backgrounded) ==="
nohup sha256sum "$F" > /tmp/mc12710-compact.sha256 2>&1 &
echo "sha pid $!"

echo "=== TENSOR MAP (fit-math measurement) ==="
python3 - "$F" <<'PY'
import struct, sys, collections
f = open(sys.argv[1], "rb")
def u(fmt): return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
def s():
    n = u("<Q"); return f.read(n).decode("utf-8", "replace")
assert f.read(4) == b"GGUF"
ver = u("<I"); nt = u("<Q"); nkv = u("<Q")
print(f"gguf v{ver} n_tensors={nt} n_kv={nkv}")
QT = {0:("f32",4),1:("f16",2),2:("bf16",2),3:("q4_0",0.5),4:("q4_1",0.5),5:("q5_0",0.625),6:("q5_1",0.75),
      7:("q8_0",1.0),8:("i8",1),9:("i16",2),10:("i32",4),11:("f64",8),12:("q4_2",0.5),
      14:("iq4_nl",4.5/8),15:("q5_3",0.625),16:("q2_0",0.25),17:("q3_0",0.375),
      18:("iq4_xs",4.25/8),19:("iq3_s",3.4375/8),20:("iq2_s",2.0625/8),21:("iq1_s",1.5625/8),
      22:("iq2_xs",2.3125/8),23:("iq3_xxs",3.0625/8),24:("iq1_m",1.75/8),25:("iq2_m",2.75/8),
      26:("iq3_m",3.4375/8),27:("q2_K",3.5625/16),28:("q3_K",4.25/16),29:("q4_K",4.5/16),
      30:("q5_K",5.5/16),31:("q6_K",6.5/16),32:("iq2_XXS",2.0625/8),33:("iq2_XS",2.3125/8),
      34:("q2_K_S",3.5625/16),35:("iq3_XS",3.0625/8),36:("iq1_S",1.5625/8),37:("iq2_S",2.0625/8),
      38:("iq3_S",3.4375/8),39:("iq4_XS",4.25/8),40:("iq1_M",1.75/8),41:("iq2_M",2.75/8),
      42:("iq3_M",3.5/8),43:("t8",1),44:("t16",2),45:("i64",8)}
def skip_val(t):
    if t in (0,1,7): f.read(1)            # uint8 int8 bool
    elif t in (2,3): f.read(2)
    elif t in (4,5,6): f.read(4)
    elif t == 8: s()                       # string
    elif t in (10,11): f.read(8)           # f64, uint64
    elif t == 9:                           # array
        at = u("<I"); n = u("<Q")
        for _ in range(n): skip_val(at)
    else: raise Exception("kv type %d" % t)
WANT = ("general.architecture","general.name","llama.expert_count","llama.expert_used_count",
        "llama.full_attention_interval","llama.block_count","llama.hidden_size",
        "llama.attention.head_count","llama.attention.head_count_kv",
        "llama.attention.key_length","llama.attention.value_length",
        "llama.expert_feed_forward_length","llama.feed_forward_length",
        "general.alignment","general.quantization_version")
kv = {}
for _ in range(nkv):
    k = s(); t = u("<I")
    if k in WANT:
        kv[k] = s() if t==8 else (u("<I") if t==4 else (u("<f") if t==6 else None if skip_val(t) else None))
    else:
        skip_val(t)
for k in sorted(kv): print("  KV", k, "=", kv[k])
import os
GB = 1024**3
tensors = []
for i in range(nt):
    name = s(); nd = u("<I"); f.read(8*nd)
    t = u("<I"); off = u("<Q")
    tensors.append((name, off))
hdr_end = f.tell()
align = kv.get("general.alignment", 32)
data_start = (hdr_end + align - 1) // align * align
tensors.sort(key=lambda x: x[1])
exp_bytes = 0; tot_bytes = 0
sizes = []
for i, (name, off) in enumerate(tensors):
    end = tensors[i+1][1] if i+1 < len(tensors) else os.path.getsize(sys.argv[1]) - data_start
    sz = end - off
    sizes.append((name, sz))
    tot_bytes += sz
    if ".exps." in name: exp_bytes += sz
print(f"tensors={len(tensors)}  data_start={data_start}")
print(f"TOTAL tensor bytes  {tot_bytes/GB:.3f} GiB")
print(f"ROUTED EXPERTS (.exps.)  {exp_bytes/GB:.3f} GiB")
print(f"NON-EXPERT weights       {(tot_bytes-exp_bytes)/GB:.3f} GiB")
exp_big = sorted([x for x in sizes if ".exps." in x[0]], key=lambda x:-x[1])[:2]
non_big = sorted([x for x in sizes if ".exps." not in x[0]], key=lambda x:-x[1])[:5]
print("largest expert tensors:", [(n, round(b/GB,3)) for n,b in exp_big])
print("largest non-expert:", [(n, round(b/2**20,1)) for n,b in non_big])
PY

echo "=== DRY RUN :8091 (loads nothing) ==="
ss -ltn | grep -q ':8091 ' && { echo "PORT8091-BUSY-ABORT"; exit 3; }
python3 - <<'PY'
import yaml
d = yaml.safe_load(open("/home/a3090/mc12710-vm100.yaml.staged"))
d.get("hooks", {}).get("on_startup", {}).pop("preload", None)  # dry-run loads NOTHING
d["startPort"] = 7900
yaml.safe_dump(d, open("/tmp/mc12710-dryrun.yaml", "w"))
print("dryrun config written (preload removed)")
PY
/opt/llama-swap/llama-swap -config /tmp/mc12710-dryrun.yaml -listen :8091 > /tmp/mc12710-dryrun.log 2>&1 &
P=$!
sleep 3
echo "--- GET :8091/v1/models ---"
curl -s --max-time 10 http://127.0.0.1:8091/v1/models | python3 -c "import sys,json; print(sorted(x['id'] for x in json.load(sys.stdin)['data']))" || { echo CURL_OR_PARSE_FAIL; tail -15 /tmp/mc12710-dryrun.log; }
echo "--- dryrun log (errors?) ---"
grep -iE "error|fatal|panic|invalid" /tmp/mc12710-dryrun.log | head -5 || echo "(no error lines)"
kill $P 2>/dev/null; sleep 1
pgrep -f "listen :8091" >/dev/null && echo "DRYRUN-STILL-RUNNING" || echo "DRYRUN-STOPPED"
rm -f /tmp/mc12710-dryrun.yaml
echo "=== GPU UNTOUCHED CHECK ==="
nvidia-smi --query-gpu=memory.used --format=csv,noheader
pgrep -af "llama-server" | grep -v grep | awk '{print $1}' | while read p; do echo "live llama-server pid $p (pre-existing, untouched)"; done
echo "=== DISK ==="
df -h /home/a3090 | tail -1
echo DONE
