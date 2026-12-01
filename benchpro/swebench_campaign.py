# reason: single durable runner-loop (plan/resume/disk/loop/report-wire) per skill
# long-bench-campaigns — splitting the loop across files would split one concern.
"""RESUME-SAFE detached scored A/B campaign: SWE-bench Verified x mini-swe-agent, konstant ON/OFF.

Owner ruling (MC 12710, binding): the ONLY variable is the konstant toggle; everything else
that differs is a measurement control applied IDENTICALLY to both arms (paired seed
hash(instance,repeat), n repeats, identical official grading, cost capture). The konstant
layer itself is the system_template swap in swebench_tier (gate -> self-test -> verify ->
retry discipline); its extra steps/tokens land in the COST columns, never in a config drift
— gate: tests/test_arms_parity.py.

Durability invariants (skill long-bench-campaigns; our Lane E is always-on so the engine
boot/teardown/NCCL invariants are N/A — the arms differ only by the scaffold toggle):
append-only JSONL one row per episode; resume-skip only on a SCORED (status=ok) row for
(instance_id, arm, repeat); deterministic episode order; every episode writes a row even on
infra faults (status=infra_error, excluded from pass@k upstream, never a capability zero —
and NOT terminal: the next re-fire retries it, so a hung endpoint leaves no permanent hole).

Launch (detached): setsid nohup .venv-swe/bin/python -m benchpro.swebench_campaign \
    --subset 50 --n 5 > campaign.log 2>&1 &
Re-fire after a crash: same command — completed episodes SKIP.

Same A/B on ANOTHER model (MC 12710 27b leg, owner ruling: "also run ... 27b on vm100 in
parallel ... same test different model"): --base-url/--model point inference at another
OpenAI-compat endpoint, --label/--max-context record per-model disclosed variables on every
row, --results/--out-dir isolates rows.jsonl + override yamls + episodes per campaign.
ALL of these default to the exact flash-next invocation above — a re-fire of the running
campaign is unaffected. Inference endpoints are the ONLY cross-campaign variable; the
single-toggle arm invariant is unchanged and gate-tested per campaign
(tests/test_arms_parity.py, tests/test_arms_parity_27b.py).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Set, Tuple

import yaml

from . import campaign_report
from .swebench_episode import image_name, run_episode, episode_seed
from .swebench_tier import DATASET, LANE_BASE_URL, MODEL, arm_overrides, sample_subset

ARMS = ("baseline", "konstant")  # OFF (vanilla) and ON (konstant)
KEYS = ("instance_id", "arm", "repeat")
DISK_FLOOR_GB = 30.0  # below this, reclaim swebench eval images (keep the current one)


def build_plan(instance_ids: List[str], n: int,
               arms: Iterable[str] = ARMS) -> List[Tuple[int, str, str, int]]:
    """Deterministic order: instance (as given) -> repeat asc -> OFF,ON paired adjacent.

    Adjacent OFF/ON per repeat keeps the per-instance Docker image warm for both arms;
    the instance-outer order keeps a crash-restart at the same deterministic position.
    """
    plan = []
    for iid in instance_ids:
        for repeat in range(n):
            for arm in arms:
                plan.append((len(plan), iid, arm, repeat))
    return plan


def terminal_rows(rows_path: Path) -> List[Dict[str, Any]]:
    if not rows_path.exists():
        return []
    return [json.loads(l) for l in
            rows_path.read_text(encoding="utf-8").splitlines() if l.strip()]


def done_keys(rows_path: Path) -> Set[Tuple[str, str, int]]:
    """Keys of episodes already SCORED (a status=ok row) — the resume-skip set.

    An infra_error row is NOT terminal (MC 12710): the episode never reached the
    official grade (a hung endpoint ate MINI_TIMEOUT_S -> no_trajectory), so the
    next re-fire RETRIES it — an honest infra is retried, never left as a
    permanent hole in the paired A/B instance set. A status=ok row — including a
    note=empty_patch CAPABILITY zero, graded under the official contract — IS
    terminal: an honest zero is never re-run as fake infra. Backward-compatible:
    campaigns with no infra_error rows (flash/27b/mellum as filed) skip EXACTLY
    as before."""
    return {tuple(r[k] for k in KEYS) for r in terminal_rows(rows_path)
            if r.get("status", "ok") == "ok"}


def episode_dir(results: Path, index: int, instance_id: str, arm: str,
                repeat: int) -> Path:
    return results / "episodes" / f"{index:04d}__{instance_id}__{arm}__r{repeat}"


def disk_free_gb(path: str = "/var/lib/docker") -> float:
    return shutil.disk_usage(path).free / 1e9


def reclaim_images(keep_image: str, floor_gb: float = DISK_FLOOR_GB) -> int:
    """Disk guard: below the floor, delete swebench eval images except the current one.

    Deterministic order (sorted image list). Keeps the CURRENT episode's image so
    same-instance repeats stay pull-free. Returns number of images removed.
    """
    if disk_free_gb() >= floor_gb:
        return 0
    listed = subprocess.run(
        ["docker", "image", "ls", "--format", "{{.Repository}}:{{.Tag}}",
         "docker.io/swebench/sweb.eval*"], capture_output=True, text=True)
    removed = 0
    for ref in sorted(set(filter(None, listed.stdout.splitlines()))):
        if ref.lower() == keep_image.lower() or disk_free_gb() >= floor_gb:
            continue
        if subprocess.run(["docker", "rmi", "-f", ref], capture_output=True).returncode == 0:
            removed += 1
    return removed


def ensure_subset(results: Path, n: int) -> List[str]:
    """Deterministic repo-stratified subset, cached at results/subset_ids.txt."""
    ids_file = results / "subset_ids.txt"
    if ids_file.exists():
        return ids_file.read_text(encoding="utf-8").split()
    from datasets import load_dataset  # heavy: only on first campaign start
    ds = load_dataset(DATASET, split="test")
    wanted = sample_subset([{"repo": r["repo"], "instance_id": r["instance_id"]}
                            for r in ds], n)
    results.mkdir(parents=True, exist_ok=True)
    ids_file.write_text("\n".join(wanted) + "\n")
    return wanted


def _append_row(rows_path: Path, row: Dict[str, Any]) -> None:
    with rows_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()
        os.fsync(f.fileno())


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.swebench_campaign")
    ap.add_argument("--subset", type=int, default=50, help="instances (sampled, cached)")
    ap.add_argument("--n", type=int, default=5, help="repeats (paired seeds) per arm")
    ap.add_argument("--results", "--out-dir", dest="results", default="results/campaign",
                    help="campaign dir (rows.jsonl, override yamls, episodes)")
    ap.add_argument("--base-url", default="",
                    help="OpenAI-compat endpoint for BOTH arms (default: Lane E)")
    ap.add_argument("--model", default="",
                    help="served model name/tag for BOTH arms (default: flash-next)")
    ap.add_argument("--label", default="",
                    help="campaign label, recorded on every row (disclosure only)")
    ap.add_argument("--max-context", type=int, default=0,
                    help="served context window of --model, recorded on every row "
                         "(disclosure: mini has no context-cap knob; the window is a "
                         "server property, not a harness setting)")
    ap.add_argument("--only-instances", default="",
                    help="comma-separated ids overriding the subset for this run (dry-run)")
    ap.add_argument("--max-episodes", type=int, default=0,
                    help="stop after N episodes RUN this invocation (0 = no cap)")
    ap.add_argument("--report-only", action="store_true",
                    help="print the aggregate report and exit")
    a = ap.parse_args()
    results = Path(a.results)
    results.mkdir(parents=True, exist_ok=True)
    rows_path = results / "rows.jsonl"
    if a.report_only:
        campaign_report.report_rows([rows_path])
        return

    # Endpoint/model are CROSS-CAMPAIGN variables applied to both arms identically.
    # Disclosure keys are recorded ONLY when explicitly set, so a default (flash) re-fire
    # appends byte-identical rows to the running campaign's rows.jsonl.
    model = a.model or MODEL
    base_url = a.base_url or LANE_BASE_URL
    disclosed = {"base_url": a.base_url, "label": a.label,
                 "max_context_served": a.max_context or ""}
    for arm in ARMS:  # arm overrides written ONCE; per-episode files only add the seed
        (results / f"override_{arm}.yaml").write_text(
            yaml.safe_dump(arm_overrides(arm), sort_keys=False))

    instance_ids = ([s.strip() for s in a.only_instances.split(",") if s.strip()]
                    or ensure_subset(results, a.subset))
    plan = build_plan(instance_ids, a.n)
    done = done_keys(rows_path)
    total = len(plan)
    run = 0
    print(f"[campaign] plan={total} already_scored={len(done & {p[1:] for p in plan})}"
          f" rows={rows_path} free_disk={disk_free_gb():.0f}G", flush=True)
    print(f"[campaign] model={model} base_url={base_url} label={a.label or '-'}"
          f" max_context_served={a.max_context or 'unset (server-side property)'}",
          flush=True)
    # LEAD LABEL LAW 2026-11-27 (n=100 scope): arms carry DISTINCT labels AT
    # BIRTH — baseline keeps the legacy label (parity + resume-keying intact),
    # the harness-toggle arm gets '<label>-harness' and is reported as its OWN
    # column; harness rows are NEVER pooled into the vanilla cell whatever
    # their rate (lead audit of my own arm-pollution claim, accepted).
    for index, iid, arm, repeat in plan:
        disc_arm = dict(disclosed)
        if arm == "konstant":
            disc_arm["label"] = f"{a.label}-harness" if a.label else "harness"
        if (iid, arm, repeat) in done:
            print(f"[{index + 1:4d}/{total}] SKIP (scored row) {iid} {arm} r{repeat}",
                  flush=True)
            continue
        if a.max_episodes and run >= a.max_episodes:
            print(f"[campaign] --max-episodes {a.max_episodes} reached; re-fire to continue",
                  flush=True)
            return
        ed = episode_dir(results, index, iid, arm, repeat)
        keep = image_name(iid)
        removed = reclaim_images(keep)
        seed = episode_seed(iid, repeat)  # SAME for both arms — the pairing
        print(f"[{index + 1:4d}/{total}] START {iid} arm={arm} r{repeat} seed={seed}"
              + (f" (reclaimed {removed} images)" if removed else ""), flush=True)
        row = run_episode(arm, iid, seed, repeat, ed,
                          results / f"override_{arm}.yaml",
                          base_url=base_url, model=model, disclosed=disc_arm)
        _append_row(rows_path, row)
        done.add((iid, arm, repeat))
        run += 1
        print(f"[{index + 1:4d}/{total}] DONE  {iid} arm={arm} r{repeat} "
              f"status={row['status']} resolved={row['resolved']} "
              f"f2p={row['f2p_pass']}/{row['f2p_total']} "
              f"p2p={row['p2p_pass']}/{row['p2p_total']} steps={row['steps']} "
              f"tok={row['input_tokens']}/{row['output_tokens']} "
              f"tools={row['tool_calls']} wall={row['wall_clock_s']}s "
              f"exit={row['exit_code']}", flush=True)
    print("[campaign] all planned episodes terminal. aggregate:", flush=True)
    campaign_report.report_rows([rows_path])


if __name__ == "__main__":
    main()
