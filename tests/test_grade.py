"""RED-LEG gate: resolved flips ONLY on the suite's hidden EvalPlus tests.

Uses the REAL grader on the REAL cached HumanEval+ dataset (task HumanEval/0,
has_close_elements). Each leg states the failure it proves; the red run of the broken
implementation is captured in .audits (DoD: a gate that never went RED is not a gate).
"""
from benchpro.grade import grade

TASK = "HumanEval/0"


def test_planted_always_failing_stub_scores_resolved_false():
    # A stub that returns False always MUST fail the hidden suite (some hidden inputs
    # require True). If this test ever passes while grade() says True, the gate is broken.
    g = grade("humaneval", TASK, "\n    return False\n")
    assert g["resolved"] is False
    assert g["base_status"] != "pass" or g["plus_status"] != "pass"
    # fix cycle 1: the zero self-explains which hidden tier rejected it (G8 kill).
    assert g["grade_reason"] == "assert_fail:base"


def test_printing_pass_does_not_flip_resolved():
    # A submission that PRINTS "PASS" and returns True always (raises nothing) must NOT be
    # resolved: hidden tests check per-input outputs, not stdout or silence.
    g = grade("humaneval", TASK, "\n    print('PASS')\n    return True\n")
    assert g["resolved"] is False


def test_unparseable_completion_reasons_syntax_error():
    # The reason vocabulary the rows use must cover the real failure classes (fix cycle 1).
    g = grade("humaneval", TASK, "\n    return (((\n")
    assert g["resolved"] is False
    assert g["grade_reason"] == "syntax_error"


def test_canonical_solution_resolves_true():
    # GREEN anchor: the gate is not vacuously False — the canonical completion passes the
    # same hidden suite. (Without this, a broken-always-False grader would look safe.)
    from evalplus.data import get_human_eval_plus
    canonical = get_human_eval_plus()[TASK]["canonical_solution"]
    g = grade("humaneval", TASK, canonical)
    assert g["resolved"] is True
    assert g["grade_reason"] == "pass"  # the reason agrees with the green (fix cycle 1)
