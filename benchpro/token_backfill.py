"""token_backfill.py — recover konstant-ON-arm per-episode token totals post-hoc.

Why this exists: the ON arm's ledger rows (benchpro/konstant_on.py) carry
input_tokens/output_tokens=0 with note=tokens_unmeasured_s1, while the vanilla arm sums
per-call API usage. The ONLY place per-episode token usage is persisted is the dsh session
transcript each phase writes under its own private DSH_HOME
(`<twin>/var/harness/dsh/phases/<label>-<rand>/home/sessions/<cwd-slug>/session-*/session.v4.jsonl.zstd`),
as `assistant/message` records with `usage{inputTokens,outputTokens,cacheReadTokens,...}`.
konstant's DshAdapter.cleanup() rmtrees that home after EVERY phase, so totals are only
complete when those transcripts are preserved (write-time capture; see EVIDENCE). This
extractor reads whatever transcripts exist — live twin paths and/or snapshot copies — maps
them to episodes by the transcript's session cwd, and sums usage per episode.

Counting convention (keeps the ON arm comparable to the vanilla arm, which sums raw
OpenAI usage.prompt_tokens, i.e. ALL prompt tokens incl. cached):
    input_tokens  = Σ (usage.inputTokens + usage.cacheReadTokens)   per assistant step
    output_tokens = Σ usage.outputTokens
    total         = input_tokens + output_tokens
Raw fields are kept in the output as well.

Episodes are "complete" only when every executed phase of every konstant run of that
episode has a surviving transcript (phases_with_data == phases_executed, phases>0).

Usage:
    python3 -m benchpro.token_backfill --ep-root results/konstant_on/flash \
        [--twin ~/bench-pro-konstant/flash] [--sessions-extra /tmp/snap] [instance ...]
Read-only: opens transcripts with zstdcat, never writes under the twin or ep-root.
Stdlib only (zstdcat from PATH). Exit 0 always; completeness is per-row data, not exit code.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

TRANSCRIPT = "session.v4.jsonl.zstd"


def _zstd_lines(path: str) -> Iterator[str]:
    """Yield decoded lines of a zstd jsonl file via the system zstdcat (read-only)."""
    proc = subprocess.Popen(["zstdcat", path], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            yield line
    finally:
        proc.stdout.close()
        proc.wait()


def session_cwd(path: str) -> str:
    """The session cwd from the transcript's first record ('' if unreadable)."""
    for line in _zstd_lines(path):
        try:
            return str(json.loads(line).get("cwd", ""))
        except (json.JSONDecodeError, ValueError):
            continue
    return ""


def sum_session_usage(path: str) -> Dict[str, Any]:
    """Sum per-step usage over one transcript (per assistant/message record, once)."""
    out: Dict[str, Any] = {"cwd": "", "steps": 0, "input_tokens": 0, "output_tokens": 0,
                           "raw_input_tokens": 0, "cache_read_tokens": 0, "model": ""}
    for line in _zstd_lines(path):
        try:
            rec = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue          # truncated tail of a killed phase: skip the partial line
        if rec.get("type") == "session":
            out["cwd"] = str(rec.get("cwd", ""))
            continue
        if rec.get("type") != "assistant/message":
            continue
        data = rec.get("data") or {}
        usage = data.get("usage") or {}
        if not usage:
            continue
        out["steps"] += 1
        out["raw_input_tokens"] += int(usage.get("inputTokens") or 0)
        out["cache_read_tokens"] += int(usage.get("cacheReadTokens") or 0)
        out["output_tokens"] += int(usage.get("outputTokens") or 0)
        if not out["model"]:
            src = (data.get("message") or {}).get("source") or {}
            out["model"] = str(src.get("model") or "")
    out["input_tokens"] = out["raw_input_tokens"] + out["cache_read_tokens"]
    return out


def discover_transcripts(twin: Path, extras: List[Path]) -> List[Dict[str, str]]:
    """All reachable transcripts: live/persisted twin paths + snapshot copies in extras.

    Snapshot files are named <phase-label>.<something>.zstd (flat); the twin layout is
    phases/<label>-<rand>/home/sessions/<cwd-slug>/<session-id>/session.v4.jsonl.zstd.
    Duplicates (same transcript content seen under several paths, e.g. a snapshot copy of a
    still-resident twin file) are collapsed by sha256; the twin path wins as the source name.
    """
    found: List[Dict[str, str]] = []
    pat = str(twin / "var" / "harness" / "dsh" / "phases" / "*" / "home" / "sessions"
              / "*" / "session-*" / TRANSCRIPT)
    for p in sorted(glob.glob(pat)):
        # .../phases/<label>-<rand>/home/sessions/<cwd-slug>/<session-id>/<TRANSCRIPT>
        label = Path(p).parts[-6]                  # the <label>-<rand> dir name
        found.append({"path": p, "phase_dir": label, "origin": str(twin)})
    for d in extras:
        for p in sorted(glob.glob(str(d / "**" / TRANSCRIPT), recursive=True) +
                        sorted(glob.glob(str(d / "*.zstd")))):
            found.append({"path": p, "phase_dir": Path(p).name.split(".session")[0],
                          "origin": str(d)})
    seen: Dict[str, Dict[str, str]] = {}
    for t in found:
        try:
            digest = _sha256(t["path"])
        except OSError:
            continue
        prev = seen.get(digest)
        if prev is None:
            seen[digest] = t
        elif prev["origin"] != str(twin):          # prefer the twin-resident copy
            seen[digest] = t
    return list(seen.values())


def _sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_dirs_for_project(twin: Path, repo: Path) -> List[Dict[str, Any]]:
    """konstant run dirs whose record.json registers `repo` as the project."""
    runs: List[Dict[str, Any]] = []
    for rec_path in sorted(glob.glob(str(twin / "var" / "runs" / "*" / "record.json"))):
        try:
            with open(rec_path, encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if str(rec.get("project", "")) != str(repo):
            continue
        run_dir = Path(rec_path).parent
        n_phases = len(glob.glob(str(run_dir / "phases" / "*.json")))
        runs.append({"run_dir": str(run_dir), "phases_executed": n_phases})
    return runs


def backfill(ep_root: Path, twin: Path, instances: Optional[List[str]],
             extras: List[Path]) -> List[Dict[str, Any]]:
    if instances:
        wanted = list(instances)
    else:
        wanted = [d.name for d in sorted(ep_root.iterdir())
                  if d.is_dir() and not d.name.startswith((".", "locks"))]
    transcripts = discover_transcripts(twin, extras)
    for t in transcripts:
        t["cwd"] = session_cwd(t["path"])
    rows: List[Dict[str, Any]] = []
    for inst in wanted:
        repo = ep_root / inst / "repo"
        repo_s = str(repo)
        mine = [t for t in transcripts if t["cwd"] == repo_s]
        sums = []
        for t in mine:
            s = sum_session_usage(t["path"])
            s["phase"] = t["phase_dir"]
            s["source"] = t["path"]
            sums.append(s)
        runs = run_dirs_for_project(twin, repo)
        n_exec = sum(r["phases_executed"] for r in runs)
        in_tok = sum(s["input_tokens"] for s in sums)
        out_tok = sum(s["output_tokens"] for s in sums)
        phases = sorted({s["phase"] for s in sums})
        rows.append({
            "instance_id": inst,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total": in_tok + out_tok,
            "model": next((s["model"] for s in sums if s["model"]), ""),
            "steps": sum(s["steps"] for s in sums),
            "phases_with_data": len(phases),
            "phases_executed": n_exec,
            "runs": [r["run_dir"] for r in runs],
            "complete": bool(n_exec) and len(phases) >= n_exec,
            "phases_found": phases,
            "source": ({"files": [s["source"] for s in sums],
                        "field": "assistant/message.usage{inputTokens+cacheReadTokens,"
                                 "outputTokens} summed per step in session.v4.jsonl.zstd"}
                       if sums else {"files": [], "field": "no transcript found"}),
        })
    return rows


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ep-root", required=True, type=lambda p: Path(p).resolve(),
                    help="ep-root dir holding one instance per subdir "
                         "(e.g. results/konstant_on/flash)")
    ap.add_argument("--twin", type=lambda p: Path(p).expanduser().resolve(), default=None,
                    help="konstant twin workspace for this arm "
                         "(default ~/bench-pro-konstant/<ep-root name>)")
    ap.add_argument("--sessions-extra", action="append", default=[],
                    type=lambda p: Path(p).expanduser().resolve(),
                    help="extra dir to scan for snapshot copies of transcripts "
                         "(repeatable); read-only")
    ap.add_argument("instances", nargs="*", help="restrict to these instance ids")
    ap.add_argument("--json", type=Path, default=None, help="write JSONL rows here")
    args = ap.parse_args(argv)
    twin = args.twin or (Path.home() / "bench-pro-konstant" / args.ep_root.name).resolve()
    rows = backfill(args.ep_root, twin, args.instances or None, args.sessions_extra)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, sort_keys=True) + "\n")
    hdr = f"{'instance':38} {'in':>9} {'out':>8} {'total':>9} {'phases':>8} complete"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['instance_id']:38} {r['input_tokens']:>9} {r['output_tokens']:>8} "
              f"{r['total']:>9} {r['phases_with_data']:>3}/{r['phases_executed']:<4} "
              f"{r['complete']}")
    with_data = [r for r in rows if r["source"]["files"]]
    print(f"\nepisodes: {len(rows)}  with any recovered tokens: {len(with_data)}  "
          f"complete totals: {sum(1 for r in rows if r['complete'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
