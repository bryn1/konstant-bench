"""Detached S1 smoke for the full-konstant ON arm (MC 12710 S1): 1–2 instances,
one row per finished episode, append-only log + pidfile (spec INTEGRATION-konstant-on).

Launch (detached; hours per episode expected):
  cd ~/bench-pro && setsid nohup .venv-swe/bin/python -m benchpro.konstant_on_smoke \
      psf__requests-2317 pallets__flask-5014 \
      > results/konstant_on/flash/smoke.log 2>&1 &
  echo $! > results/konstant_on/flash/smoke.pid
Resume: re-fire the same command — instances with a terminal row are skipped.
Read results: rows.jsonl (one JSON row/episode: official grade + wall_clock_s +
konstant_outcome + leak_check) and one OUT dir per episode under
results/konstant_on/flash/<instance_id>/ (repo/, kout/, model.patch, preds.json,
task_run.log, grade.log).
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import time
from pathlib import Path

from . import konstant_on

REPO = Path(__file__).resolve().parent.parent
LOG_PREFIX = "[konstant-on-smoke]"
CURRENT: dict = {}        # {instance_id, ep_root, t0} while an episode is in flight


def log(msg: str) -> None:
    print(f"{LOG_PREFIX} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}",
          flush=True)


def _install_death_row(rows_path: Path) -> None:
    """SIGTERM/SIGHUP/SIGINT mid-episode must land an infra_error row, then sweep the
    episode's own process tree (we are the session leader; children share our pgid).
    Proven necessary: attempt 1 of psf__requests-2317 was SIGTERMed externally
    (journalctl 19:02:07) mid-run and died silent — no row, no grade."""

    def on_signal(signum, _frame):
        row = {"instance_id": CURRENT.get("instance_id", "?"), "arm": "konstant-on",
               "status": "infra_error", "resolved": False, "wall_clock_s": round(
                   time.time() - CURRENT.get("t0", time.time()), 1),
               "note": f"runner_signaled rc_sig={signum} (external kill mid-episode; "
                       "retry resumes cleanly)"}
        with rows_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        log(f"KILLED signal={signum} row landed for {row['instance_id']}")
        try:
            if konstant_on.CURRENT_RUN.get("pgid"):     # task run lives in its OWN group
                os.killpg(konstant_on.CURRENT_RUN["pgid"], signal.SIGKILL)
            os.killpg(os.getpgid(os.getpid()), signal.SIGKILL)
        finally:
            os._exit(128 + signum)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)


def done_ids(rows_path: Path) -> set:
    """Resume-skip: any existing terminal row for (instance_id, arm=konstant-on, r0)."""
    if not rows_path.exists():
        return set()
    ids = set()
    for line in rows_path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("arm") == "konstant-on" and r.get("status") == "ok":  # infra rows retry
            ids.add(r.get("instance_id"))
    return ids


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("instances", nargs="+", help="SWE-bench Verified instance ids")
    ap.add_argument("--ep-root", default=str(REPO / "results/konstant_on/flash"))
    args = ap.parse_args()
    ep_root = Path(args.ep_root).resolve()
    ep_root.mkdir(parents=True, exist_ok=True)
    (ep_root / "smoke.pid").write_text(str(os.getpid()) + "\n", encoding="utf-8")
    rows_path = ep_root / "rows.jsonl"
    _install_death_row(rows_path)

    ws = konstant_on.ensure_workspace(ep_root=ep_root)   # build twin once
    try:  # doctor: jail/socat state lands in the smoke log (spec S1 verification row)
        doc = konstant_on._konstant(ws, "doctor", timeout_s=300)
        log(f"doctor rc={doc.returncode} :: "
            + " | ".join(l for l in (doc.stdout + doc.stderr).splitlines()
                        if any(k in l.lower() for k in ("fail", "warn", "jail", "socat",
                                                        "bwrap"))))
    except Exception as exc:
        log(f"doctor failed: {type(exc).__name__}: {exc}")

    skip = done_ids(rows_path)
    for iid in args.instances:
        if iid in skip:
            log(f"SKIP {iid} (terminal row exists)")
            continue
        log(f"START {iid} (full konstant ON, hard cap "
            f"{konstant_on.RUN_TIMEOUT_S}s wall + grading)")
        CURRENT.update(instance_id=iid, ep_root=ep_root, t0=time.time())
        row = konstant_on.run_instance(iid, ep_root)
        with rows_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        freed = konstant_on.cleanup_episode(ep_root / iid)   # P0 disk law (lead)
        log(f"DONE  {iid} status={row['status']} outcome={row['konstant_outcome']} "
            f"resolved={row['resolved']} f2p={row['f2p_pass']}/{row['f2p_total']} "
            f"wall={row['wall_clock_s']}s leak={row['leak_check']} "
            f"note={row['note'][:160]} cleanup_reclaimed_GB={freed / 1e9:.2f}")
    log(f"smoke finished; rows -> {rows_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
