"""One campaign episode: run mini-swe-agent on ONE instance/arm, grade it, return the row.

Concern: episode mechanics ONLY (subprocess calls + parse + official grading).
Planning, resume-skip, and durability live in benchpro.swebench_campaign. Grading is the
OFFICIAL swebench run_evaluation against the instance's own test_patch (F2P/P2P) — this
repo never grades an episode itself (MC 12710 owner ruling: identical held-out grading).
Every episode yields a row; infra faults are status=infra_error rows, never fake zeros.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .swebench_tier import DATASET, LANE_BASE_URL, MODEL, PULL_TIMEOUT_S, litellm_tag

VENV_BIN = Path(__file__).resolve().parent.parent / ".venv-swe" / "bin"
MINI_TIMEOUT_S = 5400   # whole episode incl. first docker pull of the instance image
GRADE_TIMEOUT_S = 3600  # run_evaluation per-instance timeout is 1800 by default
MISSING = object()


def episode_seed(instance_id: str, repeat: int) -> int:
    """Paired seed = hash(instance, repeat_index) — IDENTICAL for OFF and ON arms.

    sha256 (not builtin hash): stable across processes/runs. <2**31: OpenAI-compat
    `seed` field range accepted by Lane E (verified HTTP 200 with seed on :8888).
    """
    digest = hashlib.sha256(f"{instance_id}|{repeat}".encode()).hexdigest()
    return int(digest[:8], 16) % (2 ** 31)


def image_name(instance_id: str) -> str:
    """mini's own image-name rule (minisweagent/run/benchmarks/swebench.py)."""
    return (f"docker.io/swebench/sweb.eval.x86_64."
            f"{instance_id.replace('__', '_1776_')}:latest").lower()


def episode_env(base_url: str = LANE_BASE_URL) -> Dict[str, str]:
    """Env for every subprocess (mini + grading): litellm base/key, no other deltas."""
    return {**os.environ, "OPENAI_API_BASE": base_url, "OPENAI_API_KEY": "EMPTY"}


def episode_argv(instance_id: str, ep_dir: Path, arm_override: Path,
                 model: str = MODEL) -> List[str]:
    """mini argv for one episode; BOTH arms build it here, so tests can diff it verbatim."""
    return [str(VENV_BIN / "mini-extra"), "swebench",
            "--subset", DATASET, "--split", "test",
            "--filter", f"^{re.escape(instance_id)}$",
            "-m", litellm_tag(model), "-w", "1",
            "-c", "swebench.yaml", "-c", str(arm_override),
            "-c", str(ep_dir / "override_seed.yaml"), "-o", str(ep_dir)]


def _run(argv, cwd: Path, timeout: int, log_path: Path,
         base_url: str = LANE_BASE_URL) -> int:
    env = episode_env(base_url)
    try:
        p = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True,
                           text=True, timeout=timeout)
        rc = p.returncode
        tail = p.stderr[-4000:]
    except subprocess.TimeoutExpired:
        rc, tail = 124, f"TIMEOUT after {timeout}s"
    log_path.write_text(f"argv: {argv}\nrc: {rc}\nstderr tail:\n{tail}\n")
    return rc


def traj_stats(ep_dir: Path, instance_id: str) -> Optional[Dict[str, Any]]:
    """Cost columns from mini's own trajectory: tokens per API call, tool calls, steps."""
    p = ep_dir / instance_id / f"{instance_id}.traj.json"
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    steps = in_tok = out_tok = tool_calls = 0
    for m in data.get("messages", []):
        extra = m.get("extra") if isinstance(m, dict) else None
        if m.get("role") == "assistant" and extra:
            steps += 1
            usage = (extra.get("response") or {}).get("usage") or {}
            in_tok += int(usage.get("prompt_tokens") or 0)
            out_tok += int(usage.get("completion_tokens") or 0)
            tool_calls += len(extra.get("actions") or [])
    return {"steps": steps, "input_tokens": in_tok, "output_tokens": out_tok,
            "tool_calls": tool_calls,
            "exit_status": (data.get("info") or {}).get("exit_status", "")}


def grade(ep_dir: Path, instance_id: str) -> Dict[str, Any]:
    """Official swebench run_evaluation on episode-local preds.json -> F2P/P2P counts."""
    out = {"resolved": False, "f2p_pass": 0, "f2p_total": 0, "p2p_pass": 0,
           "p2p_total": 0, "infra_failure": False, "note": ""}
    preds = ep_dir / "preds.json"
    if not preds.exists():
        out.update(infra_failure=True, note="no_preds_json")
        return out
    entry = json.loads(preds.read_text(encoding="utf-8")).get(instance_id) or {}
    if not (entry.get("model_patch") or "").strip():
        # The model never used the submit sentinel within the step budget (all such
        # trajectories carry 0 submit actions; mini extracts the patch ONLY at submit).
        # This is a capability zero, NOT infra — and faithful to the official harness,
        # which itself filters empty-patch predictions out of grading entirely
        # (swebench/harness/run_evaluation.py: empty_patch_ids are never executed).
        out["note"] = "empty_patch"
        return out
    # run_evaluation returns a cached report.json VERBATIM if one exists for the same
    # run_id (run_evaluation.py:272) — on a resumed episode that would grade a NEW
    # preds.json against the crashed attempt's stale tests. Wipe, then grade fresh.
    shutil.rmtree(ep_dir / "logs", ignore_errors=True)
    rc = _run([str(VENV_BIN / "python"), "-m", "swebench.harness.run_evaluation",
               "-d", DATASET, "-s", "test", "-p", "preds.json", "-id", "eval",
               "--max_workers", "1", "--report_dir", "."],
              ep_dir, GRADE_TIMEOUT_S, ep_dir / "grade.log")
    # SWE-bench instance ids are [A-Za-z0-9_.-] only (no glob metachars); raw is safe.
    hits = sorted(glob.glob(str(ep_dir / "logs/run_evaluation/eval/*"
                               f"/{instance_id}/report.json")))
    if not hits:
        out.update(infra_failure=True, note=f"no_grade_report_rc={rc}")
        return out
    rep = json.loads(Path(hits[0]).read_text(encoding="utf-8")).get(instance_id, {})
    out["resolved"] = bool(rep.get("resolved"))
    out["infra_failure"] = bool(rep.get("infra_failure"))
    out["note"] = rep.get("infra_failure_reason", "") or (
        "" if out["resolved"] else "unresolved")
    ts = rep.get("tests_status") or {}
    for kind, (pk, tk) in (("FAIL_TO_PASS", ("f2p_pass", "f2p_total")),
                           ("PASS_TO_PASS", ("p2p_pass", "p2p_total"))):
        counts = ts.get(kind) or {}
        out[pk] = len(counts.get("success") or [])
        out[tk] = out[pk] + len(counts.get("failure") or [])
    if out["infra_failure"] and rc == 0:
        out["note"] = out["note"] or "grade_infra_failure"
    return out


def run_episode(arm: str, instance_id: str, seed: int, repeat: int, ep_dir: Path,
                arm_override: Path, base_url: str = LANE_BASE_URL,
                model: str = MODEL, disclosed: Optional[Dict[str, Any]] = None
                ) -> Dict[str, Any]:
    """One episode end-to-end -> exactly one row dict (append-only JSONL record).

    base_url/model default to the Lane E constants (byte-identical to the original
    invocation); a 27b campaign passes http://192.168.5.230:8090/v1 + qwen3.8-27b*.
    `disclosed` = per-model variables (label, served max_context) recorded on every
    row; mini 2.4.6 has NO context-cap knob (grep: zero hits in minisweagent), so the
    served window is a SERVER property recorded as disclosure, never a fake harness cap.
    """
    # mini resolves -c specs relative to ITS cwd (we run it inside ep_dir): absolute only.
    ep_dir = ep_dir.resolve()
    arm_override = arm_override.resolve()
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "override_seed.yaml").write_text(
        yaml.safe_dump({"model": {"model_kwargs": {"seed": seed}}}, sort_keys=False))
    row: Dict[str, Any] = {
        "instance_id": instance_id, "arm": arm, "seed": seed, "repeat": repeat,
        "resolved": False, "f2p_pass": 0, "f2p_total": 0, "p2p_pass": 0, "p2p_total": 0,
        "steps": 0, "input_tokens": 0, "output_tokens": 0, "tool_calls": 0,
        "wall_clock_s": 0.0, "exit_code": -1, "harness": "mini-swe-agent",
        "konstant": arm == "konstant", "status": "infra_error", "note": "",
        "dataset": DATASET, "model": litellm_tag(model), "pull_timeout_s": PULL_TIMEOUT_S,
        **{k: v for k, v in (disclosed or {}).items() if v},
    }
    t0 = time.time()
    argv = episode_argv(instance_id, ep_dir, arm_override, model)
    row["exit_code"] = _run(argv, ep_dir, MINI_TIMEOUT_S, ep_dir / "mini.log", base_url)
    stats = traj_stats(ep_dir, instance_id)
    if stats is None:  # no trajectory: the episode never reached the scaffold
        row["note"] = "no_trajectory"
        row["wall_clock_s"] = round(time.time() - t0, 1)
        return row
    row.update(stats)
    graded = grade(ep_dir, instance_id)
    row.update({k: graded[k] for k in ("resolved", "f2p_pass", "f2p_total",
                                       "p2p_pass", "p2p_total")})
    row["status"] = "infra_error" if graded["infra_failure"] else "ok"
    row["note"] = graded["note"]
    row["wall_clock_s"] = round(time.time() - t0, 1)
    return row
