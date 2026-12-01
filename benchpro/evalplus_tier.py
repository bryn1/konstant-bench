"""CHEAP tier adapter: EvalPlus HumanEval+ / MBPP+ (pip-only, no docker).

Both arms generate the completing code; the hidden EvalPlus tests (benchpro.grade) grade it.
The augmented tests are NEVER placed in the prompt — the model sees only the public prompt
(docstring examples included), exactly as in the official EvalPlus protocol.
"""
from __future__ import annotations

from typing import Any, Dict, List

from evalplus.data import get_human_eval_plus, get_mbpp_plus

DATASET_GETTERS = {"humaneval": get_human_eval_plus, "mbpp": get_mbpp_plus}

USER_TEMPLATE = (
    "Complete this python task.\n\n{prompt}\n\n"
    "Reply with ONLY the completing code (indented body for a given signature; the full "
    "additional code for a task description). Do not repeat the prompt. You may call "
    "submit(code) with the same text instead of replying."
)


def load_tasks(dataset: str, task_ids: List[str]) -> List[Dict[str, Any]]:
    """Slice the official dataset by task ids -> driver task dicts."""
    problems = DATASET_GETTERS[dataset]()
    tasks = []
    for tid in task_ids:
        problem = problems[tid]
        tasks.append({"dataset": dataset, "task_id": tid, "prompt": problem["prompt"],
                      "entry_point": problem["entry_point"],
                      "user_prompt": USER_TEMPLATE.format(prompt=problem["prompt"])})
    return tasks


def trial_prelude(code: str) -> str:
    """run_python sandbox hook: wrap nothing — snippets run as-is (kept for one seam)."""
    return code
