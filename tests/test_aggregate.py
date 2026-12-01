"""RED-LEG gate: pass@1 (>=1 of n) and pass^n (all n) computed correctly.

Covers the all-fail (0) and all-pass (1) cells named in the DoD, a mixed cell that
distinguishes the two metrics, and the cost means.
"""
from benchpro.aggregate import aggregate


def _row(arm, task, resolved, i=100, o=20, tc=1, w=2.0, rep=0):
    return {"model": "m", "arm": arm, "dataset": "humaneval", "task_id": task,
            "repeat": rep, "resolved": resolved, "input_tokens": i,
            "output_tokens": o, "tool_calls": tc, "wall_clock_s": w}


def test_all_fail_cell_is_zero_on_both_metrics():
    rows = [_row("konstant", "HumanEval/0", False, rep=r) for r in range(2)]
    rows += [_row("konstant", "HumanEval/2", False, rep=r) for r in range(2)]
    (agg,) = aggregate(rows)
    assert agg["pass@1"] == 0.0 and agg["pass^n"] == 0.0


def test_all_pass_cell_is_one_on_both_metrics():
    rows = [_row("single_pass", "HumanEval/0", True, rep=r) for r in range(2)]
    rows += [_row("single_pass", "HumanEval/2", True, rep=r) for r in range(2)]
    (agg,) = aggregate(rows)
    assert agg["pass@1"] == 1.0 and agg["pass^n"] == 1.0


def test_mixed_cell_pass_at_1_vs_pass_pow_n():
    # task 0: [True, False] -> pass@1 yes, pass^2 no; task 2: [True, True] -> yes/yes
    rows = [_row("konstant", "HumanEval/0", True, rep=0),
            _row("konstant", "HumanEval/0", False, rep=1),
            _row("konstant", "HumanEval/2", True, rep=0),
            _row("konstant", "HumanEval/2", True, rep=1)]
    (agg,) = aggregate(rows)
    assert agg["pass@1"] == 1.0   # every task resolved at least once
    assert agg["pass^n"] == 0.5   # only task 2 resolved on all repeats


def test_means_are_per_repeat_averages():
    rows = [_row("konstant", "HumanEval/0", True, i=100, o=30, tc=3, w=4.0, rep=0),
            _row("konstant", "HumanEval/0", False, i=200, o=10, tc=1, w=2.0, rep=1)]
    (agg,) = aggregate(rows)
    assert agg["mean_input_tokens"] == 150.0
    assert agg["mean_output_tokens"] == 20.0
    assert agg["mean_tool_calls"] == 2.0
    assert agg["mean_wall_clock_s"] == 3.0


def test_groups_split_per_arm():
    rows = [_row("konstant", "HumanEval/0", True, rep=0),
            _row("single_pass", "HumanEval/0", False, rep=0)]
    aggs = aggregate(rows)
    assert len(aggs) == 2
    by_arm = {a["arm"]: a for a in aggs}
    assert by_arm["konstant"]["pass@1"] == 1.0
    assert by_arm["single_pass"]["pass@1"] == 0.0
