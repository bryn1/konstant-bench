"""The tool set BOTH arms share (same schemas, same executor — arms differ ONLY in loop cap).

run_python: sandboxed trial runs (subprocess, cwd=sandbox dir, hard timeout, no deps assumed).
submit:     the arm ends with the submitted completion body; graded by the SUITE, never here.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

SUBMIT_TOOL = "submit"
RUN_TOOL = "run_python"
EXEC_TIMEOUT_S = 20
MAX_TOOL_CHARS = 4000  # tool output truncation keeps the transcript bounded

TOOL_SPECS = [
    {"type": "function", "function": {
        "name": RUN_TOOL,
        "description": "Run a standalone python snippet in a sandbox and return its "
                       "stdout/stderr. Use it to try your code before submitting.",
        "parameters": {"type": "object", "properties": {
            "code": {"type": "string", "description": "Complete runnable python."}},
            "required": ["code"]}}},
    {"type": "function", "function": {
        "name": SUBMIT_TOOL,
        "description": "Submit your final answer: ONLY the code that completes the prompt "
                       "(the text that must follow the given prompt). Ends the episode.",
        "parameters": {"type": "object", "properties": {
            "code": {"type": "string", "description": "The completion body."}},
            "required": ["code"]}}},
]


def _truncate(text: str) -> str:
    if len(text) > MAX_TOOL_CHARS:
        return text[:MAX_TOOL_CHARS] + "\n[... truncated]"
    return text


def execute(name: str, arguments: str, sandbox_dir: Path,
            trial: Optional[Callable[[str], str]] = None) -> Dict[str, Any]:
    """Run one tool call. Returns {"output": str, "submitted": str|None, "rc": int}."""
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError as e:
        return {"output": f"bad tool arguments: {e}", "submitted": None, "rc": 1}
    if name == SUBMIT_TOOL:
        code = args.get("code", "")
        return {"output": "submitted.", "submitted": code, "rc": 0}
    if name == RUN_TOOL:
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        script = sandbox_dir / "trial.py"
        prelude = trial(args.get("code", "")) if trial else args.get("code", "")
        script.write_text(prelude, encoding="utf-8")
        try:
            p = subprocess.run([sys.executable, str(script)], capture_output=True,
                               text=True, timeout=EXEC_TIMEOUT_S, cwd=str(sandbox_dir))
            out = _truncate(f"rc={p.returncode}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
            return {"output": out, "submitted": None, "rc": p.returncode}
        except subprocess.TimeoutExpired:
            return {"output": f"TIMEOUT after {EXEC_TIMEOUT_S}s", "submitted": None, "rc": 124}
    return {"output": f"unknown tool: {name}", "submitted": None, "rc": 1}
