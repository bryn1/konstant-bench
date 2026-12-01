"""RED-LEG gate: the two arms differ ONLY by loop count (same prompt/tools/decoding).

FakeLLM scripts the model; every call is recorded. Baseline transcript MUST be 1 model
turn; konstant MUST continue to the same scripted submit. Identical first-call kwargs
(system prompt, tool specs, decoding) prove nothing else differs. Fix-cycle-1 red-legs
add: a fenced one-shot answer normalizes to executable code (never exit 2), and a
prose-only answer surfaces grade_reason="empty_completion".
"""
import ast
import copy

import pytest

from benchpro import arms
from benchpro.arms import KONSTANT, SINGLE_PASS, run_arm

TASK = {"dataset": "humaneval", "task_id": "HumanEval/0", "prompt": "def f():",
        "entry_point": "f", "user_prompt": "Complete:\ndef f():"}


class FakeLLM:
    model = "fake-model"
    decoding = {"temperature": 0.6}

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def call(self, messages, tools=None):
        self.calls.append({"messages": copy.deepcopy(messages), "tools": copy.deepcopy(tools),
                           "decoding": dict(self.decoding)})
        return self.script.pop(0)


def _resp(content=None, tool_calls=None, pt=10, ct=5):
    return {"content": content, "tool_calls": tool_calls or [], "prompt_tokens": pt,
            "completion_tokens": ct, "finish_reason": "stop", "wall_clock_s": 0.1}


def _tool_call(name, code, cid="c1"):
    import json
    return [{"id": cid, "name": name, "arguments": json.dumps({"code": code})}]


def _submit_resp(code="    return 42\n", cid="c9"):
    return _resp(tool_calls=_tool_call("submit", code, cid))


def _run_resp(code="print(1)", cid="c1"):
    return _resp(tool_calls=_tool_call("run_python", code, cid))


def test_baseline_transcript_is_one_turn(tmp_path):
    script = [_run_resp(), _submit_resp()]
    rec = run_arm(TASK, SINGLE_PASS, FakeLLM(script), tmp_path)
    assert rec["turns"] == 1
    assistants = [m for m in rec["transcript"] if m["role"] == "assistant"]
    assert len(assistants) == 1


def test_konstant_continues_same_script_to_submit(tmp_path):
    script = [_run_resp(), _submit_resp()]
    rec = run_arm(TASK, KONSTANT, FakeLLM(script), tmp_path)
    assert rec["turns"] == 2
    assert rec["completion"] == "    return 42\n"
    assert rec["exit_code"] == 0


def test_arms_differ_only_by_loop_count(tmp_path):
    script_a = [_submit_resp(code="    return 1\n")]
    script_b = [_submit_resp(code="    return 1\n")] * 2
    llm_a, llm_b = FakeLLM(script_a), FakeLLM(script_b)
    rec_a = run_arm(TASK, SINGLE_PASS, llm_a, tmp_path / "a")
    rec_b = run_arm(TASK, KONSTANT, llm_b, tmp_path / "b")
    ka, kb = llm_a.calls[0], llm_b.calls[0]  # first model call of each arm
    assert ka["messages"][0] == kb["messages"][0]      # same system prompt
    assert ka["messages"][1] == kb["messages"][1]      # same user prompt
    assert ka["tools"] == kb["tools"]                  # same tool set
    assert ka["decoding"] == kb["decoding"]            # same decoding
    assert rec_a["turns"] == 1 and rec_b["turns"] == 1  # both ended on submit
    assert rec_a["completion"] == rec_b["completion"]


def test_konstant_stops_at_turn_cap_without_submit(tmp_path):
    script = [_run_resp(code=f"print({i})") for i in range(20)]
    llm = FakeLLM(script)
    rec = run_arm(TASK, KONSTANT, llm, tmp_path, turn_cap=3)
    assert len(llm.calls) == 3 and rec["turns"] == 3
    assert rec["exit_code"] == 2  # never submitted, no fence -> not gradeable


def test_turn_cap_never_leaks_into_baseline(tmp_path):
    # Regression (live smoke 2026-11-19): the CLI default cap once leaked into single_pass
    # and it ran 4 turns. An override MUST NOT touch the baseline cap.
    script = [_run_resp(code=f"print({i})") for i in range(20)]
    llm = FakeLLM(script)
    rec = run_arm(TASK, SINGLE_PASS, llm, tmp_path, turn_cap=5)
    assert len(llm.calls) == 1 and rec["turns"] == 1


def test_unknown_arm_rejected(tmp_path):
    with pytest.raises(ValueError):
        run_arm(TASK, "agentless", FakeLLM([_submit_resp()]), tmp_path)


# ---- RED-LEGS for the fix cycle 1 (finding-arms-asym, MC 12710) -------------
# At 4fe6135 the single_pass arm scored pass@1=0.0 on trivial tasks because its
# extraction path yielded "" (G8: extraction artifact scored as capability zero).
# These legs pin the fair one-shot baseline: fenced/plain-text code MUST grade,
# and nothing-extractable MUST be self-explaining via grade_reason.


def test_single_pass_fenced_reply_normalizes_to_executable_code(tmp_path):
    # RED at 4fe6135: the old extractor mangled a ```python3 fence (lstrip of the
    # char class "python" left "3" glued to the body) -> unparseable completion.
    reply = (
        "Sure, here you go:\n```python3\n"
        "    for i, x in enumerate(numbers):\n"
        "        for y in numbers[i + 1:]:\n"
        "            if abs(x - y) < 1:\n"
        "                return True\n"
        "    return False\n```\n"
        "Let me know if you need anything else!"
    )
    rec = run_arm(TASK, SINGLE_PASS, FakeLLM([_resp(content=reply)]), tmp_path)
    assert rec["exit_code"] != 2, "a fenced function must NOT be an exit-2 row"
    c = rec["completion"]
    assert "```" not in c and "Sure" not in c and "Let me know" not in c
    ast.parse("if True:\n" + c)  # the normalizer returned an executable function body
    assert c.startswith("    for i, x in enumerate(numbers):")


def test_prose_only_reply_is_self_explaining_empty_completion(tmp_path):
    # RED at 4fe6135: grade() carried no reason; a zero was silent (G8).
    from benchpro.grade import grade

    rec = run_arm(TASK, SINGLE_PASS,
                  FakeLLM([_resp(content="I am sorry, I cannot complete this task.")]),
                  tmp_path)
    assert rec["completion"] == "" and rec["exit_code"] == 2
    g = grade("humaneval", TASK["task_id"], rec["completion"])
    assert g["resolved"] is False
    assert g["grade_reason"] == "empty_completion"
