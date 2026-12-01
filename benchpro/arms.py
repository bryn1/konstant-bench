"""The TWO arms. Same model, same decoding (benchpro.llm pin), same tool set, same prompt.

The ONLY difference is the loop cap:
  single_pass : max_turns = 1  (the standard EvalPlus one-shot completion baseline: the
                model's reply IS the completion; it must never depend on emitting a tool call)
  konstant    : max_turns = N  (read -> act -> run tests -> revise, until submit or cap)
"konstant on/off" is this toggle and nothing else (MC 12710 §0 semantics).
Fix cycle 1 (finding-arms-asym): ONE shared completion normalizer (normalize_completion)
is applied to BOTH arms' final answer before grading, so the difference between the arms
is never the delivery/extraction path — only the loop (extra turns + run_python).
"""
from __future__ import annotations

import ast
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import tools

SINGLE_PASS = "single_pass"
KONSTANT = "konstant"
ARMS = (SINGLE_PASS, KONSTANT)
KONSTANT_TURN_CAP = 8
ARM_MAX_TURNS = {SINGLE_PASS: 1, KONSTANT: KONSTANT_TURN_CAP}

SYSTEM_PROMPT = (
    "You are a precise python coder. You receive a python prompt (a function signature with "
    "docstring, or a task description) that you must COMPLETE. Rules:\n"
    "- Your answer is ONLY the completing code (the indented body that follows the given "
    "signature; the full additional code for a task description), never the prompt text "
    "itself, never markdown fences, never prose.\n"
    "- Prefer to answer immediately by writing the code as your reply. You may use run_python "
    "to try code when unsure, and you may end by calling submit with the final code instead; "
    "the graded text is the completing code either way. Example calls printed in the prompt "
    "are the only public checks; trust nothing else you cannot run.\n"
    "- Complete the function exactly as specified; do not rename it."
)


def _clean_block(block: str) -> str:
    """Inside-out of one fenced region: drop a bare language tag line, trim blank edges."""
    lines = block.split("\n")
    if lines and lines[0].strip().lower() in ("", "python", "python3", "py"):
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def _parses(text: str) -> bool:
    """Deterministic: does this text pass as python, whole or as an indented suite body?"""
    for probe in (text, "if True:\n" + text):
        try:
            ast.parse(probe)
            return True
        except SyntaxError:
            continue
    return False


def _longest_indented_run(text: str) -> str:
    """The largest contiguous block of indented lines (prose is never indented)."""
    runs: List[List[str]] = []
    cur: List[str] = []
    for line in text.split("\n"):
        if line.strip() and line[:1] in (" ", "\t"):
            cur.append(line)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return "\n".join(max(runs, key=len)) if runs else ""


def normalize_completion(text: Optional[str]) -> str:
    """ONE shared submission-normalizer: model answer text -> the code to grade, or "".

    Deterministic completion extraction on the evalplus --mode complete basis: fenced
    ```python code is unwrapped (longest region wins); unprefixed code is accepted when it
    parses (whole or as an indented suite); a mixed prose+code reply yields its longest
    indented run when that parses; empty/prose-only yields "" (grade_reason then says
    empty_completion — a zero is self-explaining, G8 killed for this instrument).
    """
    if not text or not text.strip():
        return ""
    if "```" in text:
        parts = text.split("```")
        cands = [b for b in (_clean_block(parts[i]) for i in range(1, len(parts), 2)) if b]
        if cands:
            return max(cands, key=len)
    if _parses(text):
        return text
    run = _longest_indented_run(text)
    if run and _parses(run):
        return run
    return ""


def run_arm(task: Dict[str, Any], arm: str, llm: Any, sandbox_dir: Path,
            turn_cap: Optional[int] = None, trial: Optional[Callable[[str], str]] = None) -> Dict[str, Any]:
    """Run one episode. Returns the arm transcript record (completion is graded by benchpro.grade)."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm {arm!r}; arms are {ARMS}")
    # turn_cap is a konstant-only knob: single_pass is 1 by DEFINITION (an override here
    # would silently fuse the arms — real bug caught by the first live smoke, 2026-11-19).
    max_turns = turn_cap if (arm == KONSTANT and turn_cap) else ARM_MAX_TURNS[arm]
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": task["user_prompt"]}]
    t0 = time.time()
    in_tok = out_tok = n_tool_calls = model_turns = 0
    submitted: Optional[str] = None
    exit_code = 2  # 2 = never submitted / no extractable completion
    while model_turns < max_turns:
        resp = llm.call(messages, tools=tools.TOOL_SPECS)
        model_turns += 1
        in_tok += resp["prompt_tokens"]
        out_tok += resp["completion_tokens"]
        messages.append({"role": "assistant", "content": resp["content"],
                         **({"tool_calls": [
                             {"id": tc["id"], "type": "function",
                              "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                             for tc in resp["tool_calls"]]} if resp["tool_calls"] else {})})
        if not resp["tool_calls"]:
            break  # plain-text answer; fallback extraction below
        for tc in resp["tool_calls"]:
            n_tool_calls += 1
            res = tools.execute(tc["name"], tc["arguments"], sandbox_dir, trial=trial)
            if res["submitted"] is not None:
                submitted = res["submitted"]
            messages.append({"role": "tool", "tool_call_id": tc["id"],
                             "name": tc["name"], "content": res["output"]})
        if submitted is not None:
            break
    # ONE shared normalizer for BOTH arms: the submitted text and the plain-text
    # one-shot answer are delivered through the identical extraction path.
    completion = normalize_completion(submitted if submitted is not None else
                                       (messages[-1].get("content")
                                        if messages[-1]["role"] == "assistant" else ""))
    if submitted is not None or completion.strip():
        exit_code = 0
    return {"arm": arm, "model": llm.model, "task_id": task["task_id"],
            "dataset": task["dataset"], "turns": model_turns, "tool_calls": n_tool_calls,
            "completion": completion, "submitted": submitted is not None,
            "input_tokens": in_tok, "output_tokens": out_tok,
            "wall_clock_s": round(time.time() - t0, 3), "exit_code": exit_code,
            "transcript": messages}
