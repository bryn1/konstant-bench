"""Gate tests for the konstant ON campaign loop (MC 12710 S3) — pure legs only:
gate verdict, claim lock, ledger append, subset/claim parsing, budget clock. No
konstant, no docker, no lane. Every leg names the fault it catches (planted RED)."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from benchpro import konstant_campaign as kc


def _row(status="ok", f2p_total=3, resolved=False, note=""):
    return {"arm": "konstant-on", "instance_id": "acme__widgets-1", "status": status,
            "repeat": 0, "f2p_total": f2p_total, "resolved": resolved, "note": note}


# ---------- SMOKE-FIRST gate verdicts (the hard gate of the S3 brief) ----------

def test_gate_verdict_matrix():
    assert kc.gate_verdict(_row(resolved=True, f2p_total=4)) == "pass"
    assert kc.gate_verdict(_row(f2p_total=0, note="empty_patch")) == "ok_empty"
    assert kc.gate_verdict(_row("infra_error", f2p_total=0,
                                note="; no_grade_report_rc=1")) == "grade_fault"
    assert kc.gate_verdict(_row("infra_error", f2p_total=0,
                                note="setup_fault: OSError clone")) == "infra"
    assert kc.gate_verdict(None) == "skip"


def test_gate_pass_requires_real_grade_run():
    # planted RED: an empty-patch ok row must NOT open the pool (grade-wire unproven)
    assert kc.graded_ok(_row(f2p_total=0)) is False
    assert kc.graded_ok(_row(f2p_total=1)) is True


def test_gate_order_prefer_keeps_deterministic_buckets():
    ids = ["astropy__astropy-1", "pallets__flask-5", "psf__requests-2",
           "psf__requests-1", "django__django-9"]
    got = kc.gate_order(ids, ["psf__requests", "pallets"])
    assert got == ["pallets__flask-5", "psf__requests-2", "psf__requests-1",
                   "astropy__astropy-1", "django__django-9"]   # buckets keep input order
    assert kc.gate_order(ids, []) == ids


def test_gate_ledger_pass_on_existing_row(tmp_path: Path):
    rows = tmp_path / "rows.jsonl"
    assert kc.gate_ledger_pass(rows) is False           # absent file: no gate
    rows.write_text(json.dumps(_row(f2p_total=0)) + "\n")
    assert kc.gate_ledger_pass(rows) is False           # empty-patch only: still no gate
    rows.write_text(json.dumps(_row(resolved=True)) + "\n")
    assert kc.gate_ledger_pass(rows) is True


# ---------- per-instance claim lock (no double-run of one episode) ----------

def test_claim_lock_excludes_second_holder(tmp_path: Path):
    fd = kc.try_claim(tmp_path, "acme__widgets-1")
    assert fd is not None
    assert kc.try_claim(tmp_path, "acme__widgets-1") is None   # live holder -> skip
    kc.release(fd)
    fd2 = kc.try_claim(tmp_path, "acme__widgets-1")            # released -> re-claimable
    assert fd2 is not None
    kc.release(fd2)


def test_terminal_ids_ok_only_foreign_rows_ignored(tmp_path: Path):
    """Convention (konstant_on_smoke.done_ids, S1 fix 39921c2): status=ok terminal,
    infra_error RETRIES; a foreign death-row (no `repeat` key) must not count AND must
    not crash the parse (planted RED: old done_keys raised KeyError on it)."""
    rows = tmp_path / "rows.jsonl"
    rows.write_text("\n".join([
        json.dumps(_row()),
        json.dumps(_row("infra_error", f2p_total=0, note="setup_fault")),
        json.dumps({"instance_id": "acme__widgets-3", "arm": "konstant-on",
                    "status": "infra_error", "note": "runner_signaled rc_sig=15"}),
        "{not even json",
        json.dumps({**_row(), "arm": "baseline", "instance_id": "acme__widgets-4"}),
    ]) + "\n")
    assert kc.terminal_ids(rows) == {"acme__widgets-1"}


# ---------- shared-ledger append (smoke + workers land whole rows) ----------

def test_append_row_jsonl(tmp_path: Path):
    rows = tmp_path / "rows.jsonl"
    kc.append_row(rows, _row(resolved=True))
    kc.append_row(rows, _row("infra_error", f2p_total=0))
    lines = rows.read_text().splitlines()
    assert [json.loads(l)["status"] for l in lines] == ["ok", "infra_error"]


# ---------- smoke-inflight detection ----------

def test_claims_from_cmdline():
    cmd = ("\0".join(["/p/python", "-m", "benchpro.konstant_on_smoke",
                      "psf__requests-2317", "pallets__flask-5014"]) + "\0")
    assert kc.claims_from_cmdline(cmd) == {"psf__requests-2317", "pallets__flask-5014"}
    assert kc.claims_from_cmdline("/p/python -m benchpro.konstant_campaign") == set()


def test_live_smoke_claims_dead_pid_is_empty(tmp_path: Path):
    (tmp_path / "smoke.pid").write_text("999999999\n")
    assert kc.live_smoke_claims(tmp_path) == set()      # dead pidfile: no phantom claim


def test_live_campaign_pid_singleton_guard(tmp_path: Path):
    pid = tmp_path / "campaign.pid"
    assert kc.live_campaign_pid(pid) is None            # absent pidfile
    pid.write_text("999999999\n")
    assert kc.live_campaign_pid(pid) is None            # dead pid (pid-reuse safe)
    pid.write_text(str(os.getpid()) + "\n")
    assert kc.live_campaign_pid(pid) is None            # own pid never counts as other
    # POSITIVE leg: a live process whose cmdline carries the module name IS detected
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                          "benchpro.konstant_campaign"])
    try:
        pid.write_text(str(p.pid) + "\n")
        assert kc.live_campaign_pid(pid) == p.pid
    finally:
        p.terminate()
        p.wait(timeout=10)


# ---------- budget gate (60 h wall clock + 30 G disk floor) ----------

def test_budget_state_written_once(tmp_path: Path):
    s1 = kc.budget_state(tmp_path)
    s2 = kc.budget_state(tmp_path)
    assert s1 == s2 and "started_utc" in s1
    datetime.fromisoformat(s1["started_utc"])


def test_budget_stop_reason_fires_on_elapsed():
    old = datetime.now(timezone.utc).timestamp() - kc.BUDGET_WALL_S - 60
    reason = kc.budget_stop_reason(old)
    assert reason is not None and "elapsed" in reason   # planted past-cap clock
    assert kc.budget_stop_reason(time.time()) is None   # fresh clock + disk ok: no stop
