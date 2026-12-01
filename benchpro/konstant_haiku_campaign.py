"""Full-konstant ON campaign for claude-haiku-4-5 (MC 12710 subscription arm).

Same per-instance engine as the flash campaign (benchpro.konstant_on.run_instance) —
clone@base -> konstant PROJECT -> `bin/konstant task run --type code` -> patch ->
official swebench_episode.grade() — with two differences:

  * model = MODEL_HAIKU (claude-haiku-4-5): harness.name = "claude" in the twin toml,
    so each phase is a `claude -p --model claude-haiku-4-5` process (Claude subscription,
    no API key, no lane endpoint).
  * K=1 (default): claude's rolling rate limit requires sequential runs; the --k flag
    allows overriding if the subscription allows it.

Same deterministic 50-instance subset; shared ledger rows.jsonl in results/konstant_on/haiku/.
infra_error RETRIES on the next re-fire; status=ok rows SKIP. Budget gate: 60 h wall or
< 30 GB free. SMOKE-FIRST gate: runs K=1 until a real graded row lands.

Launch (detached):
    setsid nohup .venv-swe/bin/python -m benchpro.konstant_haiku_campaign \\
        >> results/konstant_on/haiku/campaign.log 2>&1 &
    echo $! > results/konstant_on/haiku/campaign.pid

Re-fire = same command. Singleton guard prevents double-launch. The ensure_haiku.sh cron
fires every 5 min + @reboot.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from . import campaign_report, konstant_on
from .konstant_on import MODEL_HAIKU
from .konstant_campaign import (
    BUDGET_WALL_S, DISK_FLOOR_GB, GATE_MAX_ATTEMPTS, GRADE_FAULT_MARKS, K_HARD_CAP,
    append_row, budget_state, free_gb, budget_stop_reason,
    gate_ledger_pass, gate_order, gate_verdict, graded_ok,
    rows_of, subset_ids, terminal_ids, try_claim, release,
)
from .swebench_campaign import disk_free_gb
from .swebench_tier import DATASET, sample_subset

REPO = Path(__file__).resolve().parent.parent
LOG_PREFIX = "[haiku-campaign]"
ARM = "konstant-on"
REPEAT = 0


def log(msg: str) -> None:
    print(f"{LOG_PREFIX} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}",
          flush=True)


# ---------- singleton ----------

def live_campaign_pid(pidfile: Path) -> Optional[int]:
    """Live haiku campaign from the pidfile, verified by /proc cmdline."""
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
    return pid if "benchpro.konstant_haiku_campaign" in cmd else None


# ---------- gate (K=1 serial, calls haiku worker) ----------

def gate(ep_root: Path, rows_path: Path, eligible: List[str]) -> int:
    """Serial K=1 gate producing ONE real graded row. 0=pass, 2=BLOCKED."""
    ok_seen, attempts = False, 0
    for iid in eligible:
        if attempts >= GATE_MAX_ATTEMPTS:
            break
        row = worker(ep_root, rows_path, iid)
        verdict = gate_verdict(row)
        if verdict == "skip":
            continue
        attempts += 1
        if verdict == "pass":
            log(f"GATE PASS: {iid} official f2p={row['f2p_pass']}/{row['f2p_total']} "
                f"resolved={row['resolved']} wall={row['wall_clock_s']}s")
            return 0
        if verdict == "ok_empty":
            ok_seen = True
            log(f"gate: {iid} ok but empty patch (attempt {attempts}/{GATE_MAX_ATTEMPTS})")
            continue
        if verdict == "grade_fault":
            log(f"BLOCKED: grade-wiring fault on {iid}: {row.get('note', '')[:400]}")
            return 2
        log(f"gate: {iid} infra_error ({row.get('note', '')[:200]}); "
            f"next gate instance (attempt {attempts}/{GATE_MAX_ATTEMPTS})")
    if gate_ledger_pass(rows_path):
        log("GATE PASS via an existing graded ledger row")
        return 0
    if ok_seen:
        log("gate: only empty-patch ok rows — proceeding with this disclosure")
        return 0
    log("BLOCKED: no graded row after gate attempts")
    return 2


# ---------- worker (haiku model) ----------

def worker(ep_root: Path, rows_path: Path, iid: str) -> Optional[Dict[str, Any]]:
    """One haiku episode -> one row, or None if another process holds the lock."""
    fd = try_claim(ep_root, iid)
    if fd is None:
        log(f"SKIP {iid} (another live process holds its lock)")
        return None
    try:
        log(f"START {iid} (haiku konstant ON, timeout {konstant_on.RUN_TIMEOUT_S}s)")
        row = konstant_on.run_instance(iid, ep_root, model=MODEL_HAIKU)
        append_row(rows_path, row)
        freed = konstant_on.cleanup_episode(ep_root / iid)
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
    ap = argparse.ArgumentParser(prog="benchpro.konstant_haiku_campaign",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--ep-root", default=str(REPO / "results/konstant_on/haiku"),
                    help="campaign dir (ledger rows.jsonl)")
    ap.add_argument("--k", type=int, default=1,
                    help="concurrent episodes (default 1; claude rate limit)")
    ap.add_argument("--gate-prefer", default="",
                    help="comma-separated id substrings the gate tries first")
    ap.add_argument("--dry-run", action="store_true",
                    help="print plan/gate state, run nothing")
    a = ap.parse_args()
    k = max(1, min(K_HARD_CAP, a.k))
    ep_root = Path(a.ep_root).resolve()
    ep_root.mkdir(parents=True, exist_ok=True)
    rows_path = ep_root / "rows.jsonl"
    pidfile = ep_root / "campaign.pid"
    other = live_campaign_pid(pidfile)
    if other:
        log(f"campaign pid {other} is live; one campaign at a time — this start exits")
        return 0
    pidfile.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    try:
        sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=15).stdout.strip()
    except Exception:
        sha = ""
    (ep_root / "campaign.sha").write_text(sha + "\n", encoding="utf-8")
    budget_state(ep_root)

    ids = subset_ids(ep_root)
    eligible = [i for i in ids if i not in terminal_ids(rows_path)]
    log(f"plan={len(ids)} terminal={len(ids) - len(eligible)} eligible={len(eligible)} "
        f"k={k} model={MODEL_HAIKU} free_disk={free_gb():.0f}G rows={rows_path}")
    if a.dry_run:
        print(json.dumps({"k": k, "model": MODEL_HAIKU,
                          "gate_passed": gate_ledger_pass(rows_path),
                          "eligible": eligible}, indent=1))
        return 0
    if not eligible:
        log("nothing eligible (all terminal); done")
        return 0

    konstant_on.ensure_workspace(model=MODEL_HAIKU, ep_root=ep_root)

    if gate_ledger_pass(rows_path):
        log("gate: graded row already in ledger — proceeding")
    else:
        log("SMOKE-FIRST gate: no graded row yet; running K=1 gate episodes")
        prefer = [s for s in a.gate_prefer.split(",") if s.strip()]
        rc = gate(ep_root, rows_path, gate_order(eligible, prefer))
        if rc:
            (ep_root / ".gate_blocked").touch()
            return rc

    started_ts = datetime.fromisoformat(budget_state(ep_root)["started_utc"]).timestamp()
    remaining = [i for i in eligible if i not in terminal_ids(rows_path)]
    log(f"pool: K={k} remaining={len(remaining)} budget_elapsed="
        f"{(time.time() - started_ts) / 3600:.1f}h/{BUDGET_WALL_S // 3600}h")

    # Sequential loop (K=1 default) — no ThreadPoolExecutor needed but kept for K>1 support
    if k == 1:
        stopped = False
        for iid in remaining:
            if stopped:
                break
            reason = budget_stop_reason(started_ts)
            if reason:
                stopped = True
                (ep_root / ".budget_stopped").touch()
                log(f"BUDGET STOP: {reason}")
                break
            if iid in terminal_ids(rows_path):
                log(f"SKIP {iid} (terminal row)")
                continue
            worker(ep_root, rows_path, iid)
    else:
        from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
        it = iter(remaining)
        with ThreadPoolExecutor(max_workers=k) as ex:
            futs: Dict[Future, str] = {}
            stopped = False
            while True:
                while not stopped and len(futs) < k:
                    reason = budget_stop_reason(started_ts)
                    if reason:
                        stopped = True
                        (ep_root / ".budget_stopped").touch()
                        log(f"BUDGET STOP: {reason}")
                        break
                    iid = next(it, None)
                    if iid is None:
                        break
                    if iid in terminal_ids(rows_path):
                        log(f"SKIP {iid} (terminal row)")
                        continue
                    futs[ex.submit(worker, ep_root, rows_path, iid)] = iid
                if not futs:
                    break
                for f in wait(list(futs), return_when=FIRST_COMPLETED)[0]:
                    iid = futs.pop(f)
                    try:
                        f.result()
                    except Exception as exc:
                        log(f"worker fault on {iid}: {type(exc).__name__}: {exc}")

    campaign_report.report_rows([rows_path])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
