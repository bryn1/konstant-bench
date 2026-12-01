"""Env pre-triage for the konstant ON campaign (bench-pro v030, finding 2).

Root finding: 80+ infra rows per campaign are env-build failures — cython, pytest
import chains, pip install cascades. Each burns 15-45 min before failing. This module
adds a cheap probe: attempt ensure_env on a minimal clone with a tight timeout, cache
the result, and let the campaign skip known-blocked instances before the expensive
12-18h pipeline is dispatched.

Probe logic:
  - ok       → env built successfully within PROBE_TIMEOUT_S
  - blocked  → env build failed (RuntimeError / non-zero); skip on next campaign pass
  - error    → probe itself faulted (network, clone, OOM); re-probe on next pass

A `blocked` instance is NEVER permanently skipped: if the env module is updated
(new BUILD_FLOORS / FLOORS entries), clear the cache and re-probe. The cache file
is `ep_root/env_probes.jsonl` — one JSON object per line, keyed by instance_id.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, Optional

PROBE_TIMEOUT_S = 12 * 60   # 12 min: fast packages build in 1-2 min; slow C-ext ~8 min
                             # (the 45-min ENV_BUILD_TIMEOUT_S is for the full campaign)
BLOCKED_SKIP_THRESHOLD = 2  # instance marked skip only after this many blocked probes
                             # (guards against transient network/OOM false-negatives)


def _probe_cache_path(ep_root: Path) -> Path:
    return ep_root / "env_probes.jsonl"


def load_probes(ep_root: Path) -> Dict[str, Dict]:
    """Load cached probe results keyed by instance_id."""
    cache_path = _probe_cache_path(ep_root)
    if not cache_path.exists():
        return {}
    out: Dict[str, Dict] = {}
    for line in cache_path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
            if isinstance(rec, dict) and "instance_id" in rec:
                out[rec["instance_id"]] = rec
        except (json.JSONDecodeError, KeyError):
            continue
    return out


def save_probe(ep_root: Path, record: Dict) -> None:
    """Append one probe record to the cache (append-only JSONL)."""
    cache_path = _probe_cache_path(ep_root)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
        f.flush()


def probe_env(instance_id: str, ep_root: Path,
              timeout_s: int = PROBE_TIMEOUT_S) -> Dict:
    """Probe one instance: minimal clone + ensure_env under a tight timeout.

    Returns a record dict with keys: instance_id, result ('ok'/'blocked'/'error'),
    note (short reason), probe_wall_s, probe_ts.

    Design: runs in-process (not subprocess) so ensure_env's exception propagates
    cleanly. A tempdir clone is used so the probe never contaminates ep_dir state.
    The probe env is thrown away after — only the result is kept.
    """
    from .swebench_tier import DATASET
    from .konstant_on import clone_repo
    from .konstant_env import ensure_env

    t0 = time.time()
    rec: Dict = {"instance_id": instance_id, "result": "error", "note": "",
                 "probe_wall_s": 0.0, "probe_ts": t0}
    probe_dir = ep_root / f"_probe_{instance_id}"
    try:
        from datasets import load_dataset
        ds = load_dataset(DATASET, split="test")
        inst = next((dict(r) for r in ds if r["instance_id"] == instance_id), None)
        if inst is None:
            rec["note"] = "instance_not_found"
            return rec

        probe_dir.mkdir(parents=True, exist_ok=True)
        repo = clone_repo(inst, probe_dir)
        env_dir = probe_dir / "env"
        try:
            ensure_env(repo, inst, env_dir, timeout_s=timeout_s)
            rec["result"] = "ok"
        except RuntimeError as e:
            rec["result"] = "blocked"
            rec["note"] = str(e)[:200]
    except Exception as exc:
        rec["result"] = "error"
        rec["note"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    finally:
        rec["probe_wall_s"] = round(time.time() - t0, 1)
        shutil.rmtree(probe_dir, ignore_errors=True)   # always clean up
    return rec


def triage_filter(instance_ids: list, ep_root: Path,
                  run_probes: bool = True,
                  skip_threshold: int = BLOCKED_SKIP_THRESHOLD) -> tuple:
    """Filter instance_ids by triage probe results.

    Returns (eligible, skipped) where:
      - eligible: instances to dispatch (ok or not yet probed)
      - skipped: instances with >= skip_threshold blocked probes (env won't build)

    When run_probes=True, probes any instance not yet in cache (slow — runs ensure_env).
    When run_probes=False, only uses cached results (fast — for campaign inner loop).
    """
    cached = load_probes(ep_root)

    # Count blocked attempts per instance
    blocked_count: Dict[str, int] = {}
    for iid, rec in cached.items():
        if rec.get("result") == "blocked":
            blocked_count[iid] = blocked_count.get(iid, 0) + 1

    eligible, skipped = [], []
    for iid in instance_ids:
        n_blocked = blocked_count.get(iid, 0)
        if n_blocked >= skip_threshold:
            skipped.append(iid)
        elif run_probes and iid not in cached:
            # Probe this instance and cache the result
            rec = probe_env(iid, ep_root)
            save_probe(ep_root, rec)
            if rec["result"] == "blocked":
                blocked_count[iid] = 1
                if 1 >= skip_threshold:
                    skipped.append(iid)
                    continue
            eligible.append(iid)
        else:
            eligible.append(iid)
    return eligible, skipped


def run_triage_pass(instance_ids: list, ep_root: Path,
                    max_probes: int = 0, log_fn=print) -> Dict:
    """Run a triage pass over all unprobed instances, logging progress.

    max_probes=0 means probe all; set to N to probe a batch of N per pass.
    Returns summary dict: {probed, ok, blocked, error, skipped_total}.
    """
    cached = load_probes(ep_root)
    already_probed = set(cached.keys())
    to_probe = [i for i in instance_ids if i not in already_probed]
    if max_probes > 0:
        to_probe = to_probe[:max_probes]

    blocked_count: Dict[str, int] = {}
    for iid, rec in cached.items():
        if rec.get("result") == "blocked":
            blocked_count[iid] = blocked_count.get(iid, 0) + 1

    summary = {"probed": 0, "ok": 0, "blocked": 0, "error": 0, "skipped_total": 0}
    for i, iid in enumerate(to_probe):
        log_fn(f"[triage {i+1}/{len(to_probe)}] probing {iid}")
        rec = probe_env(iid, ep_root)
        save_probe(ep_root, rec)
        summary["probed"] += 1
        summary[rec["result"]] = summary.get(rec["result"], 0) + 1
        log_fn(f"[triage] {iid} -> {rec['result']} ({rec['probe_wall_s']:.0f}s) {rec['note'][:80]}")

    # Count total skipped
    for iid in instance_ids:
        cnt = blocked_count.get(iid, 0)
        if iid in {r["instance_id"] for r in [json.loads(l) for l in
                   _probe_cache_path(ep_root).read_text(encoding="utf-8").splitlines()
                   if l.strip()] if r.get("result") == "blocked"}:
            cnt += 1
        if cnt >= BLOCKED_SKIP_THRESHOLD:
            summary["skipped_total"] += 1
    return summary
