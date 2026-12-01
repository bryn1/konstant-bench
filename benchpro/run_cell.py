"""Run one cell = (model, arm, task-set) x n repeats; one row per repeat.

Per repeat we capture: resolved (bool, from the held-out grade), input_tokens,
output_tokens, tool_calls, wall_clock_s, exit_code. Rows append to a JSONL result file;
full transcripts go to the scratch dir (committed results stay compact).
Production default n>=5; n=2 smoke is explicitly allowed (MC 12710 DoD).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from . import arms, grade as grade_mod
from .evalplus_tier import load_tasks, trial_prelude
from .llm import MODEL_ID, LaneE


def run_cell(dataset: str, task_ids: List[str], arm: str, n: int, out_dir: Path,
             tmp_dir: Path, model: str = MODEL_ID,
             turn_cap: int | None = None) -> List[Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    rows: List[Dict[str, Any]] = []
    for task in load_tasks(dataset, task_ids):
        for rep in range(n):
            llm = LaneE(model=model)
            sandbox = tmp_dir / "sandbox" / f"{task['task_id'].replace('/', '_')}-{rep}"
            rec = arms.run_arm(task, arm, llm, sandbox, turn_cap=turn_cap,
                               trial=trial_prelude)
            g = grade_mod.grade(dataset, task["task_id"], rec["completion"])
            row = {k: rec[k] for k in ("arm", "model", "task_id", "dataset", "turns",
                                       "tool_calls", "input_tokens", "output_tokens",
                                       "wall_clock_s", "exit_code")}
            row.update({"repeat": rep, "resolved": g["resolved"],
                        "base_status": g["base_status"], "plus_status": g["plus_status"],
                        "submitted": rec["submitted"],
                        # fix cycle 1: every row self-explains (raw graded completion +
                        # one-line reason); a zero is never silent (G8 killed).
                        "completion": rec["completion"],
                        "grade_reason": g["grade_reason"]})
            rows.append(row)
            with results_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            tpath = tmp_dir / "transcripts" / f"{arm}-{task['task_id'].replace('/', '_')}-{rep}.json"
            tpath.parent.mkdir(parents=True, exist_ok=True)
            tpath.write_text(json.dumps(rec["transcript"], ensure_ascii=False, indent=1))
            print(f"[{arm}] {task['task_id']} rep{rep}: resolved={g['resolved']} "
                  f"reason={g['grade_reason']} "
                  f"turns={rec['turns']} tools={rec['tool_calls']} "
                  f"in={rec['input_tokens']} out={rec['output_tokens']} "
                  f"wall={rec['wall_clock_s']}s")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.run_cell")
    ap.add_argument("--dataset", default="humaneval", choices=["humaneval", "mbpp"])
    ap.add_argument("--tasks", required=True, help="comma-separated task ids")
    ap.add_argument("--arm", required=True, choices=list(arms.ARMS))
    ap.add_argument("--n", type=int, default=5, help="repeats (smoke: 2; production default 5)")
    ap.add_argument("--out", default="results", help="results dir (committed artifacts)")
    ap.add_argument("--tmp", default=".tmp/run", help="scratch dir for transcripts")
    ap.add_argument("--turn-cap", type=int, default=None,
                    help="konstant-only override; single_pass is always 1 turn")
    a = ap.parse_args()
    if a.n < 2:
        ap.error("n>=2 required (sampling lane: single runs are directional only)")
    run_cell(a.dataset, a.tasks.split(","), a.arm, a.n, Path(a.out), Path(a.tmp),
             turn_cap=a.turn_cap if a.arm == arms.KONSTANT else None)


if __name__ == "__main__":
    main()
