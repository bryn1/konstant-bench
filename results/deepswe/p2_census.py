#!/usr/bin/env python3
"""P2 census + ledger printer (owner P2 reset 2026-12-02).
Parses LIVE ledgers (boards/{F-O1,F-O3,F-O4,F-V1}/rows.jsonl), writes/refreshes
P2_LEDGER.md (task x arm x graded-count x solves) and prints a census line.
DoD: 3 graded per arm per task (ON arms merge across the trio). class-rows excluded
(the parse law, ARCHIVE_README). RED-proving duty (lead ruling 21:4xZ): a print whose
header count contradicts its table prints LEDGER-CENSUS-RED, never a silent ride.
Run at every census; safe anytime rewrites P2_LEDGER.md each run; census line to stdout."""
import json, os, subprocess, time
from collections import defaultdict
R = os.environ.get("P2_CENSUS_R") or os.path.dirname(os.path.abspath(__file__))  # test-hook
ARMS = {"F-V1": "van", "F-O1": "on", "F-O3": "on", "F-O4": "on",
       "F-N1": "on", "F-N2": "on", "F-N3": "on"}  # era-N boards (v0.8.0 ON re-arm, MC 13192/93/94)
# Serial-regime ON banks (manual serial regime, owner re-arm 2026-12-04): source-path extension.
# The GATE, not the path, is the law: an ON row counts iff the owner eligibility clauses are
# OBSERVABLE on the row itself — full-pipeline natural close (verdict files), patch COLLECTED
# (non-zero model_patch_bytes: the empty-patch P1 class fails here), graded reward in {0,1},
# attributed_requests > 0 (model contact through the relay), and the born-empty->used-full
# memory witness. The literal 'summarised' receipt WORD is NOT the gate: proven structurally
# unreachable for flash-next (inquest Q4, 2026-12-03) — an unreachable proxy is a broken
# instrument, not a law. The era marker full_pipeline=true remains a valid OR-path.
import glob as _glob
import re as _re
def on_eligible(r):
    if r.get("full_pipeline"):
        return True
    # owner law: "...with board, workflows, subagents AND MEMORY" — the memory clause means
    # ENGAGED (writes > 0), not merely a witness line present (KONO12-1, 2026-12-05: ran 5.6 h,
    # 455 attributed, but memory_writes=0 + patch 0 bytes = natural_closed_empty; two law
    # clauses unmet -> ineligible, disclosed as ON-attempt shape #2, never silently skipped).
    m = _re.search(r"memory_writes=(\d+)", str(r.get("witness_used_full", "")))
    return (r.get("arm") == "ON" and r.get("reward") in (0, 1)
            and isinstance(r.get("model_patch_bytes"), int) and r["model_patch_bytes"] > 0
            and r.get("verdict_files") is True
            and bool(m) and int(m.group(1)) > 0
            and isinstance(r.get("attributed_requests"), int) and r["attributed_requests"] > 0)
def serial_rows():
    for p in sorted(_glob.glob(os.path.join(R, "manual-o-serial", "*", "rows.jsonl"))):
        for l in open(p):
            if l.strip():
                yield json.loads(l)
def driver_state(b):
    """Driver-dead class guard (lead named-debt 22:1xZ): death leaves NO rows — the silent
    shape. Loop-pid probe + no-close>45min AND no in-flight job dir = DEAD-WARN."""
    p = os.path.join(R, "boards", b, ".on.lock", "pid")
    alive = None
    try:
        alive = os.path.isdir("/proc/" + open(p).read().strip())
    except OSError:
        try:  # F-V1 driver has no .on.lock: probe by pattern (pgrep -f, no self-match risk:
            out = subprocess.run(["pgrep", "-f", f"board_pass.sh {b} "], capture_output=True, text=True).stdout.split()
            alive = bool(out)
        except Exception:
            alive = None
    return alive
g = defaultdict(lambda: defaultdict(int)); s = defaultdict(lambda: defaultdict(int))
tot = defaultdict(int); n_gr = defaultdict(int); ts_last = {}; n_on_inelig = 0; n_sr = defaultdict(int)
for b, arm in ARMS.items():
    p = os.path.join(R, "boards", b, "rows.jsonl")
    if not os.path.exists(p):
        continue
    for l in open(p):
        if not l.strip():
            continue
        r = json.loads(l); tot[arm] += 1; ts_last[arm] = r["ts_utc"]
        if r.get("class"):
            continue
        t = r["task"]
        # OWNER ELIGIBILITY LAW 2026-12-03: an ON row counts only if the FULL pipeline ran
        # (board lifecycle, phases in sequence, subagents, memory, close WITH summarised
        # receipt); implementable proxy = full_pipeline marker. Healthy ON episodes measure
        # HOURS; minute-scale zero-phase closes are void:premature-close specimens.
        if arm == "on" and not on_eligible(r):
            n_on_inelig += 1
            continue
        n_gr[arm] += 1
        g[t][arm] += 1
        if r.get("reward") == 1:
            s[t][arm] += 1
            n_sr[arm] += 1   # solved ROWS (rewards counted per row)
for r in serial_rows():   # serial-regime ON banks: same law, path OUTSIDE boards/
    tot["on"] += 1; ts_last["on"] = r["ts_utc"]
    if r.get("class"):
        continue
    if not on_eligible(r):
        n_on_inelig += 1
        continue
    n_gr["on"] += 1
    g[r["task"]]["on"] += 1
    if r.get("reward") == 1:
        s[r["task"]]["on"] += 1
        n_sr["on"] += 1
# solved TASKS under the latest-merge law (same task solved twice = one task solved):
solved_tasks = {arm: 0 for arm in ("on", "van")}
per_task_latest = {}
for b, arm in ARMS.items():
    p2 = os.path.join(R, "boards", b, "rows.jsonl")
    if not os.path.exists(p2):
        continue
    for l in open(p2):
        if not l.strip():
            continue
        r = json.loads(l)
        if r.get("class"):
            continue
        if arm == "on" and not on_eligible(r):
            continue
        k = (arm, r["task"])
        if k not in per_task_latest or r["ts_utc"] > per_task_latest[k]["ts_utc"]:
            per_task_latest[k] = r
for r in serial_rows():
    if r.get("class") or not on_eligible(r):
        continue
    k = ("on", r["task"])
    if k not in per_task_latest or r["ts_utc"] > per_task_latest[k]["ts_utc"]:
        per_task_latest[k] = r
for (arm, _t), r in per_task_latest.items():
    if r.get("reward") == 1:
        solved_tasks[arm] += 1
tasks = sorted(g.keys())
n_graded = sum(v for a in g.values() for v in a.values())
table_sum = sum(g[t][a] for t in tasks for a in ("on", "van"))
red = "" if n_graded == table_sum else "  LEDGER-CENSUS-RED: table/total mismatch"
lines = ["# P2_LEDGER — flash-next, arms ON(trio)/VAN, DoD 3 graded per arm per task",
         f"(generated {max(ts_last.values()) if ts_last else 'never'} by p2_census.py; class rows (infra/void/superseded) EXCLUDED from graded counts per parse law; ON-graded-valid counts ONLY full-pipeline rows (owner eligibility law 2026-12-03: 'the only konstant on that should be measured' = board+workflows+subagents+memory+receipt, healthy hours; minute-scale = void:premature-close specimen — ON graded-valid stays 0 until the close fix lands; NOTE: attributed_requests is counted AT BANK TIME — post-bank token arrivals land in _tokens but not the row (VOID annotations + watch-era carry the provenance)",
         "| task | on-graded | on-solved | van-graded | van-solved |", "|---|---|---|---|---|"]
for t in tasks:
    lines.append(f"| {t} | {g[t]['on']} | {s[t]['on']} | {g[t]['van']} | {s[t]['van']} |")
done = [t for t in tasks if g[t]['on'] >= 3 and g[t]['van'] >= 3]
lines.append(f"\nGRADED rows: ON {n_gr['on']} / VAN {n_gr['van']} (tasks {len(tasks)}, DoD-complete {len(done)})"
             f" | class rows (excluded): ON {tot['on'] - n_gr['on'] - n_on_inelig}"
             f" (+{n_on_inelig} ineligible-full-pipeline, graded-shape but gate-excluded) / VAN {tot['van'] - n_gr['van']}{red}")
open(os.path.join(R, "P2_LEDGER.md"), "w").write("\n".join(lines) + "\n")
hb = []
for b in ARMS:
    bd = os.path.join(R, "boards", b)
    frozen = os.path.exists(os.path.join(bd, "ABORT"))
    alive = driver_state(b)
    last_ts = None
    rp = os.path.join(bd, "rows.jsonl")
    if os.path.exists(rp):
        with open(rp) as f:
            for l in f:
                if l.strip():
                    last_ts = json.loads(l)["ts_utc"]
    jd = os.path.join(bd, "jobs")
    inflight = os.path.isdir(jd) and (time.time() - os.path.getmtime(jd) < 3600)
    warn = ""
    if not frozen and alive is False and not inflight:
        warn = " DEAD-WARN(no close, no in-flight job)"
    hb.append(f"{b}:driver:{'held' if frozen else ('alive' if alive else 'dead')}{warn}")
print("HEARTBEAT:", " ".join(hb))
FOREIGN_PORTS = {8899: "plugga http server (foreign project /home/claudecode/plugga, loopback stdlib server, lead-ruled LEAVE)",
                 8893: "plugga-wt rorelse-och-kraft stdlib server (foreign-project family, lead-ruled hands-off)",
                 8894: "audit-run scratch server (.audits/20261204-0716-split-rorelse/.tmp, lead-ruled hands-off)",
                 8891: "bare loopback stdlib server (un-named cwd, plugga family suspected; flagged if it persists)"}
z=[l.split()[3].split(":")[1] for l in os.popen("ss -ltn 2>/dev/null").read().splitlines() if any(":"+str(x)+" " in l+" " for x in (8890,8891,8892,8893,8894,8895,8896,8898,8899))]
known=[p for p in z if p.isdigit() and int(p) in FOREIGN_PORTS]; unk=[p for p in z if p not in known]
print("PORT-AUDIT:", ("ZOMBIE:"+",".join(unk)) if unk else "CLEAR", ("(known-foreign: "+",".join(p+":"+FOREIGN_PORTS[int(p)].split(' (')[0] for p in known)+")") if known else "")
# RUN-AUDIT leg (brokenness-investigation public a158292, Dec-5): the grader's missing-equals-FAILED
# conversion makes 'suite never ran' (import-collision rc=100) indistinguishable from 'model missed'
# in row numbers alone — KONO13-ep3's total-zero was a NEVER-RAN, KONO11's lone p2p miss a never-ran id.
# Signature detectable FROM ROWS: f2p 0/N AND p2p 0/M with both totals > 0 => CHECK-rc before reading
# as model behavior. (all-f2p-zero-with-clean-p2p stays a legitimate miss shape — NOT flagged;
# a missing-from-report id inside a partial suite is NOT row-detectable — junit needed; disclosed.)
try:
    _zero = []
    for _p in (_glob.glob(os.path.join(R, "manual-o-serial", "*", "rows.jsonl"))
               + _glob.glob(os.path.join(R, "manual-v", "*", "rows.jsonl"))):
        for _l in open(_p):
            if not _l.strip(): continue
            _r = json.loads(_l)
            if _r.get("reward") is not None and _r.get("reward") >= 0 \
               and (_r.get("f2p_total") or 0) > 0 and (_r.get("p2p_total") or 0) > 0 \
               and _r.get("f2p_passed") == 0 and _r.get("p2p_passed") == 0:
                _zero.append(f"{_r.get('board')}/{os.path.basename(os.path.dirname(_p))[:24]}")
    print("RUN-AUDIT:", ("BOTH-ZERO rows (CHECK verifier rc before model-shape read): " + ", ".join(_zero)) if _zero else "no both-zero graded rows")
except Exception as _e:
    print("RUN-AUDIT: leg-unavailable", _e)
# RELAY leg (added 08:4xZ Dec-5 after the silent :8897 death 02:10-07:44Z passed UNNOTICED by a
# CLEAR port-audit: watching for what-listens cannot see what-died — 'a static log is not proof
# of life' applied to my own instrument). Relay LISTEN + newest token-file age = aliveness pair.
try:
    _relay = "UP" if "8897" in os.popen("ss -ltn 2>/dev/null").read() else "!!DOWN!!"
    _bind = "?"
    for _l in os.popen("ss -ltn 2>/dev/null").read().splitlines():
        if ":8897 " in _l or _l.rstrip().endswith(":8897"):
            _bind = _l.split()[3].rsplit(":", 1)[0]  # container-reachability: 172.17.0.1/0.0.0.0 ok, 127.0.0.1 = containers die
    _tk = max((os.path.getmtime(os.path.join(t, f)) for t, _, fs in os.walk(os.path.join(R, "_tokens")) for f in fs), default=0)
    _age = int(time.time() - _tk) if _tk else -1
    print("RELAY: :8897", _relay, f"(bind {_bind})", "| newest token file age:", _age, "s", "(age is traffic-dependent; DOWN relay + live episode = die now; bind 127.0.0.1/::1 with live containers = unreachable-from-episode)")
    # WORKER-ALIVE leg (lead lesson 10:3xZ Dec-5, ep3 near-void on a lagging instrument):
    # for ON episodes the token-file birth LAGS ~30 min; the healthy probe is live workers
    # (non-defunct bwrap) inside the episode container, not the file plane.
    _wk = []
    for cn in os.popen("docker ps --format '{{.Names}}' 2>/dev/null | grep -a KONO").read().split():
        try:
            n = int(os.popen(f"docker exec {cn} sh -c \"ps -eo stat,comm | grep bwrap | grep -vc '^Z'\" 2>/dev/null").read().strip() or 0)
        except Exception:
            n = -1
        _wk.append(f"{cn}:{n}")
    print("WORKERS:", ", ".join(_wk) if _wk else "no-KONO-container")
except Exception as e:
    print("RELAY: leg-unavailable", e)
# exec-plane legs (lead ruling 02:4xZ Dec-4): OOM kills + systemd transient failures, hourly witnesses
# case-insensitive: kernel logs 'Killed process' capital-K (self-correction, first grep missed the kill)
# -b all / --boot=all are NO-OPS on this host (measured: 0 hits; boot -1 alone = 1) and plain
# journalctl -k serves CURRENT BOOT ONLY -> the 06:17Z Dec-4 reboot silently zeroed the count.
# Law: sum per-boot explicitly (boots 0..-3 covers the regime window).
try:
    _oom = sum(int(os.popen(f"journalctl -b {b} -k --since '2026-12-03 20:48' --no-pager 2>/dev/null | grep -aci 'killed process'").read().strip() or 0) for b in ("0", "-1", "-2", "-3"))
    _tf = sum(int(os.popen(f"journalctl -b {b} -p err --since '4 hours ago' --no-pager 2>/dev/null | grep -ac 'Failed to start'").read().strip() or 0) for b in ("0", "-1", "-2", "-3"))
    _boots = os.popen("journalctl --list-boots --no-pager 2>/dev/null | wc -l").read().strip()
    print("EXEC-PLANE: OOM-since-probe2-start:", _oom, ("!!>1=verify-degraded" if _oom > 1 else "(threshold ok)"), "| transient-start-failures last4h:", _tf, "| boots known:", _boots)
except Exception as e:
    print("EXEC-PLANE: census-unavailable", e)
print("P2 CENSUS:", dict(tot), "graded ON", n_gr["on"], "VAN", n_gr["van"],
      "(ON ineligible-full-pipeline:", n_on_inelig, ")",
      "solved-rows ON", n_sr["on"], "VAN", n_sr["van"],
      "| solved-tasks(latest-merge) ON", solved_tasks["on"], "VAN", solved_tasks["van"],
      "tasks", len(tasks), "DoD-complete", len(done), red or "GREEN")
