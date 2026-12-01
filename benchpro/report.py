"""Report: per-cell + summary tables (CSV + markdown), with the honesty header.

The header is printed at the TOP of every artifact and of stdout — a reader can never
inherit a number without the methodology caveat (MC 12710 DoD).
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from .aggregate import aggregate

CARD_HEADER = ("NOT A MODEL-CARD NUMBER — bespoke/EvalPlus tiers are off-protocol smoke; "
               "only a public-suite (SWE-bench Verified) run with its own held-out tests "
               "is card-METHODOLOGY-comparable")
DISCLOSURES = [
    "CONTAMINATION: EvalPlus/LCB-class suites are 2023-24 vintage — tasks and public tests "
    "may sit in the model's pretraining data; treat deltas as contamination-inflated.",
    "SINGLE-SHOT DIRECTIONAL: the lane samples (temperature 0.6, not greedy) — repeated "
    "identical prompts can differ; small-n rows are directional, not reproducible numbers.",
    "GRADER: the suites' own held-out tests (EvalPlus augmented hidden suites; SWE-bench "
    "test_patch F2P/P2P via the official harness) — never model-authored tests; no LLM rubric.",
]


def load_rows(paths: List[Path]) -> List[Dict[str, Any]]:
    rows = []
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def per_cell(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cells: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        cells.setdefault((r["model"], r["arm"], r["dataset"], r["task_id"]), []).append(r)
    out = []
    for key, rs in sorted(cells.items()):
        out.append({"model": key[0], "arm": key[1], "dataset": key[2], "task_id": key[3],
                    "n": len(rs), "resolved": sum(bool(r["resolved"]) for r in rs),
                    "mean_input_tokens": round(sum(r["input_tokens"] for r in rs) / len(rs), 1),
                    "mean_output_tokens": round(sum(r["output_tokens"] for r in rs) / len(rs), 1),
                    "mean_tool_calls": round(sum(r["tool_calls"] for r in rs) / len(rs), 2),
                    "mean_wall_clock_s": round(sum(r["wall_clock_s"] for r in rs) / len(rs), 2)})
    return out


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _md_table(rows: List[Dict[str, Any]]) -> str:
    head = "| " + " | ".join(rows[0].keys()) + " |"
    sep = "|" + "---|" * len(rows[0])
    body = ["| " + " | ".join(str(r[k]) for k in rows[0]) + " |" for r in rows]
    return "\n".join([head, sep, *body])


def main() -> None:
    ap = argparse.ArgumentParser(prog="benchpro.report")
    ap.add_argument("--results", required=True, nargs="+", help="result JSONL file(s)")
    ap.add_argument("--out", default=None, help="dir for summary.csv/md (default: stdout only)")
    a = ap.parse_args()
    rows = load_rows([Path(p) for p in a.results])
    if not rows:
        raise SystemExit("no result rows found")
    cell_rows, summary_rows = per_cell(rows), aggregate(rows)
    header_block = "\n".join([CARD_HEADER, *[f"  - {d}" for d in DISCLOSURES]])
    print(header_block + "\n")
    print("== per-cell ==\n" + _md_table(cell_rows))
    print("\n== summary (per model/arm/tier) ==\n" + _md_table(summary_rows))
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "summary.md").write_text(
            header_block + "\n\n## per-cell\n\n" + _md_table(cell_rows)
            + "\n\n## summary\n\n" + _md_table(summary_rows) + "\n", encoding="utf-8")
        _write_csv(out / "per_cell.csv", cell_rows)
        _write_csv(out / "summary.csv", summary_rows)
        print(f"\nwrote {out}/{{summary.md,per_cell.csv,summary.csv}}")


if __name__ == "__main__":
    main()
