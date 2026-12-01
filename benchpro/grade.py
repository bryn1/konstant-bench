"""Graded by the SUITE'S OWN held-out tests — REUSE, never ours.

EvalPlus: the augmented hidden test suites (HumanEval+ 80x, MBPP+ 35x more tests than the
originals) via evalplus' own checker (evalplus.evaluate.check_correctness -> untrusted_check).
The model's self-authored / printed "tests" are NEVER consulted. Family-neutral: pass/fail is
programmatic (process status + per-input result array), no LLM rubric anywhere.
"""
from __future__ import annotations

import ast
from typing import Any, Dict, Optional

from evalplus.data import get_human_eval_plus, get_human_eval_plus_hash
from evalplus.data import get_mbpp_plus, get_mbpp_plus_hash
from evalplus.eval import FAIL, PASS, TIMEOUT
from evalplus.eval._special_oracle import MBPP_OUTPUT_NOT_NONE_TASKS
from evalplus.evaluate import check_correctness, get_groundtruth

_DATASETS: Dict[str, Dict[str, Any]] = {}  # name -> {"problems", "expected_output"}


def _get(dataset: str) -> Dict[str, Any]:
    if dataset not in _DATASETS:
        if dataset == "humaneval":
            problems = get_human_eval_plus()
            expected = get_groundtruth(problems, get_human_eval_plus_hash(), [])
        elif dataset == "mbpp":
            problems = get_mbpp_plus()
            expected = get_groundtruth(problems, get_mbpp_plus_hash(),
                                       MBPP_OUTPUT_NOT_NONE_TASKS)
        else:
            raise ValueError(f"unknown dataset {dataset!r}")
        _DATASETS[dataset] = {"problems": problems, "expected_output": expected}
    return _DATASETS[dataset]


def _grade_reason(completion: str, syntax_error: bool, base_status: Optional[str],
                  plus_status: Optional[str]) -> str:
    """One-line self-explaining reason for every row (G8 kill: no silent zeros)."""
    if not completion.strip():
        return "empty_completion"
    if syntax_error:
        return "syntax_error"
    for tier, status in (("base", base_status), ("plus", plus_status)):
        if status is None or status == PASS:
            continue
        kind = "assert_fail" if status == FAIL else ("timeout" if status == TIMEOUT
                                                     else "unknown")
        return f"{kind}:{tier}"
    return "pass"


def grade(dataset: str, task_id: str, completion: str,
          base_only: bool = False) -> Dict[str, Any]:
    """resolved=True ONLY IF the suite's hidden tests all pass on prompt+completion.

    A completion that merely prints/raises-nothing cannot flip this: PASS requires every
    hidden input to produce the expected output (evalplus untrusted_check semantics).
    grade_reason makes any False self-explaining: empty_completion / syntax_error /
    assert_fail:<tier> / timeout:<tier> / pass (fix cycle 1, MC 12710).
    """
    ctx = _get(dataset)
    problem = ctx["problems"][task_id]
    solution = problem["prompt"] + (completion or "")
    syntax_error = False
    try:
        ast.parse(solution)
    except SyntaxError:
        syntax_error = True  # evalplus also fails it; the reason names why
    res = check_correctness(dataset, 0, problem, solution, ctx["expected_output"][task_id],
                            base_only=base_only)
    base_status = res["base"][0]
    plus_status = res["plus"][0] if not base_only else None
    resolved = base_status == PASS and (base_only or plus_status == PASS)
    return {"task_id": task_id, "dataset": dataset, "resolved": resolved,
            "base_status": base_status, "plus_status": plus_status,
            "grade_reason": _grade_reason(completion or "", syntax_error,
                                          base_status, plus_status)}
