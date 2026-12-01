"""Collect: pass@1 / pass^5 per arm over the campaign subset + mean cost (REUSE, no new math).

pass@1 = mean over instances of (>=1 of n repeats resolved); pass^n = mean of (all n).
status=infra_error rows are EXCLUDED from pass@k (an infra fault is not a capability
zero) and reported separately. Header reuses benchpro.report's NOT-A-CARD-NUMBER block.
Run: .venv-swe/bin/python -m benchpro.campaign_report --results results/campaign/rows.jsonl
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .aggregate import aggregate
from .report import CARD_HEADER, DISCLOSURES, _md_table, load_rows

SCORED_KEYS = ("model", "arm", "dataset")  # benchpro.aggregate grouping


def campaign_summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Split terminal rows into scored (status ok) vs excluded infra_error, per arm."""
    scored: List[Dict[str, Any]] = []
    excluded = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r.get("status", "ok") == "ok":
            scored.append({**r, "task_id": r["instance_id"]})
        else:
            excluded[r["arm"]][r.get("note") or "infra_error"] += 1
    return {"agg": aggregate(scored, keys=SCORED_KEYS),
            "excluded": {arm: dict(v) for arm, v in sorted(excluded.items())}}


def render(rows: List[Dict[str, Any]]) -> str:
    out = [CARD_HEADER, *[f"  - {d}" for d in DISCLOSURES], ""]
    if not rows:
        return "\n".join(out + ["no rows yet"])
    s = campaign_summary(rows)
    if s["agg"]:
        out.append("== per-arm (status=ok rows) ==\n" + _md_table(s["agg"]))
    if s["excluded"]:
        ex_rows = [{"arm": arm, "note": note, "rows": n}
                   for arm, notes in s["excluded"].items() for note, n in sorted(notes.items())]
        out.append("\n== excluded from pass@k (infra_error rows) ==\n" + _md_table(ex_rows))
    done = defaultdict(lambda: defaultdict(int))
    for r in rows:
        done[r["arm"]][r["instance_id"]] += 1
    prog = [{"arm": arm, "episodes": sum(v.values()), "instances": len(v)}
            for arm, v in sorted(done.items())]
    out.append("\n== progress ==\n" + _md_table(prog))
    return "\n".join(out)


def report_rows(paths: Iterable[Path]) -> None:
    print(render(load_rows(list(paths))), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.campaign_report")
    ap.add_argument("--results", required=True, nargs="+", help="campaign rows.jsonl")
    a = ap.parse_args()
    report_rows([Path(p) for p in a.results])


if __name__ == "__main__":
    main()
