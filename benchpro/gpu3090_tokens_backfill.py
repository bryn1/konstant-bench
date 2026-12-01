# reason: one-off merge of sidecar token truth into 3090 rows written BEFORE the
# write-time merge was wired (lead ruling 2026-11-27: "the row is the record the owner
# audits; a ping that outruns the row is exactly the class we've been hunting").
"""Back-merge <iid>.tokens.json sidecars into rows.jsonl (3090 arms).

Rules (lead, verbatim): REPLACE the tokens_unmeasured_s1 note ONLY where sidecar
coverage is complete; mixed/no-traffic rows keep honest labels.
  - ok row + sidecar tokens_source=='proxy' + tokens.total>0 + NO 'disclosure' key
    -> merge input/output/total_tokens, tokens_source='proxy', lane_window_bound
    (+bound_note) from the sidecar, note token 'tokens_unmeasured_s1' is replaced by
    'tokens_backfilled=v1'.
  - mixed (disclosure-annotated, e.g. matplotlib__matplotlib-23299: pre-swap phases
    ran direct) and lane-no-traffic rows: row NOT touched — the s1 note stays true.
  - idempotent: rows already merged or carrying token columns are skipped; re-running
    is free. Atomic rewrite (tmp+rename), never a partial ledger.

Usage: python -m benchpro.gpu3090_tokens_backfill           # dry preview
       python -m benchpro.gpu3090_tokens_backfill --apply   # the merge
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MODELS = ["qwen3.8-27b", "mellum2.1-12b", "ornith-1.5-35b-a3b"]


def merge_model(model: str, apply: bool) -> dict:
    ep = REPO / "results" / "konstant_on" / model
    rows_p = ep / "rows.jsonl"
    stats = {"rows": 0, "merged": 0, "mixed_kept": 0, "s1_no_sidecar": 0, "already": 0}
    if not rows_p.exists():
        return stats
    out_lines = []
    for line in rows_p.read_text(encoding="utf-8").splitlines():
        stats["rows"] += 1
        r = json.loads(line)
        note = r.get("note") or ""
        if r.get("status") == "ok" and "tokens_unmeasured_s1" in note and "tokens_backfilled" not in note:
            side = ep / f"{r['instance_id']}.tokens.json"
            d = json.loads(side.read_text(encoding="utf-8")) if side.exists() else None
            t = (d or {}).get("tokens") or {}
            if d and d.get("tokens_source") == "proxy" and t.get("total"):
                if "disclosure" in d:
                    stats["mixed_kept"] += 1          # honest label stands (lead rule)
                else:
                    r["input_tokens"] = t.get("prompt", 0)
                    r["output_tokens"] = t.get("completion", 0)
                    r["total_tokens"] = t.get("total", 0)
                    r["tokens_source"] = d["tokens_source"]
                    r["lane_window_bound"] = d.get("lane_window_bound")
                    r["lane_window_bound_note"] = d.get("bound_note")
                    r["note"] = note.replace("tokens_unmeasured_s1", "tokens_backfilled=v1")
                    stats["merged"] += 1
            else:
                stats["s1_no_sidecar"] += 1            # no-traffic/infra-era: s1 stays true
        elif r.get("status") == "ok" and r.get("tokens_source"):
            stats["already"] += 1
        out_lines.append(json.dumps(r))
    if apply and stats["merged"]:
        tmp = rows_p.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
        tmp.replace(rows_p)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write merged rows (default: preview)")
    a = ap.parse_args()
    for m in MODELS:
        s = merge_model(m, a.apply)
        tag = "APPLIED" if a.apply else "PREVIEW"
        print(f"{tag} {m}: rows={s['rows']} merged={s['merged']} "
              f"mixed-kept={s['mixed_kept']} s1-no-sidecar={s['s1_no_sidecar']} already-tokened={s['already']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
