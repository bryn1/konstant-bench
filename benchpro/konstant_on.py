"""The FULL-konstant ON arm for ONE SWE-bench Verified episode (MC 12710, spec S1).

Design doc: docs/INTEGRATION-konstant-on.md §2–§4 — follow it, this module is its direct
encoding. One instance = host-side clone @ base_commit registered as a konstant PROJECT
(NOT the docker /testbed), ONE `bin/konstant task run --type code --file-job` (classifier→
gate→phases→DoD→resumes→close→verify, headless dsh per phase), completion by rc
(0 MET / 3 UNMET / 4 BLOCKED), patch = `git add -A && git diff --cached <record.git_base>`
(OUT lives OUTSIDE the project tree via --out), grading = the EXISTING official
benchpro.swebench_episode.grade() (test_patch F2P/P2P in the instance image). This repo
never grades itself. The campaign workspace twin (~/bench-pro-konstant/<model>) keeps fleet
workspaces read-only (spec §2.1). Isolation: the brief/project see ONLY agent-visible
fields (repo, base_commit, problem_statement); test_patch never enters them, and every
episode records a `leak_check` row column (spec §4.3).
"""
from __future__ import annotations

import json
import os
import re
import signal
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .swebench_episode import episode_seed, grade
from .konstant_env import ensure_env
from . import token_proxy
from .swebench_tier import DATASET, LANE_BASE_URL

# TOKEN PROXY (owner 'Token+ time is what i want', 2026-11-26): when the bench
# launches a pool with KONSTANT_PROXY_PORT set, the twin's endpoint (our own
# generated konstant.toml) points at the bench proxy instead of the lane. The
# ARM (konstant/dsh code) is never patched; flip = one marker file + refire.
PROXY_PORT = int(os.environ.get("KONSTANT_PROXY_PORT") or 0)


TOKENS_ROOT = os.environ.get("KONSTANT_TOKENS_ROOT") or str(
    Path(__file__).resolve().parent.parent / "results/konstant_on/_tokens/flash_v020")
# v030 campaigns set KONSTANT_TOKENS_ROOT=.../flash_v030 at launch


def endpoint() -> str:
    return f"http://127.0.0.1:{PROXY_PORT}/v1" if PROXY_PORT else LANE_BASE_URL

TEMPLATE_WS = Path.home() / "konstant-dsh-flash"     # read-only toml/bin-local reference
WS_ROOT = Path.home() / "bench-pro-konstant"         # campaign-owned twins (built here)
BOARD_PORT = 8481                                    # twin board port (spec §2.1)
BOARD_PORT_HAIKU = 8482                              # haiku twin board port
MODEL = "qwen3.8-flash-next"                         # ON arm model: flash on Lane E
MODEL_HAIKU = "claude-haiku-4-5"                     # claude harness model (subscription)
RUN_TIMEOUT_S = 12 * 3600                            # hard per-episode task-run cap — owner ruling 2026-11-22: "8h cap is to restrictive. Do 12h cap"
# measured anchor: one very_hard bench run = 3.4 h wall SPEC §5); 4 h died mid-decision
# on a contended lane (attempt 1 rc=124); uncontended 3-cycle astropy pacing measured
# ~5-7 h at 6 h (2026-11-21 retry: cycle3 close+verify cannot fit 6 h). Lead ruling
# 2026-11-21 ("8h") on the owner ruling "Time is allowed as long as the system can
# show...": 8 h — infra rows stay retryable; a big task can't hang the campaign.
WS_STATE = (".venv", "var", "build", "projects", "memory", ".audits",
            "konstant.toml", "konstant.toml.bak", ".git")   # top-level state dirs only:
# src/konstant/memory IS a package — a name-at-any-depth exclusion broke install.sh (S1)
RC_OUTCOME = {0: "MET", 3: "UNMET", 4: "BLOCKED"}
DONE_MARK = "REPRO_PASSED"                            # legacy v020 probe token (kept for reference)
# v030 improvement 1 (finding: 83% of resolved episodes were UNMET because agents fixed the
# code but missed the finalization step — grep-for-exact-token is too brittle). New DoD uses
# file-existence probe + decoupled instruction: agent marks done immediately after committing
# the fix, independent of whether the local repro runs. Official grading confirms correctness.
BRIEF_VERSION = "v030"


def load_instance(instance_id: str) -> Dict[str, Any]:
    """The dataset row. `test_patch` is read ONLY for the post-hoc leak_check column;
    it must never reach the brief, the clone, or the project (build_brief enforces by
    construction: it consumes problem_statement/repo/base_commit only)."""
    from datasets import load_dataset      # heavy import only when an episode is built
    ds = load_dataset(DATASET, split="test")
    for row in ds:
        if row["instance_id"] == instance_id:
            return dict(row)
    raise KeyError(f"instance {instance_id} not in {DATASET} test split")


def project_slug(instance_id: str) -> str:
    """konstant slugs are [a-z0-9-]: lowercase, '__' -> '-' (spec §2.2)."""
    return re.sub(r"[^a-z0-9-]", "-", instance_id.lower().replace("__", "-"))


_KV_CACHE: Dict[str, str] = {}
_HI_CACHE: Dict[str, str] = {}


def harness_id(ws: Path) -> str:
    """DSH GENERATION THE EPISODE RAN UNDER (lead ruling 2026-11-25, harness-upgrade
    incident): the harness drifted MID-CAMPAIGN (fleet node_modules reinstall
    03:38-04:41Z) and killed episodes that trusted nothing. Rows carry the sha of
    what phases actually exec'd: the twin's dsh shim + the pinned node, from the
    machinery pins the twin validates against. Cached per pass; '' on fault."""
    key = str(ws)
    if key not in _HI_CACHE:
        parts = []
        try:
            m = json.loads((ws / "var" / "machinery.json").read_text(encoding="utf-8"))
            files = m.get("programs", {}).get("dsh", {}).get("files", {})
            for path in sorted(files):
                if path.endswith("/dsh") or "/bin/node" in path or path.endswith("/bin.js"):
                    import hashlib
                    try:
                        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:10]
                    except OSError:
                        digest = "MISSING"
                    parts.append(f"{Path(path).name}:{digest}")
        except Exception:
            parts = []
        _HI_CACHE[key] = ",".join(parts)
    return _HI_CACHE[key]


def konstant_version(ws: Path) -> str:
    """VERSION THE EPISODE ACTUALLY RAN ON, read from the twin venv's import (not
    dist-info, not this process): the 0.2.2 contamination incident (2026-11-25) proved
    a running campaign cannot trust its start-time knowledge — get.sh latest re-raced
    site-packages under it. Cached per pass. '' on fault (row carries the gap)."""
    key = str(ws)
    if key not in _KV_CACHE:
        try:
            r = subprocess.run([str(ws / ".venv" / "bin" / "python"), "-c",
                                "import konstant; print(konstant.__version__)"],
                               capture_output=True, encoding="utf-8",
                               errors="replace", timeout=30)
            _KV_CACHE[key] = r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            _KV_CACHE[key] = ""
    return _KV_CACHE[key]


def _konstant(ws: Path, *args: str, stdin: Optional[str] = None,
              timeout_s: int = 180) -> subprocess.CompletedProcess:
    env = {**os.environ, "PATH": f"{ws}/bin-local:{os.environ.get('PATH', '')}"}
    return subprocess.run([str(ws / "bin" / "konstant"), *args], cwd=str(ws), env=env,
                          input=stdin, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout_s)


def ws_for(model: str = MODEL) -> Path:
    ov = os.environ.get("KONSTANT_WS")          # explicit twin override (e.g. the
    if ov:                                       # 0.2.0 re-run's flash_v020 twin —
        return Path(ov).expanduser()             # same model, different release dir)
    if model == MODEL:
        return WS_ROOT / "flash"
    if model == MODEL_HAIKU:
        return WS_ROOT / "haiku"
    return WS_ROOT / model


def ensure_workspace(model: str = MODEL, ep_root: Optional[Path] = None) -> Path:
    """The campaign twin of the fleet workspace (spec §2.1): same release (folder copy of
    the read-only fleet template minus state), own board port, SAME endpoint toml, stock
    bin-local PATH-prepend. Built once (idempotent via .built marker)."""
    ws = ws_for(model)
    if not (ws / ".built").exists():
        ws.parent.mkdir(parents=True, exist_ok=True)

        def ignore(dir_path: str, names: list) -> set:
            skip = {n for n in names if n == "__pycache__" or n.endswith(".pyc")}
            if Path(dir_path) == TEMPLATE_WS:
                skip |= {n for n in names if n in WS_STATE}
            return skip
        shutil.copytree(TEMPLATE_WS, ws, ignore=ignore)
        r = subprocess.run(["./install.sh", "--port", str(BOARD_PORT),
                            "--confinement", "closed", "--yes"],
                           cwd=str(ws), capture_output=True, encoding="utf-8", errors="replace", timeout=1800)
        if r.returncode != 0:
            raise RuntimeError(f"install.sh rc={r.returncode}: {r.stderr[-600:]}")
        roots = [str(ws), str(ep_root)] if ep_root else [str(ws)]
        port = BOARD_PORT_HAIKU if model == MODEL_HAIKU else BOARD_PORT
        if model == MODEL_HAIKU:
            toml_text = (
                f'[board]\nport = {port}\n\n'
                f'[harness]\nname = "claude"\nmodel = "{model}"\n\n'
                '[permissions]\nallow = ["Bash(pytest *)", "Bash(python -m pytest *)", '
                '"Bash(python3 -m pytest *)"]\n\n[confinement]\nprofile = "closed"\n\n'
                f'[verify]\npath_roots = {json.dumps(roots)}\n')
        else:
            toml_text = (
                f'[board]\nport = {port}\n\n[harness]\nname = "dsh"\n'
                f'model = "{model}"\n\n[harness.endpoint]\nbase_url = "{endpoint()}"\n\n'
                '[permissions]\nallow = ["Bash(pytest *)", "Bash(python -m pytest *)", '
                '"Bash(python3 -m pytest *)"]\n\n[confinement]\nprofile = "closed"\n\n'
                f'[verify]\npath_roots = {json.dumps(roots)}\n')
        (ws / "konstant.toml").write_text(toml_text, encoding="utf-8")
        sync = _konstant(ws, "agents", "sync")   # surfaces must match the toml or doctor FAILs
        if sync.returncode != 0:
            raise RuntimeError(f"agents sync rc={sync.returncode}: {sync.stderr[-400:]}")
        (ws / ".built").touch()
    _konstant(ws, "board", "start", timeout_s=120)   # idempotent (spec §2.2)
    return ws


def build_brief(instance: Dict[str, Any], out: Path, env_dir: Optional[Path] = None,
               prior_empty_patch: bool = False) -> str:
    """The task text = the filed brief (--file-job). ONLY agent-visible fields; a
    poisoned test_patch present in `instance` must not leak (test-proved negative leg).

    v030: file-existence probe replaces grep-for-exact-token (finding: 83% of resolved
    episodes were UNMET because agents committed a correct fix but missed the finalization
    step — the token gate was orthogonal to actual success). Agent marks done immediately
    after committing, independent of local repro outcome. Official grading is authoritative.
    prior_empty_patch=True adds a hint (finding 3: empty-patch retry guidance)."""
    # v030: simple file-existence probe — the DoD passes as soon as done.txt exists,
    # no specific content required. Agent creates it right after committing the fix.
    probe = f"PROBE: ls -ld {out}/done.txt => done.txt$"
    envline = (f"\nEnvironment (fair, pre-built): the repo is installed EDITABLE in the "
               f"venv at {env_dir} ({env_dir}/bin/python has the package importable and "
               f"pytest installed). Run repro scripts and repo tests with that "
               f"interpreter (e.g. {env_dir}/bin/python -m pytest tests/... or the "
               f"project's own runner); never pip-install elsewhere.\n"
               if env_dir else "\n")
    # v030: hint injected when prior attempt produced no code diff (finding 3: empty-patch
    # epidemic — 390 infra rows from runs that cycled without committing any change).
    hint_line = (
        "\n⚠ PRIOR ATTEMPT NOTE: a previous run produced no source changes (empty git diff). "
        "This attempt must edit at least one production source file and commit it before "
        "creating done.txt. If you are unsure which file to change, re-read the problem "
        "statement and trace the failing code path first.\n"
        if prior_empty_patch else ""
    )
    return (
        f"[type:code] Fix the bug described below in this repository (project root = the "
        f"repo checkout at {instance['repo']}, already at its base commit).\n\n"
        f"{instance['problem_statement'].strip()}\n\n"
        f"{hint_line}"
        "Constraints (not acceptance): fix the SOURCE of this repository only; do not "
        "edit existing test files, build or CI configuration; write your repro "
        f"script and ALL scratch ONLY under OUT ({out}).\n"
        f"{envline}\n"
        "DoD:\n"
        "- [ ] The root cause is fixed in the repository source (at least one production "
        "file edited and committed).\n"
        "- [ ] Mark completion: once your fix is committed, run "
        f"`echo done > {out}/done.txt`. Do this as soon as the fix is in place — "
        "you do not need the local repro to pass (the official evaluation harness "
        "verifies correctness independently).\n"
        f"{probe}\n")


def clone_repo(instance: Dict[str, Any], ep_dir: Path) -> Path:
    """Host-side clone at base_commit: shallow fetch of the pinned SHA (fallback: full
    clone), repo-local identity so konstant phases can commit (disposable clone).
    Resume path (S3): a KEPT clone (HEAD==base, prior killed episode) is hard-reset —
    an interrupted episode's uncommitted/staged edits must not ride into the next run's
    patch (extract_patch does `git add -A`)."""
    repo = ep_dir / "repo"
    sha = instance["base_commit"]
    if not (repo / ".git").exists() or _git_out(repo, "rev-parse", "HEAD") != sha:
        if repo.exists():
            shutil.rmtree(repo)
        repo.mkdir(parents=True)
        url = f"https://github.com/{instance['repo']}.git"
        _git(repo, "init", "-q"), _git(repo, "remote", "add", "origin", url)
        if _git(repo, "fetch", "-q", "--depth", "1", "origin", sha):
            shutil.rmtree(repo); repo.mkdir(parents=True)          # fallback: full clone
            _git(repo, "init", "-q"), _git(repo, "remote", "add", "origin", url)
            _git(repo, "fetch", "-q", "origin")
        _git(repo, "checkout", "-q", "FETCH_HEAD")
        _git(repo, "config", "user.name", "konstant-on (12710)")
        _git(repo, "config", "user.email", "konstant-on@agent-town.local")
    else:                                   # kept clone = resume: force a pristine base
        _git(repo, "reset", "--hard", "HEAD"), _git(repo, "clean", "-fd")
    _sync_submodules(repo)
    if _git_out(repo, "rev-parse", "HEAD") != sha:
        raise RuntimeError(f"clone HEAD != base_commit for {instance['instance_id']}")
    return repo


def _sync_submodules(repo: Path) -> None:
    """Era-HERMETIC submodule materialization (astropy-7166 class — present since the
    0.1.0 pass: astropy<4.0 setup.py imports astropy_helpers, a git SUBMODULE; a clone
    without it dies ModuleNotFoundError at first env build). `git submodule update
    --init` checks out the gitlink SHA RECORDED AT THE BASE COMMIT — deterministic,
    era-faithful, no version guessing. Also runs on the resume path: clean -fd had
    just wiped the submodule worktrees."""
    if _git_out(repo, "config", "--file", ".gitmodules", "--list"):
        _git(repo, "submodule", "update", "--init", "--recursive")


def _git(repo: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=3600).returncode


def _git_out(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                       encoding="utf-8", errors="replace", timeout=600)
    return p.stdout.strip()


def find_run_dir(ws: Path, since: float, project: Optional[str] = None) -> Path:
    """The run dir created by this task run (newest after `since`). Dir names carry the
    JOB-TITLE slug — every ON brief shares one opening, so under the parallel campaign
    ALL K episodes get identical dir names; selection must match record.json's
    `project` (the per-instance clone path, unique), never the name. Unreadable records
    (a sibling live run mid-write) are skipped, not fatal. Unfiltered default keeps S1
    behaviour for the smoke path (S1: 2026-11-20 pre-campaign, dirs were serial)."""
    cands = [d for d in (ws / "var" / "runs").glob("*") if d.stat().st_mtime >= since]
    if project is not None:
        want = str(Path(project).resolve())
        keep = []
        for d in cands:
            try:
                p = json.loads((d / "record.json").read_text(encoding="utf-8")).get("project")
            except (OSError, ValueError):        # JSONDecodeError = half-written record
                continue
            if p and str(Path(p).resolve()) == want:
                keep.append(d)
        cands = keep
    if not cands:
        raise RuntimeError("konstant wrote no run dir")
    return max(cands, key=lambda d: d.name)


CURRENT_RUN: Dict[str, int] = {}   # {"pgid": task-run's pgid} while run_task is in flight


def run_task(ws: Path, slug: str, brief: str, out: Path,
             timeout_s: int = RUN_TIMEOUT_S,
             err_log: Optional[Path] = None) -> Dict[str, Any]:
    """ONE full `task run` (its own process group so a timeout kills the phase tree).

    err_log (lead-authorized 2026-11-23): when given, the child's STDERR streams
    live to that file (append) instead of a memory-only pipe — a claim-then-die
    pool kill used to lose the child's dying words with it (agent-22 reconstructed
    a whole batch from the board DB; dsh rmtree's per-phase homes)."""
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PATH": f"{ws}/bin-local:{os.environ.get('PATH', '')}"}
    argv = [str(ws / "bin" / "konstant"), "task", "run", "--project", slug,
            "--type", "code", "--out", str(out), "--file-job", "-"]
    errf = open(err_log, "ab") if err_log else None
    try:
        p = subprocess.Popen(argv, cwd=str(ws), env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE,
                             stderr=errf if errf else subprocess.PIPE,
                             encoding="utf-8", errors="replace", start_new_session=True)
    finally:
        if errf:
            errf.close()      # child holds its own dup
    CURRENT_RUN["pgid"] = os.getpgid(p.pid)
    timed_out = False
    try:
        stdout, stderr = p.communicate(input=brief, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        stdout, stderr = p.communicate()
    finally:
        CURRENT_RUN.pop("pgid", None)
    if stderr is None and err_log and err_log.exists():
        stderr = err_log.read_text(encoding="utf-8", errors="replace")
    return {"rc": 124 if timed_out else p.returncode, "timed_out": timed_out,
            "stdout": (stdout or "")[-8000:], "stderr": (stderr or "")[-4000:]}


def test_files(test_patch: str) -> List[str]:
    return re.findall(r"(?m)^diff --git a/(\S+) b/", test_patch or "")


def leak_check(instance: Dict[str, Any], patch_text: str, out: Path) -> str:
    """Spec §4.3: grep the repo diff + the run OUT for test_patch FILENAMES -> zero
    hits expected; any hit means held-out tests entered the ON episode (report, never
    silently drop)."""
    hits = [f for f in test_files(instance.get("test_patch", "")) if f in patch_text]
    if out.exists():
        names = {p.name for p in out.glob("*") if p.is_file()}   # top-level only (konstant L5-F2b/L5-L2:
        # verifier-private OUT/verify-<stem>/ + OUT/.tmp* hold repo-state copies whose basenames false-HIT)
        hits += [f for f in test_files(instance.get("test_patch", ""))
                 if Path(f).name in names]
    return "ok" if not hits else "HIT:" + ",".join(sorted(set(hits)))


def extract_patch(repo: Path, git_base: str) -> Dict[str, str]:
    """`git add -A && git diff --cached <git_base>` (spec §3) + provenance head. venv
    dirs are excluded defensively: a phase may build an editable-install env in-tree.
    S3 fixes (both proven live on astropy__astropy-14365): the `_kout` exclusion must
    use the long :(exclude) form (git 2.34: 'Unimplemented pathspec magic _' on
    `:!_kout` — fatal), and the diff rc MUST be checked — swallowing that fatal handed
    back an empty stdout = a silent fake zero (a real 4-commit fix discarded as
    'empty_patch', row wall 21607.9s). Fail loud: a fatal diff is a setup_fault."""
    _git(repo, "add", "-A")
    p = subprocess.run(["git", "-C", str(repo), "diff", "--cached", git_base, "--",
                        ".", ":(exclude).audits", ":(exclude)*.tmp*",
                        ":(exclude).venv", ":(exclude).venv*", ":(exclude)_kout",
                        ":(exclude)*.egg-info", ":(exclude)*__pycache__*",
                        ":(exclude).pytest_cache"],
                       capture_output=True, encoding="utf-8", errors="replace", timeout=1200)
    if p.returncode != 0:
        raise RuntimeError(f"diff --cached rc={p.returncode}: {(p.stderr or '')[-300:]}")
    return {"patch": p.stdout, "konstant_commit": _git_out(repo, "rev-parse", "HEAD")}


def preds_doc(instance_id: str, patch: str, model: str = MODEL) -> Dict[str, Any]:
    """preds.json document for the OFFICIAL run_evaluation. swebench 5.0.2
    (utils.get_predictions_from_file) accepts dict-of-dicts only by taking its VALUES,
    then REQUIRES `instance_id` INSIDE each value — the spec-§4 shape without it died
    with ValueError 'Each prediction must contain instance_id' -> grade-wiring fault
    no_grade_report_rc=1 (proven live 2026-11-20 on astropy__astropy-14365: run_eval
    crashed at parse, no report.json). run_evaluation ALSO reads
    prediction['model_name_or_path'] (KeyError crash proven on flask-5014 2026-11-21:
    S1's misnamed 'model_name_or_repo' key — the first ValueError masked this one)."""
    return {instance_id: {"instance_id": instance_id, "model_patch": patch,
                          "model_name_or_path": f"konstant-on/{model}"}}


def dir_bytes(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def cleanup_episode(ep_dir: Path, keep: tuple = ("model.patch", "record.json",
                                        "task_run.stderr.log")) -> int:
    """P0 disk law (lead ruling MC 12710, 2026-11-21): once an attempt lands its row,
    reclaim the episode's bulk (repo checkout incl. build artifacts, era venv, _kout) —
    2-3 GB/episode, 48 episodes cannot fit the week otherwise. Provenance kept: the
    ledger row (outside ep_dir) + model.patch + record.json. Idempotent; returns bytes
    reclaimed. A retry after an infra row legitimately re-clones/rebuilds (era
    constraints + stamp make that deterministic)."""
    if not ep_dir.exists():
        return 0
    doomed = 0
    for sub in ("repo", "env", "_kout", "kout"):   # S1-era name too
        d = ep_dir / sub
        if d.exists():
            doomed += dir_bytes(d)
            shutil.rmtree(d, ignore_errors=True)
    for p in ep_dir.iterdir():
        if p.is_file() and p.name not in keep:
            try:
                doomed += p.stat().st_size
                p.unlink()
            except OSError:
                pass
    return doomed


def run_instance(instance_id: str, ep_root: Path, model: str = MODEL,
                 timeout_s: int = RUN_TIMEOUT_S) -> Dict[str, Any]:
    """One ON episode end-to-end -> exactly one row (OFF row schema + konstant columns).
    Never raises: every fault lands as status=infra_error, never a fake capability zero."""
    ep_root.mkdir(parents=True, exist_ok=True)
    row: Dict[str, Any] = {
        "instance_id": instance_id, "arm": "konstant-on", "seed": episode_seed(instance_id, 0),
        "repeat": 0, "resolved": False, "f2p_pass": 0, "f2p_total": 0, "p2p_pass": 0,
        "p2p_total": 0, "steps": 0, "input_tokens": 0, "output_tokens": 0, "tool_calls": 0,
        "wall_clock_s": 0.0, "exit_code": -1, "harness": "konstant", "konstant": True,
        "status": "infra_error", "note": "", "dataset": DATASET,
        "model": model if model == MODEL_HAIKU else f"openai/{model}",
        "base_url": "" if model == MODEL_HAIKU else endpoint(),
        "konstant_outcome": "", "verify_verdict": "", "leak_check": "", "git_base": "",
        "konstant_commit": "", "konstant_version": "", "dsh_harness": "",
        "brief_version": BRIEF_VERSION,
    }
    t0 = time.time()
    try:
        inst = load_instance(instance_id)
        ep_dir = ep_root / instance_id
        repo = clone_repo(inst, ep_dir)
        # OUT lives INSIDE the project root (`_kout`), contradicting spec §2.2's absolute
        # recommendation: the dsh harness's own sandbox (workspace-write under a closed
        # profile) mounts everything outside the session cwd read-only — VERIFIED 2026-11-20:
        # an external --out broke every phase's judge pin (OSError EROFS 30) and cycled the
        # DoD to cycle 2 while the phases mirrored OUT into <project>/.audits anyway. Patch
        # purity is kept the same way spec §3 keeps it for .audits: diff-pathspec exclusion.
        out = repo / "_kout"
        ws = ensure_workspace(model, ep_root)
        # captured AT EPISODE START (lead ruling, 0.2.2 incident): every row self-
        # discloses the engine version its phases ran under — drift can no longer hide.
        row["konstant_version"] = konstant_version(ws)
        row["dsh_harness"] = harness_id(ws)
        # env parity (lead ruling 2026-11-21): repo installed editable + pytest in a
        # per-episode venv BEFORE the pipeline starts — konstant's verifier/probes must
        # be able to run the suite (handicap proven: ModuleNotFoundError: flask, cycles
        # 2-4 burned to a false UNMET). Failure raises -> loud setup_fault infra row.
        env_dir = ensure_env(repo, inst, ep_dir / "env")
        if (env_dir / ".emulates_py36_codetype").exists():   # disclosure stamp
            row["note"] += "; py36_codetype_emulation(env-venv)"
        # resume hygiene (S3): a killed prior episode's OUT scratch (done.txt with the
        # PROBE token, stale repros) must not exist for the verifier or the leak_check.
        shutil.rmtree(out, ignore_errors=True)
        slug = project_slug(instance_id)
        add = _konstant(ws, "project", "add", slug, "--path", str(repo))
        if add.returncode != 0 and "already exists" not in (add.stdout + add.stderr):
            raise RuntimeError(f"project add rc={add.returncode}: "
                               f"{(add.stderr or add.stdout)[-400:]}")
        since = time.time()
        # v030 finding 3: detect prior empty-patch run to inject hint into brief.
        # An empty_patch_count.txt in ep_dir is written by the patch-extraction step
        # below when the diff is empty; the NEXT run reads it and adds the hint.
        _empty_count_file = ep_dir / "empty_patch_count.txt"
        _prior_empty = (int(_empty_count_file.read_text(encoding="utf-8").strip())
                        if _empty_count_file.exists() else 0)
        # token+time (owner ruling 2026-11-26): with the proxy live, the episode
        # window brackets proxy-side totals; the lane /metrics delta is the
        # upper-bound sanity check (shared lane = includes seat traffic; bound,
        # never source of record).
        _win0 = token_proxy.lane_window() if PROXY_PORT else None
        # err_log at EP level, NOT out.parent: OUT is repo/_kout (confinement law),
        # so out.parent == the REPO — a file there rides `git add -A` into
        # model.patch (live: v020 patches carried task_run.stderr.log; disclosed,
        # all such rows infra anyway). ep_dir is outside the project root.
        res = run_task(ws, slug, build_brief(inst, out, env_dir,
                                            prior_empty_patch=_prior_empty > 0),
                       out, timeout_s, err_log=ep_dir / "task_run.stderr.log")
        if PROXY_PORT:
            t_end = time.time()
            tot = token_proxy.episode_totals(TOKENS_ROOT, instance_id, since, t_end) if TOKENS_ROOT else {}
            row["input_tokens"] = tot.get("prompt", 0)
            row["output_tokens"] = tot.get("completion", 0)
            row["total_tokens"] = tot.get("total", 0)
            row["tokens_source"] = "proxy"
            if tot.get("unattributed"):
                row["note"] += f"; tokens_unattributed_window={tot['unattributed']}"  # FLAG
            _win1 = token_proxy.lane_window()
            if _win0 and _win1:
                row["lane_window_bound"] = {"prompt": int(_win1[0] - _win0[0]),
                                            "completion": int(_win1[1] - _win0[1])}
        row["exit_code"] = res["rc"]
        row["konstant_outcome"] = RC_OUTCOME.get(res["rc"], "INFRA")
        (ep_dir / "task_run.log").write_text(
            f"rc={res['rc']}\nstdout tail:\n{res['stdout']}\nstderr tail:\n{res['stderr']}\n",
            encoding="utf-8")
        git_base = inst["base_commit"]
        try:                                        # the run record pins git_base (spec §3)
            rec = json.loads((find_run_dir(ws, since, str(repo)) / "record.json").read_text())
            git_base = rec.get("git_base") or git_base
            vtxt = str(rec.get("verify") or "")
            row["verify_verdict"] = ("PASS" if "PASS" in vtxt or "pass" in vtxt else
                                     "FAIL" if "FAIL" in vtxt else "")
        except Exception as exc:                    # record lost = provenance gap, not fatal
            row["note"] = f"no_record: {type(exc).__name__}"
        row["git_base"] = git_base
        diff = extract_patch(repo, git_base)
        row["konstant_commit"] = diff["konstant_commit"]
        ep_dir.mkdir(parents=True, exist_ok=True)
        (ep_dir / "model.patch").write_text(diff["patch"], encoding="utf-8")
        # v030 finding 3: track empty-patch runs so the NEXT retry gets the hint.
        # Written here (outside the cleanup path) so it survives cleanup_episode.
        if not diff["patch"].strip():
            _empty_count_file.write_text(str(_prior_empty + 1), encoding="utf-8")
        (ep_dir / "preds.json").write_text(json.dumps(preds_doc(instance_id, diff["patch"],
                                                                 model)),
                                           encoding="utf-8")
        row["leak_check"] = leak_check(inst, diff["patch"], out)
        graded = grade(ep_dir, instance_id)
        row.update({k: graded[k] for k in ("resolved", "f2p_pass", "f2p_total",
                                           "p2p_pass", "p2p_total")})
        infra = row["konstant_outcome"] == "INFRA" or graded["infra_failure"]
        row["status"] = "infra_error" if infra else "ok"
        row["note"] = "; ".join(x for x in (
            row["note"], "" if not infra else graded.get("note", ""),
            "" if (PROXY_PORT and row.get("total_tokens")) else "tokens_unmeasured_s1") if x)
    except Exception as exc:                        # infra faults are rows, not tracebacks
        row["note"] = (row["note"] + f"; setup_fault: {type(exc).__name__}: "
                       f"{str(exc)[:300]}")[-600:]
    row["wall_clock_s"] = round(time.time() - t0, 1)
    return row
