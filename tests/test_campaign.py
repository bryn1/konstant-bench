"""RED-LEG gate: campaign runner semantics that must hold WITHOUT docker.

Invariant 2/3 (MC 12710 corrected): only a SCORED (status=ok) row for
(instance_id, arm, repeat) makes the episode SKIP on re-fire. An infra_error row
is NOT terminal — the episode never reached the official grade (e.g. a hung
endpoint ate MINI_TIMEOUT_S) and must be RETRIED by the next re-fire, never left
as a permanent hole in the paired A/B. A partial/crashed episode writes no row
and is likewise re-run. Capability zeros (status=ok, note=empty_patch) ARE
terminal — an honest zero is never resurrected as fake infra. Plan order stable
across calls. Grade-PARSING contract (official per-instance report.json -> F2P/P2P
counts, infra flags) covered by planted fixtures: the real run_evaluation is a
subprocess, but what we do with its report must never be wrong.
"""
import json
from pathlib import Path

from benchpro.swebench_campaign import build_plan, done_keys, episode_dir


def _write_rows(path, rows):
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
        f.write("\n")  # blank line must be tolerated by the resume reader


def test_plan_is_deterministic_and_pairs_arms():
    p1 = build_plan(["x/y-1", "z/w-2"], n=2)
    p2 = build_plan(["x/y-1", "z/w-2"], n=2)
    assert p1 == p2
    assert len(p1) == 2 * 2 * 2
    first_instance = [e for e in p1 if e[1] == "x/y-1"]
    assert [e[2:] for e in first_instance] == [
        ("baseline", 0), ("konstant", 0), ("baseline", 1), ("konstant", 1)]
    assert [e[0] for e in p1] == list(range(len(p1)))  # indices dense, ordered


def test_resume_skips_scored_rows_but_infra_rows_refire(tmp_path):
    """MC 12710: a status=ok episode is terminal; an infra_error episode is NOT —
    it never reached the official grade and the next re-fire must retry it."""
    rows = tmp_path / "rows.jsonl"
    _write_rows(rows, [
        {"instance_id": "a/b-1", "arm": "baseline", "repeat": 0, "status": "ok"},
        {"instance_id": "a/b-1", "arm": "konstant", "repeat": 0,
         "status": "infra_error", "note": "no_trajectory"},
    ])
    done = done_keys(rows)
    assert ("a/b-1", "baseline", 0) in done  # scored: terminal
    assert ("a/b-1", "konstant", 0) not in done  # infra: retryable, never a permanent hole
    plan = build_plan(["a/b-1"], n=1)
    pending = [e for e in plan if e[1:] not in done]
    assert [e[1:] for e in pending] == [("a/b-1", "konstant", 0)]


def test_infra_retry_that_lands_ok_is_terminal(tmp_path):
    """After a retried episode writes its scored row, the key is terminal again —
    one retry ride per un-run episode per campaign, no eternal retry loop."""
    rows = tmp_path / "rows.jsonl"
    _write_rows(rows, [
        {"instance_id": "a/b-1", "arm": "baseline", "repeat": 0,
         "status": "infra_error", "note": "no_trajectory"},
        {"instance_id": "a/b-1", "arm": "baseline", "repeat": 0, "status": "ok"},
    ])
    done = done_keys(rows)
    assert ("a/b-1", "baseline", 0) in done
    assert [e for e in build_plan(["a/b-1"], n=1)
            if e[2:] == ("baseline", 0) and e[1:] not in done] == []


def test_empty_patch_zero_is_terminal_not_resurrected_as_infra(tmp_path):
    """The wrong-fix guard: an empty_patch row is status=ok — a CAPABILITY zero,
    graded under the official contract (the official harness itself never executes
    tests for an empty patch). It must stay terminal; retrying it forever would
    launder a capability miss into an eternal infra loop."""
    rows = tmp_path / "rows.jsonl"
    _write_rows(rows, [
        {"instance_id": "a/b-1", "arm": "baseline", "repeat": 0,
         "status": "ok", "note": "empty_patch", "f2p_total": 0},
    ])
    assert ("a/b-1", "baseline", 0) in done_keys(rows)


def test_partial_episode_is_rerun(tmp_path):
    rows = tmp_path / "rows.jsonl"
    _write_rows(rows, [{"instance_id": "a/b-1", "arm": "baseline", "repeat": 0,
                        "status": "ok"}])  # konstant episode died mid-run: no row
    done = done_keys(rows)
    plan = build_plan(["a/b-1"], n=1)
    pending = [e for e in plan if e[1:] not in done]
    assert [e[1:] for e in pending] == [("a/b-1", "konstant", 0)]


def test_done_keys_on_missing_file(tmp_path):
    assert done_keys(tmp_path / "nope.jsonl") == set()


def test_episode_dir_is_stable_name(tmp_path):
    d = episode_dir(tmp_path, 7, "astropy__astropy-14365", "konstant", 3)
    assert d.name == "0007__astropy__astropy-14365__konstant__r3"
    assert d == episode_dir(tmp_path, 7, "astropy__astropy-14365", "konstant", 3)


def _planted_grade(tmp_path, patch="diff --git a/x b/x\n"):
    """Minimal episode dir as grade() sees it: preds.json only (report is GRADED)."""
    ep_dir = tmp_path / "ep"
    ep_dir.mkdir()
    (ep_dir / "preds.json").write_text(json.dumps(
        {"a/b-1": {"instance_id": "a/b-1", "model_patch": patch}}))
    return ep_dir


def _stub_run(body, rc=0):
    """Stand in for the run_evaluation subprocess: writes the official per-instance
    report (into the cwd it was passed), like the real harness does."""
    def _stub(argv, cwd, timeout, log_path):
        if body is not None:
            rdir = (Path(cwd)
                    / "logs/run_evaluation/eval/openai__qwen3.8-flash-next/a/b-1")
            rdir.mkdir(parents=True, exist_ok=True)
            (rdir / "report.json").write_text(json.dumps({"a/b-1": body}))
        return rc
    return _stub


def test_grade_parses_official_report_counts(tmp_path, monkeypatch):
    from benchpro import swebench_episode as ep
    monkeypatch.setattr(ep, "_run", _stub_run({
        "resolved": True, "infra_failure": False,
        "tests_status": {"FAIL_TO_PASS": {"success": ["t1", "t2"], "failure": []},
                         "PASS_TO_PASS": {"success": ["p1"], "failure": ["p2"]}}}))
    g = ep.grade(_planted_grade(tmp_path), "a/b-1")
    assert (g["resolved"], g["f2p_pass"], g["f2p_total"],
            g["p2p_pass"], g["p2p_total"], g["infra_failure"]) == (
        True, 2, 2, 1, 2, False)


def test_grade_flags_infra_failure_report(tmp_path, monkeypatch):
    from benchpro import swebench_episode as ep
    monkeypatch.setattr(ep, "_run", _stub_run({"resolved": False, "infra_failure": True,
                                               "infra_failure_reason": "environment_tier"}))
    g = ep.grade(_planted_grade(tmp_path), "a/b-1")
    assert g["infra_failure"] and g["note"] == "environment_tier"


def test_grade_missing_report_is_infra_error_not_zero(tmp_path, monkeypatch):
    from benchpro import swebench_episode as ep
    monkeypatch.setattr(ep, "_run", _stub_run(None, rc=1))
    g = ep.grade(_planted_grade(tmp_path), "a/b-1")
    assert g["infra_failure"] and g["note"] == "no_grade_report_rc=1"


def test_grade_ignores_stale_report_from_crashed_attempt(tmp_path, monkeypatch):
    """Resume hazard: a re-run episode dir holds the crashed attempt's report.json;
    grade() must not silently return it — run_evaluation would short-circuit on it."""
    from benchpro import swebench_episode as ep
    monkeypatch.setattr(ep, "_run", _stub_run(None, rc=0))  # stub writes NOTHING
    ep_dir = _planted_grade(tmp_path)
    rdir = (ep_dir / "logs/run_evaluation/eval/openai__qwen3.8-flash-next/a/b-1")
    rdir.mkdir(parents=True)
    (rdir / "report.json").write_text(json.dumps(
        {"a/b-1": {"resolved": True, "infra_failure": False}}))  # stale planted
    g = ep.grade(ep_dir, "a/b-1")  # stale report must be wiped pre-grade
    assert g["infra_failure"] and g["note"] == "no_grade_report_rc=0"


def test_grade_empty_patch_is_capability_zero_not_infra(tmp_path, monkeypatch):
    from benchpro import swebench_episode as ep
    monkeypatch.setattr(ep, "_run", _stub_run(None, rc=0))
    g = ep.grade(_planted_grade(tmp_path, patch="   "), "a/b-1")
    assert not g["infra_failure"] and g["note"] == "empty_patch" and not g["resolved"]
