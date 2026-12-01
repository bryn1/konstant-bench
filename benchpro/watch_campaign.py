"""End-of-run watcher: when the campaign PID exits, write the FINAL collect report once.

Detached companion to benchpro.swebench_campaign (launch it with setsid nohup). Polls
/proc for the campaign PID (cmdline-guarded against PID reuse), then renders the same
campaign_report the runner prints at completion into the given markdown file. One job:
wait, then collect — never re-run episodes.
"""
from __future__ import annotations

import argparse
import io
import contextlib
import os
import time
from pathlib import Path

from . import campaign_report


def pid_alive(pid: int, contains: str = "swebench_campaign") -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # PID-reuse guard: a recycled PID is NOT our campaign
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return False
    return contains in cmdline


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.watch_campaign")
    ap.add_argument("--pid", type=int, required=True, help="campaign PID to wait for")
    ap.add_argument("--results", default="results/campaign", help="campaign dir")
    ap.add_argument("--out", required=True, help="final report file to write")
    ap.add_argument("--interval", type=int, default=60, help="poll seconds")
    a = ap.parse_args()
    print(f"[watcher] waiting for pid={a.pid}", flush=True)
    while pid_alive(a.pid):
        time.sleep(a.interval)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        campaign_report.report_rows([Path(a.results) / "rows.jsonl"])
    Path(a.out).write_text(buf.getvalue(), encoding="utf-8")
    print(f"[watcher] pid {a.pid} exited; wrote {a.out}", flush=True)


if __name__ == "__main__":
    main()
