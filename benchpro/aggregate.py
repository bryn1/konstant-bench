"""Aggregate result rows per (model, arm[, tier/dataset]).

pass@1 = mean over tasks of (>=1 of n repeats resolved)   — the "at least once" rate
pass^n = mean over tasks of (all n repeats resolved)      — the reliability view
plus mean tokens / tool_calls / wall_clock per repeat. Pure over JSONL rows; no I/O here.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Tuple


def aggregate(rows: Iterable[Dict[str, Any]],
              keys: Tuple[str, ...] = ("model", "arm", "dataset")) -> List[Dict[str, Any]]:
    groups: Dict[Tuple, Dict[str, List[Dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list))
    for r in rows:
        groups[tuple(r[k] for k in keys)][r["task_id"]].append(r)
    out = []
    for gkey, per_task in sorted(groups.items()):
        pass1, passn, n_reps = [], [], []
        means = defaultdict(list)
        for task_rows in per_task.values():
            resolved = [bool(r["resolved"]) for r in task_rows]
            pass1.append(any(resolved))
            passn.append(all(resolved))
            n_reps.append(len(task_rows))
            for r in task_rows:
                for m in ("input_tokens", "output_tokens", "tool_calls", "wall_clock_s"):
                    means[m].append(r[m])
        rec = dict(zip(keys, gkey))
        rec.update({
            "tasks": len(per_task), "repeats_per_task": sorted(set(n_reps)),
            "pass@1": round(sum(pass1) / len(pass1), 4),
            "pass^n": round(sum(passn) / len(passn), 4),
            "mean_input_tokens": round(sum(means["input_tokens"]) / len(means["input_tokens"]), 1),
            "mean_output_tokens": round(sum(means["output_tokens"]) / len(means["output_tokens"]), 1),
            "mean_tool_calls": round(sum(means["tool_calls"]) / len(means["tool_calls"]), 2),
            "mean_wall_clock_s": round(sum(means["wall_clock_s"]) / len(means["wall_clock_s"]), 2),
        })
        out.append(rec)
    return out
