"""REAL tier adapter (BEST-EFFORT): SWE-bench Verified x mini-swe-agent x official run_evaluation.

REUSE, not rebuild: predictions via mini-swe-agent v2 (litellm -> Lane E), grading via the
OFFICIAL swebench harness in per-instance Docker (test_patch F2P/P2P = the suite's held-out
tests). This module only (1) samples a deterministic repo-stratified subset, (2) emits the
two-arm config overrides — byte-identical except agent.system_template (the konstant
protocol), same model/decoding/step_limit, (3) prints the exact commands. We never grade
SWE-bench ourselves. Verified against mini-swe-agent 2.4.6 / swebench 5.0.2 CLI this session.

Extra deps (NOT in requirements.txt — kept out of the cheap tier):
  python3.11 -m venv .venv-swe && .venv-swe/bin/pip install swebench mini-swe-agent
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

DATASET = "SWE-bench/SWE-bench_Verified"
MODEL = "openai/qwen3.8-flash-next"  # litellm tag; base/key via env (Lane E)
LANE_BASE_URL = "http://192.168.5.223:8888/v1"
TEMPERATURE = 0.6  # pinned identical for both arms
STEP_LIMIT = 30  # step ALLOWANCE identical for both arms (konstant spends it, that's its mechanism)
N_SUBSET = 50
SEED = 12710
PULL_TIMEOUT_S = 1800  # mini's default 120s kills a first pull of a multi-GB instance image

# konstant arm = SAME stock mini config, ONLY agent.system_template swapped to the
# gate -> self-test -> verify -> retry protocol (MC 12710 §0: the toggle is the loop only).
KONSTANT_SYSTEM_TEMPLATE = """You are a software engineer solving one GitHub issue in the \
given repository (working directory /testbed). Protocol (konstant): (1) locate the fault by \
reading code; (2) edit source files to fix it; (3) BEFORE submitting, WRITE AND RUN a \
reproduction script for the issue and make it pass; (4) run any related existing tests near \
your change; (5) only then create and submit your git patch. Never modify existing test, \
build, or configuration files. Follow the submission mechanics of this environment exactly \
(patch.txt then the exact submit command).
"""


def litellm_tag(name: str) -> str:
    """litellm needs the provider-prefixed tag; a prefixed name passes through verbatim."""
    return name if "/" in name else f"openai/{name}"


def pick_order(instances: List[Dict[str, Any]], cap: int, seed: int = SEED) -> List[str]:
    """The deterministic repo-stratified PICK SEQUENCE (round-robin repos, pop tail):
    the pick ORDER depends on the corpus+seed only, never on the requested n —
    this is what makes subset EXTENSIONS prefix-stable (owner n=100 scope ruling
    2026-11-27: a re-draw must never reshuffle already-graded rows)."""
    rng = random.Random(seed)
    by_repo: Dict[str, List[str]] = defaultdict(list)
    for inst in instances:
        by_repo[inst["repo"]].append(inst["instance_id"])
    for ids in by_repo.values():
        rng.shuffle(ids)
    picked, repos = [], sorted(by_repo)
    i = 0
    while len(picked) < cap and any(by_repo.values()):
        rid = repos[i % len(repos)]
        if by_repo[rid]:
            picked.append(by_repo[rid].pop())
        i += 1
    return picked


def sample_subset(instances: List[Dict[str, Any]], n: int = N_SUBSET,
                  seed: int = SEED) -> List[str]:
    """Deterministic repo-stratified subset: round-robin repos until n instance_ids.
    (Behavior-identical thin wrapper over pick_order — preserved for all callers.)"""
    return sorted(pick_order(instances, n, seed))


def subset_extension(instances: List[Dict[str, Any]], base_ids: List[str],
                     n: int, seed: int = SEED) -> List[str]:
    """The n'>n EXTENSION: sorted ids of (first-n picks minus base set), asserting
    the pick sequence's first len(base) picks reproduce base_ids ELEMENT-FOR-
    ELEMENT (set form). Raises if the base list was not produced by this law."""
    picks = pick_order(instances, n, seed)
    base = list(base_ids)
    assert sorted(picks[:len(base)]) == sorted(base), \
        "base subset is not the deterministic prefix of the pick sequence"
    return sorted(set(picks[:n]) - set(base))


def arm_overrides(arm: str, seed: int | None = None) -> Dict[str, Any]:
    """Override YAML merged over mini's swebench.yaml; ONLY system_template differs.

    seed/pull_timeout are MEASUREMENT CONTROLS applied identically to both arms
    ("necessary variables that make the bench measurable"): paired seeds are the
    pairing, and the pull timeout only stops a first-pull infra fault (mini default
    120 s cannot pull a multi-GB instance image). Neither is arm-specific.
    """
    if arm not in ("baseline", "konstant"):
        raise ValueError("arm is baseline|konstant")
    model_kwargs: Dict[str, Any] = {"temperature": TEMPERATURE}
    if seed is not None:
        model_kwargs["seed"] = seed
    out: Dict[str, Any] = {
        # litellm has no price map for the fleet model id; mini crashes on cost calc
        # without this (verified 2026-11-19, mini 2.4.6). Token/cost truth stays in our rows.
        "model": {"model_kwargs": model_kwargs,
                  "cost_tracking": "ignore_errors"},
        "agent": {"step_limit": STEP_LIMIT},
        "environment": {"pull_timeout": PULL_TIMEOUT_S},
    }
    if arm == "konstant":
        out["agent"]["system_template"] = KONSTANT_SYSTEM_TEMPLATE
    return out


def commands_for(out_dir: Path) -> List[str]:
    env = f"OPENAI_API_BASE={LANE_BASE_URL} OPENAI_API_KEY=EMPTY"
    # mini resolves --subset through datasets.load_dataset, which cannot take a bare jsonl
    # path (verified 2026-11-19 with mini-swe-agent 2.4.6): we pass the real HF dataset and
    # select the sampled ids with mini's own --filter regex.
    cmds = []
    for arm in ("baseline", "konstant"):
        run = out_dir / f"run_{arm}"
        cmds.append(
            f"{env} mini-extra swebench --subset {DATASET} --split test "
            f"--filter \"^({'|'.join(read_ids(out_dir))})$\" "
            f"-m {MODEL} -c swebench.yaml -c {out_dir}/override_{arm}.yaml "
            f"-o {run}")
        cmds.append(
            f"python -m swebench.harness.run_evaluation --dataset_name {DATASET} "
            f"--predictions_path {run}/preds.json")  # mini writes preds.json (swebench json spec)
    return cmds


def read_ids(out_dir: Path) -> List[str]:
    return (out_dir / "subset_ids.txt").read_text().split()


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.swebench_tier")
    ap.add_argument("--out", default=".tmp/swebench", help="scratch/config output dir")
    ap.add_argument("--n", type=int, default=N_SUBSET)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    import yaml
    from datasets import load_dataset  # heavy import only here (best-effort tier)
    ds = load_dataset(DATASET, split="test")
    wanted = sample_subset([{"repo": r["repo"], "instance_id": r["instance_id"]}
                            for r in ds], a.n)
    (out / "subset_ids.txt").write_text("\n".join(wanted) + "\n")
    with (out / "subset.jsonl").open("w", encoding="utf-8") as f:
        for row in ds:
            if row["instance_id"] in set(wanted):
                f.write(json.dumps(row, default=str) + "\n")
    for arm in ("baseline", "konstant"):
        (out / f"override_{arm}.yaml").write_text(
            yaml.safe_dump(arm_overrides(arm), sort_keys=False))
    print(f"subset: {len(wanted)} instances -> {out/'subset.jsonl'}")
    for c in commands_for(out):
        print(c)


if __name__ == "__main__":
    main()
