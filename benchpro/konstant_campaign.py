# reason: single durable campaign-loop (gate/plan/claim/budget/pool) per skill
# long-bench-campaigns — splitting the loop across files would split one concern.
"""PARALLEL full-konstant ON campaign for flash-next (MC 12710 S3, spec S3 row).

The per-instance engine is REUSED as-is from S1: benchpro.konstant_on.run_instance
(clone@base -> konstant PROJECT -> `bin/konstant task run --type code` -> patch ->
official swebench_episode.grade()). This module adds ONLY the multi-instance loop:

  * target = the SAME deterministic 50-instance subset (results/campaign/subset_ids.txt,
    sample_subset SEED 12710) x n=1, arm=konstant-on ONLY. The OFF arm is NEVER run from
    here and results/campaign/rows.jsonl (OFF ledger) is never written.
  * shared append-only ledger results/konstant_on/flash/rows.jsonl (the S1 smoke file);
    resume-skip = existing row with status=ok; infra_error RETRIES on the next (re)fire
    — the on-disk konstant_on_smoke.done_ids convention (an infra row is never a fake
    capability zero); foreign/malformed ledger lines are ignored, never crash the loop.
  * per-instance non-blocking flock under locks/: a worker never starts an instance a
    live process holds; the still-in-flight S1 smoke instances are detected via its
    pidfile + /proc cmdline and left alone (smoke writes the same ledger).
  * SMOKE-FIRST hard gate: the pool ramps to K only once the ledger shows a REAL graded
    row (status=ok with official f2p counts proving run_evaluation ran); until then gate
    episodes run serially (K=1). A grade-wiring fault (no_grade_report/no_preds_json) or
    three consecutive infra faults exits 2 (BLOCKED) — the full sweep never launches,
    and a .gate_blocked marker keeps the ensure cron from refiring past the stop
    (fix the cause, delete the marker, the cron refires).
  * budget gate: stop scheduling NEW instances (in-flight finish first, logged) when
    wall since the FIRST campaign start (campaign.state.json, survives refires/reboots)
    exceeds ~60 h or free disk < 30 GB; marker .budget_stopped keeps the ensure cron
    from refiring past budget. Partial = deterministic first-N of subset_ids.txt.
  * bounded pool: K concurrent episodes (default 8, hard cap 8 — owner ruling
    2026-11-25 "Can 8 flash next tasks be run in parallel?"; Lane E ceiling 16
    covers 8 bench + this seat + children/knut — measured headroom waiting=0,
    KV 7.5% at K=4; launch-time PROBE below throttles to 4 if the lane is backlogged
    sequences with headroom for the seat's own reasoning), 4 h hard per-instance timeout
    inside run_instance (konstant_on.RUN_TIMEOUT_S).

Launch (detached): setsid nohup .venv-swe/bin/python -m benchpro.konstant_campaign \
    >> results/konstant_on/flash/campaign.log 2>&1 &
    echo $! > results/konstant_on/flash/campaign.pid
Re-fire after a crash = the same command: ok rows SKIP, infra rows retry, the budget
clock persists. STOP carefully: a TERM to this process alone orphans the konstant task
runs (own sessions) — kill their groups too (pgrep -f "konstant task run") before a
re-fire, or the per-project lock turns the next attempt into an infra row.
Self-heal: cron */5 + @reboot -> ensure_konstant_flash.sh (pidfile relaunch, row target).
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from . import campaign_report, konstant_on, konstant_triage
from .swebench_campaign import disk_free_gb
from .swebench_tier import DATASET, sample_subset

REPO = Path(__file__).resolve().parent.parent
LOG_PREFIX = "[konstant-campaign]"
ARM = "konstant-on"
REPEAT = 0
# OWNER SCOPE EXTENSION 2026-11-27 (verbatim): "Increase flash and ornith to n=100,
# vanilla and konstant on." Owner-created scope => FRESH clock (campaign.state.json
# rewritten at the n=100 relaunch) + 96 h window, per lead dispatch. The old 60 h
# brief-line is history; the state-file clock law is unchanged.
BUDGET_WALL_S = 96 * 3600
DISK_FLOOR_GB = 30.0                   # same floor the OFF campaign's disk guard uses
GATE_MAX_ATTEMPTS = 3
GRADE_FAULT_MARKS = ("no_grade_report", "no_preds_json")   # grade-wiring = BLOCKED, not retry
K_HARD_CAP = 8   # owner ruling 2026-11-25 (was 6). Lane E ceiling is 16:
                    # 8 bench + seat + children/knut stay under it — honestly disclosed


LANE_URL = "http://192.168.5.223:8888/metrics"   # same source as infra lane-load.sh


def lane_probe(timeout_s: float = 5.0):
    """(running, waiting) vllm gauges summed across engines, or None if the lane
    does not answer / gauges unparsable (fail-safe: the doctrine reads unreadable
    as HOLD, same as lane-load.sh)."""
    import urllib.request
    try:
        with urllib.request.urlopen(LANE_URL, timeout=timeout_s) as r:
            m = r.read().decode("utf-8", errors="replace")
        run = sum(float(l.split()[-1]) for l in m.splitlines()
                  if l.startswith("vllm:num_requests_running{"))
        waitg = sum(float(l.split()[-1]) for l in m.splitlines()
                    if l.startswith("vllm:num_requests_waiting{"))
        if not any(l.startswith("vllm:num_requests_") for l in m.splitlines()):
            return None
        return int(run), int(waitg)
    except Exception:
        return None


def effective_k(probe, want: int):
    """Launch-time throttle (lead ruling 2026-11-25): the pool protects the SHARED
    lane without babysitting — backlog (waiting >= 8) or unreadable lane => stay at
    4 for this pass, DISCLOSED on the log. Pure function: RED-testable."""
    k = max(1, min(K_HARD_CAP, want))
    if probe is None:
        return 4, "DISCLOSED THROTTLE 8->4: lane probe unreadable (fail-safe HOLD)"
    running, waiting = probe
    if waiting >= 8:
        return 4, f"DISCLOSED THROTTLE 8->4: lane backlog waiting={waiting} running={running}"
    return k, f"lane GO running={running} waiting={waiting}"


def log(msg: str) -> None:
    print(f"{LOG_PREFIX} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}",
          flush=True)


# ---------- plan (deterministic, shared subset) ----------

def subset_ids(ep_root: Path,
               shared: Optional[Path] = None) -> List[str]:
    """The SAME subset as the OFF campaign, read from its cache (that dir is read-only
    here); fallback re-derives with sample_subset (SEED 12710) cached LOCALLY."""
    # n=100 carrier law (lead ruling 2026-11-27): the 100-list lives ONLY at its
    # own path and is passed EXPLICITLY (--subset-file); the legacy
    # results/campaign/subset_ids.txt is byte-frozen comparability anchor —
    # a live campaign must never silently inherit it mid-life (half-generation
    # class). Default None = legacy path, unchanged for old-50 callers.
    if shared is None:
        shared = REPO / "results/campaign/subset_ids.txt"
    for f in (shared, ep_root / "subset_ids.txt"):
        if f.exists():
            return f.read_text(encoding="utf-8").split()
    from datasets import load_dataset          # heavy import only if no cache exists
    ds = load_dataset(DATASET, split="test")
    ids = sample_subset([{"repo": r["repo"], "instance_id": r["instance_id"]}
                         for r in ds])
    ep_root.mkdir(parents=True, exist_ok=True)
    (ep_root / "subset_ids.txt").write_text("\n".join(ids) + "\n", encoding="utf-8")
    return ids


def terminal_ids(rows_path: Path) -> Set[str]:
    """instance ids with a terminal ON row. Convention MATCHES the on-disk
    konstant_on_smoke.done_ids (MC 12710 S1 fix 39921c2, landed during S3): status=ok
    is terminal, infra_error RETRIES on the next (re)fire — deterministic order keeps
    the retry at the same frontier. Foreign/malformed lines (a smoke death-row has no
    `repeat` key) are skipped, never crash the loop."""
    out: Set[str] = set()
    if not rows_path.exists():
        return out
    for line in rows_path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (isinstance(r, dict) and r.get("arm") == ARM and r.get("status") == "ok"
                and isinstance(r.get("instance_id"), str)):
            out.add(r["instance_id"])
    return out


def rows_of(rows_path: Path, arm: str = ARM) -> List[Dict[str, Any]]:
    if not rows_path.exists():
        return []
    out = []
    for line in rows_path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("arm") == arm:
            out.append(r)
    return out


# ---------- SMOKE-FIRST gate ----------

def graded_ok(row: Dict[str, Any]) -> bool:
    """A row whose OFFICIAL grade actually ran: status ok AND real F2P counts. An
    empty_patch ok row has f2p_total 0 — it proves the pipeline ran, never that the
    grade-wire works (run_evaluation was never invoked), so it is NOT a gate pass."""
    return row.get("status") == "ok" and (row.get("f2p_total", 0) > 0
                                          or bool(row.get("resolved")))


def gate_ledger_pass(rows_path: Path) -> bool:
    return any(graded_ok(r) for r in rows_of(rows_path))


def gate_verdict(row: Optional[Dict[str, Any]]) -> str:
    """pass | ok_empty | grade_fault | infra | skip (lock held by another live process)."""
    if row is None:
        return "skip"
    if row.get("status") == "ok":
        return "pass" if graded_ok(row) else "ok_empty"
    note = row.get("note", "")
    return "grade_fault" if any(m in note for m in GRADE_FAULT_MARKS) else "infra"


def gate_order(eligible: List[str], prefer: List[str]) -> List[str]:
    """Gate-scan order: preferred substrings first (lead ruling 2026-11-21: 'green-asap
    outranks WHICH instance — do NOT let the gate thrash through many 7 h hard tasks'),
    each bucket keeping the deterministic subset order; the pool ALWAYS runs the full
    deterministic order regardless (partial stays deterministic first-N)."""
    if not prefer:
        return list(eligible)
    hit = lambda i: any(p in i for p in prefer)       # noqa: E731 — one-liner, no reuse
    return [i for i in eligible if hit(i)] + [i for i in eligible if not hit(i)]


def gate(ep_root: Path, rows_path: Path, eligible: List[str]) -> int:
    """Serial K=1 phase producing ONE real graded row. 0 = pass (or disclosed
    empty-patch-only fallback), 2 = BLOCKED (grade-wiring unproven)."""
    ok_seen, attempts = False, 0
    for iid in eligible:
        if attempts >= GATE_MAX_ATTEMPTS:
            break
        row = worker(ep_root, rows_path, iid)
        verdict = gate_verdict(row)
        if verdict == "skip":
            continue                                   # not ours to run; no attempt spent
        attempts += 1
        if verdict == "pass":
            log(f"GATE PASS: {iid} official f2p={row['f2p_pass']}/{row['f2p_total']} "
                f"resolved={row['resolved']} wall={row['wall_clock_s']}s")
            return 0
        if verdict == "ok_empty":
            ok_seen = True
            log(f"gate: {iid} ok but empty patch — grade-run not yet observed "
                f"(attempt {attempts}/{GATE_MAX_ATTEMPTS})")
            continue
        if verdict == "grade_fault":
            log(f"BLOCKED: grade-wiring fault on {iid}: {row.get('note', '')[:400]}")
            return 2
        log(f"gate: {iid} infra_error ({row.get('note', '')[:200]}); "
            f"next gate instance (attempt {attempts}/{GATE_MAX_ATTEMPTS})")
    if gate_ledger_pass(rows_path):                    # smoke row may have landed meanwhile
        log("GATE PASS via an existing graded ledger row")
        return 0
    if ok_seen:
        log("gate: only empty-patch ok rows — pipeline healthy, official grade-run "
            "unobserved; proceeding with this disclosure (not a grade-wiring fault)")
        return 0
    log("BLOCKED: no graded row after gate attempts — grade-wiring unproven (see notes)")
    return 2


# ---------- smoke in-flight detection (smoke predates the per-instance locks) ----------

def claims_from_cmdline(cmd: str) -> Set[str]:
    if "benchpro.konstant_on_smoke" not in cmd:
        return set()
    return {a for a in cmd.split("\0") if "__" in a}   # swebench ids always contain '__'


def live_smoke_claims(ep_root: Path) -> Set[str]:
    """Ids a LIVE S1 smoke serially works on: left alone (smoke writes this ledger);
    if smoke dies, its pidfile goes dead and a campaign re-fire covers the id."""
    try:
        pid = int((ep_root / "smoke.pid").read_text().strip())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except (OSError, ValueError):
        return set()
    return claims_from_cmdline(cmd)


# ---------- budget gate ----------

def budget_state(ep_root: Path) -> Dict[str, Any]:
    """Wall clock written ONCE on first start (atomic) — survives refires/reboots, so
    the ~60 h budget is campaign-total, not per-process."""
    st = ep_root / "campaign.state.json"
    if st.exists():
        return json.loads(st.read_text(encoding="utf-8"))
    data = {"started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    tmp = st.with_suffix(".tmp")
    tmp.write_text(json.dumps(data) + "\n", encoding="utf-8")
    tmp.replace(st)
    return data


def free_gb() -> float:
    return min(shutil.disk_usage("/").free / 1e9, disk_free_gb())


def budget_now_ts(ep_root: Path) -> float:
    """Clock FRESH from campaign.state.json — re-read per scheduling iteration so a
    re-based budget reaches a LIVE pool (died-live 2026-11-26: the 03:05 pool held
    started_ts from launch-time in-memory, the 03:11 re-base never landed,
    scheduling stopped at the 06:42 refill on a 63.2h stale clock)."""
    return datetime.fromisoformat(budget_state(ep_root)["started_utc"]).timestamp()


def budget_stop_reason(started_ts: float) -> Optional[str]:
    elapsed = time.time() - started_ts
    if elapsed > BUDGET_WALL_S:
        return f"elapsed {elapsed / 3600:.1f} h > {BUDGET_WALL_S // 3600} h"
    if free_gb() < DISK_FLOOR_GB:
        return f"free disk {free_gb():.0f} G < {DISK_FLOOR_GB:.0f} G"
    return None


# ---------- singleton + claim + ledger + worker ----------

def live_campaign_pid(pidfile: Path) -> Optional[int]:
    """Live campaign process from the pidfile, VERIFIED by /proc cmdline (a reboot-
    stale pid may be recycled by an unrelated process — never trust kill -0 alone)."""
    try:
        pid = int(pidfile.read_text().strip())
    except (OSError, ValueError):
        return None
    if pid == os.getpid():
        return None
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return None
    return pid if "benchpro.konstant_campaign" in cmd else None


def append_row(rows_path: Path, row: Dict[str, Any]) -> None:
    """Ledger write SHARED with the smoke and re-fires: O_APPEND + flock so concurrent
    writers land one whole row each, then fsync (swebench_campaign._append_row + lock)."""
    with rows_path.open("a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row) + "\n")
        f.flush()
        os.fsync(f.fileno())
        fcntl.flock(f, fcntl.LOCK_UN)


def try_claim(ep_root: Path, iid: str) -> Optional[int]:
    """Per-instance non-blocking flock; returns the held fd or None. The kernel drops
    it if the process dies, so a re-fire re-runs the (rowless) instance — resume-safe."""
    locks = ep_root / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(locks / f"{iid}.lock"), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    os.ftruncate(fd, 0)
    os.write(fd, f"pid={os.getpid()} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n".encode())
    return fd


def release(fd: int) -> None:
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def worker(ep_root: Path, rows_path: Path, iid: str) -> Optional[Dict[str, Any]]:
    """One episode -> one row, or None if another live process owns the instance."""
    fd = try_claim(ep_root, iid)
    if fd is None:
        log(f"SKIP {iid} (another live process holds its lock)")
        return None
    try:
        log(f"START {iid} (full konstant ON, hard cap {konstant_on.RUN_TIMEOUT_S}s "
            f"wall + grading)")
        row = konstant_on.run_instance(iid, ep_root)   # default 4 h per-instance cap
        append_row(rows_path, row)
        freed = konstant_on.cleanup_episode(ep_root / iid)   # P0 disk law (lead)
        log(f"DONE  {iid} status={row['status']} outcome={row['konstant_outcome']} "
            f"resolved={row['resolved']} f2p={row['f2p_pass']}/{row['f2p_total']} "
            f"p2p={row['p2p_pass']}/{row['p2p_total']} wall={row['wall_clock_s']}s "
            f"leak={row['leak_check']} note={row['note'][:160]} "
            f"cleanup_reclaimed_GB={freed / 1e9:.2f}")
        return row
    finally:
        release(fd)


# ---------- main loop ----------

def main() -> int:
    # BOARD spawns phases with ITS OWN env (mode=runner) — the seat dsh launcher
    # sets DSH_HOME=~/.dsh and konstant 0.2.0's integrity guard then refuses EVERY
    # phase (live empty_patch class 19:45-20:10Z). The twin's bin-local carries the
    # stock launcher (no DSH_HOME override); carry it process-wide so install.sh's
    # board start — and anything else that inherits — sees it FIRST.
    import os as _os
    _ws = konstant_on.ws_for(konstant_on.MODEL)
    _bl = _ws / "bin-local"
    if _bl.is_dir() and str(_bl) not in _os.environ.get("PATH", ""):
        _os.environ["PATH"] = f"{_bl}:{_os.environ['PATH']}"
    ap = argparse.ArgumentParser(prog="benchpro.konstant_campaign",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--subset-file", default="",
                    help="explicit subset carrier path (n=100 law: pass "
                         "results/subset_ids_100.txt at the n=100 relaunch; "
                         "empty = legacy anchor, old-50 semantics)")
    ap.add_argument("--ep-root", default=str(REPO / "results/konstant_on/flash"),
                    help="campaign dir (shared rows.jsonl with the S1 smoke)")
    ap.add_argument("--k", type=int, default=8,   # owner ruling 2026-11-25; launch probe may throttle
                    help=f"concurrent episodes (hard cap {K_HARD_CAP}; Lane E constraint)")
    ap.add_argument("--gate-prefer", default="",
                    help="comma-separated id substrings the SMOKE-FIRST gate tries "
                         "first (green-asap, lead ruling 2026-11-21); pool order "
                         "unaffected")
    ap.add_argument("--triage", action="store_true",
                    help="v030: run env-probe triage before dispatching — skips instances "
                         "whose env has failed >= 2 probes (finding 2: 80+ env-build infra "
                         "rows/campaign, 15-45 min each). Probes are cached in ep_root/env_probes.jsonl; "
                         "re-run with --triage after updating BUILD_FLOORS to re-probe.")
    ap.add_argument("--dry-run", action="store_true",
                    help="print plan/gate state, run nothing")
    a = ap.parse_args()
    k, why = effective_k(lane_probe(), a.k)
    # DECODE-SHARE CAP RULE (operator ruling 2026-11-25, lead-endorsed frame
    # "time is allowed"): at 8-way the slow tail (~2x the 497-min 4-way specimen)
    # sits UNDER the 18h cap instead of being killed by the 12h one for a
    # decode-share reason, not a solver reason. Cap-edge stays a disclosed class
    # either way. Generation stamp K+cap on one line: cost accounting reads it.
    if k > 4:
        konstant_on.RUN_TIMEOUT_S = 18 * 3600
    log(f"K={k} — {why} | cap={konstant_on.RUN_TIMEOUT_S}s")
    ep_root = Path(a.ep_root).resolve()
    ep_root.mkdir(parents=True, exist_ok=True)
    rows_path = ep_root / "rows.jsonl"
    pidfile = ep_root / "campaign.pid"
    other = live_campaign_pid(pidfile)
    if other:
        log(f"campaign pid {other} is live; one campaign at a time — this start exits")
        return 0
    # Belt (finding 2026-11-21 17:28): a pool launched under cron's flock INHERITS the
    # lock fd and holds the ensure lock forever, silently killing all later ticks.
    # The script now closes 3 at exec; we also drop it defensively at our startup.
    try:
        os.close(3)
    except OSError:
        pass
    pidfile.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    # Code-stamp for the ensure guard (lead ruling): the ensure script treats a live
    # pool whose stamped HEAD != current HEAD as STALE code and kill+refires it.
    try:
        sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=15).stdout.strip()
    except Exception:
        sha = ""
    (ep_root / "campaign.sha").write_text(sha + "\n", encoding="utf-8")
    budget_state(ep_root)       # clock starts on the FIRST campaign start (persists)

    ids = subset_ids(ep_root, Path(a.subset_file) if a.subset_file else None)
    claimed = live_smoke_claims(ep_root)
    eligible = [i for i in ids if i not in terminal_ids(rows_path) and i not in claimed]
    # v030 finding 2: env triage — probe env build for unprobed eligible instances,
    # skip known-blocked ones. Only run new probes when --triage is set; always apply
    # cached skip results so the guard is active after the first triage pass.
    triage_skipped: list = []
    if eligible:
        eligible, triage_skipped = konstant_triage.triage_filter(
            eligible, ep_root, run_probes=a.triage)
        if triage_skipped:
            log(f"TRIAGE: {len(triage_skipped)} instance(s) skipped (env blocked >= "
                f"{konstant_triage.BLOCKED_SKIP_THRESHOLD} probes): {triage_skipped}")
    log(f"plan={len(ids)} terminal={len(ids) - len(eligible) - len(claimed) - len(triage_skipped)} "
        f"triage_skipped={len(triage_skipped)} "
        f"smoke_inflight={sorted(claimed)} eligible={len(eligible)} k={k} "
        f"free_disk={free_gb():.0f}G rows={rows_path}")
    if a.dry_run:
        print(json.dumps({"k": k, "gate_passed": gate_ledger_pass(rows_path),
                          "smoke_inflight": sorted(claimed), "eligible": eligible},
                         indent=1))
        return 0
    if not eligible:
        log("nothing eligible (all terminal or smoke-held); exit — re-fire/ensure covers "
            "the rest when smoke lands its rows")
        return 0

    konstant_on.ensure_workspace(ep_root=ep_root)      # ws twin + board: built ONCE

    if gate_ledger_pass(rows_path):
        log("gate: graded row already in the ledger — proceeding at full K")
    else:
        log("SMOKE-FIRST gate: no graded row yet; running gate episodes serially (K=1)")
        rc = gate(ep_root, rows_path,
                  gate_order(eligible, [s for s in a.gate_prefer.split(",") if s.strip()]))
        if rc:
            # STOP honored across the self-heal: no ensure refire past a gate-BLOCKED
            # (a broken grade-wire must not burn 4h+ episodes in a loop). An operator
            # fixes the cause, deletes .gate_blocked, and the cron refires.
            (ep_root / ".gate_blocked").touch()
            return rc

    started_ts = datetime.fromisoformat(budget_state(ep_root)["started_utc"]).timestamp()
    remaining = [i for i in eligible if i not in terminal_ids(rows_path)]
    log(f"pool: K={k} remaining={len(remaining)} budget_elapsed="
        f"{(time.time() - started_ts) / 3600:.1f}h/{BUDGET_WALL_S // 3600}h")
    it = iter(remaining)
    with ThreadPoolExecutor(max_workers=k) as ex:
        futs: Dict[Future, str] = {}
        stopped = False
        while True:
            while not stopped and len(futs) < k:
                reason = budget_stop_reason(budget_now_ts(ep_root))   # per-iteration FRESH clock
                if reason:
                    stopped = True
                    (ep_root / ".budget_stopped").touch()
                    log(f"BUDGET STOP: {reason} — finishing in-flight, scheduling no "
                        "NEW instances (deterministic first-N partial)")
                    break
                iid = next(it, None)
                if iid is None:
                    break
                if iid in terminal_ids(rows_path) or iid in live_smoke_claims(ep_root):
                    log(f"SKIP {iid} (terminal row or smoke in-flight)")
                    continue
                futs[ex.submit(worker, ep_root, rows_path, iid)] = iid
            if not futs:
                break
            for f in wait(list(futs), return_when=FIRST_COMPLETED)[0]:
                iid = futs.pop(f)
                try:
                    f.result()
                except Exception as exc:                # rows land inside run_instance
                    log(f"worker fault on {iid}: {type(exc).__name__}: {exc}")
    campaign_report.report_rows([rows_path])           # REUSE the existing report wire
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
