# reason: GPU-GATING + per-model runtime config + sequencing for the 3090; the campaign
# LOOP itself stays konstant_campaign.main() (reused, not copied). Splitting further
# would split one concern.
"""SEQUENTIAL konstant-ON sweep on the single 3090 (MC 12710): qwen3.8-27b -> mellum2.1-12b ->
ornith-1.5-35b-a3b (clean re-run LAST, lead ruling 2026-11-23) on vm100 :8090, ONE model at a
time, never perturbing the live flash campaign (Lane E). Rationale ledger = the MC 12710
commits; this docstring is the short contract.
ZERO-EDIT REUSE: config is set RUNTIME in THIS process (call-time globals) + thin wrappers
for def-time-bound defaults (run_instance/ensure_workspace/subset_ids — the silent flash-
twin trap; wrappers bind OUR model/ep-root/plan). k = min(requested, live llama-server
slots); subset = SAME SEED-12710 first-N x n=1; per-model 36 h budget.
Gates per model, in order: ornith VANILLA done (pid dead AND rows landed) -> OWNER BINDING
konstant-VERSION gate (read off real dist-info/pyproject) -> gpu_ready marker (ornith) ->
SERVE-CHECK: one real /chat/completions whose echo must be in the intended profile's
ACCEPTED set (id + GGUF path from vm100's read-only llama-swap config; wrong/default model
= fake-proof reject); 429/5xx = ALIVE+BUSY (backoff-retry; busy is NOT not-served); true
not-served = refused/404/no-choices -> chain STOP; OWN live episode = proof-of-service ->
probes skipped; twin BOARD READY-GATE (authenticated project-list) gates every episode.
llama-swap is NEVER reconfigured/restarted. Own ep_roots/ledgers, chain pidfile, twin boards
8491-93. Re-fire = same command, flock-safe `3<&-` (flash fd-leak); the launcher NEVER
over-books a busy GPU (adopt-or-wait).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

from . import gpu3090_tokens, konstant_campaign, konstant_env, konstant_on

# token-leg state (gpu3090_tokens wiring, MC12710 2026-11-26): on/root set per leg
# by run_model's CANARY GATE; the run_instance wrapper reads it every episode.
_TOKEN_LEG: dict = {"root": None, "on": False}
from .konstant_campaign import terminal_ids

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "results/konstant_on"
BASE_URL = "http://192.168.5.230:8090/v1"          # vm100 llama-swap (single 3090)
ORNITH, QWEN27, MELLUM = "ornith-1.5-35b-a3b", "qwen3.8-27b", "mellum2.1-12b"  # :8090 profile ids
MODELS = [QWEN27, MELLUM, ORNITH]   # LEAD RULING 2026-11-23: clean ornith re-run LAST (post .chain_done)
BOARD_PORTS = {ORNITH: 8491, QWEN27: 8492, MELLUM: 8493}   # twin boards; 8481/8482 = flash
N_DEFAULT, K_DEFAULT, BUDGET_H_DEFAULT = 20, 2, 36.0
# Per-episode caps. OWNER ruling 2026-11-22 (verbatim: "8h cap is to restrictive. Do 12h
# cap"): ornith 8h->12h, READ AS A FLOOR NOT A TRIM — 27b (18h)/mellum (14h) were sized
# ABOVE it (slower decode; flash's 8h cap-ed 2 resolved=True rows — slow models need MORE
# time). Anchors: ornith 135.6 t/s ~ flash-class; flash konstant median 1.71h + tail;
# 27b/mellum lead's 2-3x band, t/s MEASURED per handoff. Caps pin HERE explicitly.
CAP_H = {ORNITH: 12.0, QWEN27: 18.0, MELLUM: 14.0}
GATE_PREFER_DEFAULT = "flask,astropy"              # green-asap gate scan (lead 2026-11-21)
READY_MARKER = RESULTS / "gpu_ready.json"          # agent-21 ornith load-test marker
VANILLA_PID = REPO / "campaign_ornith.pid"         # ornith vanilla baseline (lead-owned)
VANILLA_ROWS = REPO / "results/campaign_ornith/rows.jsonl"
CHAIN_PID = RESULTS / "gpu3090.sequencer.pid"
CHAIN_SHA = RESULTS / "gpu3090.chain.sha"
CHAIN_DONE = RESULTS / ".chain_done"
POLL_S, HEARTBEAT_S = 60, 300
REQUIRED_KONSTANT_VERSION = "0.3.0"
# VERSION SUPERSESSION RECORD (guard SHAPE unchanged: hold-loudly-until-owner-state):
#   BINDING 2026-11-22 (verbatim): "Important that ornith, 27b and mellan run with
#     v.0.2.0 aswell" (mellan = mellum2.1-12b)  — governed the whole 0.2.0 era (rows stamp it).
#   SUPERSEDING 2026-11-29 (owner, verbatim): "Perhaps abitbintimeky, but konstant is as
#     0.3.0 now. Would a change of konstant version be possible for the next batch and
#     onwards?" — pinned source: konstant tag v0.3.0 (tree commit 72d64f6), sdist
#     konstant-0.3.0.tar.gz sha256=fdc3e42348248ee01bbd1515cbe6a841c2240b93ca5fef61bb0851b05f5e68ab
#     built from a clean tag worktree (NEVER HEAD). Cutover at the next natural chain
#     boundary; 0.2.0-era rows stay, 0.3.0-era rows start after; era split lives in the
#     per-row stamps, not in a re-labeled ledger. Vanilla arms are konstant-free (no split).

# pristine originals: configure() wraps THESE, never an already-installed wrapper.
_RUN_INSTANCE = konstant_on.run_instance
_ENSURE_WS = konstant_on.ensure_workspace
_SUBSET_IDS = konstant_campaign.subset_ids


def log(msg: str) -> None:
    print(f"[gpu3090-chain] {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}",
          flush=True)


def ep_root_of(model: str) -> Path:
    return RESULTS / model


def planned_ids(ep_root: Path, n: int) -> List[str]:
    """First N of the deterministic SEED-12710 subset cache (same file the campaign uses).

    LEAD RULING 2026-11-27 (n=100 scope): the legacy shared carrier is FROZEN as the
    old-50 comparability anchor — a consumer switches carriers by EXPLICIT PATH
    (G3090_SUBSET_FILE env, set in this chain's cron launch line), never by mutating
    the shared file mid-life. A named-but-missing carrier is LOUD (fail fast): a
    silent fallback to legacy would be the half-generation class we already fought."""
    f = os.environ.get("G3090_SUBSET_FILE", "").strip()
    if f:
        p = Path(f)
        if not p.exists():
            raise RuntimeError(f"G3090_SUBSET_FILE names missing carrier {p} — refusing to silently fall back to legacy")
        return p.read_text(encoding="utf-8").split()[:n]
    return _SUBSET_IDS(ep_root)[:n]


def model_done(ep_root: Path, n: int) -> bool:
    """Resume-skip: budget-stopped, or all planned ids terminal (ok rows; infra stays RETRYABLE)."""
    if (ep_root / ".budget_stopped").exists():
        return True
    return set(planned_ids(ep_root, n)) <= terminal_ids(ep_root / "rows.jsonl")


def vanilla_state(min_rows: int) -> Tuple[bool, str]:
    """Baseline done: pid dead (cmdline-VERIFIED) AND >= min_rows rows; dead-but-partial
    HOLDS — a killed baseline corrupts comparability too."""
    alive, pid = False, ""
    try:
        pid = int(VANILLA_PID.read_text().strip())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
        alive = "swebench_campaign" in cmd
    except (OSError, ValueError):
        pass
    rows = sum(1 for l in VANILLA_ROWS.read_text(errors="replace").splitlines()
               if l.strip()) if VANILLA_ROWS.exists() else 0
    if alive:
        return False, f"vanilla ornith pid={pid} ALIVE rows={rows}"
    if rows < min_rows:
        return False, f"vanilla pid dead but rows {rows} < {min_rows} (baseline incomplete — holding)"
    return True, f"ornith vanilla baseline done (rows={rows})"


def wait_gate(what: str, probe, hold: str, ok_note: str = "") -> None:
    """Shared heartbeat hold: probe() -> (done, why); additive + resume-safe (refire re-probes)."""
    last = 0.0
    while True:
        done, why = probe()
        if done:
            log(f"{what} OK: {why}{ok_note}")
            return
        if time.time() - last >= HEARTBEAT_S:
            last = time.time()
            log(f"GATE {what}: {why}{hold}")
        time.sleep(POLL_S)


def marker_state() -> Tuple[bool, str]:
    """agent-21's gpu_ready.json must name ornith, status=ready."""
    try:
        mk = json.loads(READY_MARKER.read_text(encoding="utf-8"))
        return mk.get("model") == ORNITH and mk.get("status") == "ready", f"marker={mk}"
    except (OSError, ValueError) as exc:
        return False, f"marker unreadable ({type(exc).__name__})"


def _chat(model: str, tokens: int, timeout_s: int = 1800):
    """-> (data|None, err, http_code): HTTP faults travel WITH their code (429/5xx = ALIVE+
    BUSY, lead 2026-11-23); transport faults code 0."""
    body = json.dumps({"model": model, "max_tokens": tokens, "temperature": 0,
                       "messages": [{"role": "user",
                                     "content": "ping" if tokens < 16 else "Count: 1, 2, 3,"}]}).encode()
    req = urllib.request.Request(BASE_URL + "/chat/completions", data=body,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return json.loads(r.read().decode(errors="replace")), "", 0
    except urllib.request.HTTPError as exc:
        return None, f"HTTP {exc.code}", exc.code
    except Exception as exc:                        # noqa: BLE001 — refused/DNS/dead: code 0
        return None, f"{type(exc).__name__}: {str(exc)[:200]}", 0


def probe_decode(model: str, tokens: int = 128) -> None:
    """MEASURE t/s at handoff (chain owns the GPU: pure decode). Off-band => revisit caps
    at the NEXT handoff — never kill a live episode."""
    t0 = time.time()
    data, err, _ = _chat(model, tokens)
    if data is None:
        log(f"MEASURED_DECODE {model}: probe failed ({err}) — cap band proceeds unverified")
        return
    ctok = int((data.get("usage") or {}).get("completion_tokens") or 0) or tokens
    log(f"MEASURED_DECODE {model}: ~{ctok / (time.time() - t0):.1f} t/s (cap {CAP_H[model]:.0f} h)")


def dist_versions(venv_root: Path) -> set:
    """What a venv ACTUALLY runs: the dist-info dir IS the truth (`--version` unsupported)."""
    return {m.name[len("konstant-"):-len(".dist-info")] for m in
            (venv_root / ".venv" / "lib").glob("python*/site-packages/konstant-*.dist-info")}


def src_version(ws: Path) -> Optional[str]:
    """UNPACKED-tree version — a fresh twin pip-installs from TEMPLATE TREE code."""
    try:
        import tomllib
        with (ws / "pyproject.toml").open("rb") as f:
            v = str(tomllib.load(f)["project"].get("version") or "")
        return v or re.search(r'__version__[^=]*=\s*["\']([^"\']+)',   # DYNAMIC version -> src attr;
                              (ws / "src" / "konstant" / "__init__.py").read_text()).group(1)  # [^=]*: 0.3.0 annotates (__version__: str =)
    except Exception:
        return None


def _import_probe(ws: Path) -> Tuple[str, str]:
    """TRUTH for the version gate = what the twin venv IMPORTS and WHERE it imports from.
    The 2026-11-24 16:15 get.sh-latest race put 0.2.2 into all twins' site-packages while
    metadata/src stories could each LIE (origin of the rule: 0.2.0-era owner binding;
    current pin + both rulings live in REQUIRED_KONSTANT_VERSION's supersession record). Fresh subprocess
    per poll — a running chain must never trust start-time knowledge (or caches)."""
    try:
        r = subprocess.run([str(ws / ".venv" / "bin" / "python"), "-c",
                            "import konstant; print(konstant.__version__, konstant.__file__)"],
                           capture_output=True, text=True, errors="replace", timeout=60)
        v, _, f = r.stdout.strip().partition(" ")
        return (v, f) if r.returncode == 0 else ("", (r.stderr or "")[-80:])
    except Exception:
        return "", "probe fault"


def version_gate(model: str) -> Tuple[bool, str]:
    ws = konstant_on.ws_for(model)
    if (ws / ".built").exists():                    # built twin: gate the IMPORT + location
        v, f = _import_probe(ws)
        good = v == REQUIRED_KONSTANT_VERSION and f.startswith(str(ws / ".venv" / "lib"))
        return good, (f"twin[{model}] import={v or '?'}@{'site-packages' if good else (f or '?')}"
                      f" (pip={'/'.join(sorted(dist_versions(ws))) or '?'} src={src_version(ws) or '?'})")
    tree, venv = src_version(konstant_on.TEMPLATE_WS), dist_versions(konstant_on.TEMPLATE_WS)
    return (tree == REQUIRED_KONSTANT_VERSION
            and (not venv or venv == {REQUIRED_KONSTANT_VERSION})), (
        f"template-src={tree or '?'} template-venv={'/'.join(sorted(venv)) or '?'}")


_CFG_CMD: dict = {}


def _profile_cmd(model: str) -> str:
    """READ-ONLY ssh read of vm100's live llama-swap config -> the profile's cmd text
    (lead: read, never guess; cached per model). Any fault -> "", fail-CLOSED."""
    if model not in _CFG_CMD:
        cmd = ""
        try:
            import yaml
            p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                                "a3090@192.168.5.230", "cat /etc/llama-swap/vm100.yaml"],
                               capture_output=True, text=True, errors="replace", timeout=30)
            if p.returncode == 0:
                cmd = ((yaml.safe_load(p.stdout).get("models") or {})
                       .get(model) or {}).get("cmd", "")
        except Exception:                           # noqa: BLE001 — fail-closed
            cmd = ""
        _CFG_CMD[model] = cmd
    return _CFG_CMD[model]


def gguf_path(model: str) -> Optional[str]:
    m = re.search(r"-m\s+(\S+\.gguf)", _profile_cmd(model))
    return m.group(1) if m else None


def parallel_n(model: str) -> int:
    """Slots, READ from the live profile cmd (-np/--parallel). k NEVER exceeds this
    (k>slots = self-inflicted 429, the 2026-11-23 stop-loop). Unknown -> 1."""
    m = re.search(r"(?:--parallel|-np)\s+(\d+)", _profile_cmd(model))
    return max(1, int(m.group(1))) if m else 1


def accepted_echoes(model: str) -> set:
    """Accepted echoes: id, "" (some servers omit it), and the GGUF path+basename from the
    live config FOR THIS PROFILE (llama.cpp echoes the file, not the id). A different
    profile's path sits in a DIFFERENT set: wrong model still NOT_SERVED. Fail CLOSED."""
    acc = {"", model}
    path = gguf_path(model)
    if path:
        acc |= {path, Path(path).name}
    return acc


def served_probe(model: str, timeout_s: int = 1800, tries: int = 4, delay: int = 20):
    """Serve-check = one REAL completion. 200+choices: echo in the INTENDED profile's
    accepted set (anti-fake abf1d57). 429/5xx = ALIVE+BUSY (usually MY OWN episode on the
    single slot) -> backoff-retry; exhaustion still SERVED (busy != dead — my own load
    must not stop-loop the chain). TRUE not-served: refused/404/no-choices."""
    for i in range(tries):
        data, err, code = _chat(model, 4, timeout_s)
        if data is not None:
            echo = str(data.get("model", ""))
            if data.get("choices") and echo in accepted_echoes(model):
                return True, f"completion ok (echo={echo or model!r})"
            return False, (f"bad completion: model={echo!r} choices={bool(data.get('choices'))} "
                           f"not in the accepted set for {model}")
        if code == 429 or code >= 500:
            log(f"serve-probe {model}: HTTP {code} = ALIVE+BUSY — backoff {delay}s ({i+1}/{tries})")
            time.sleep(delay)
            delay = min(delay * 2, 240)
            continue
        return False, err
    return True, f"busy (HTTP {code} x{tries}): slot alive, held (own episode) — served"


# per-model runtime config: the zero-edit reuse, THIS process only
def configure(model: str, n: int, budget_h: float) -> None:
    """Assign + wrap; konstant_campaign.main() then runs flash's OWN loop, our config."""
    _m = model                                      # wrapper closure (param shadows below)
    konstant_on.LANE_BASE_URL = BASE_URL            # twin toml [harness.endpoint] + rows
    konstant_on.BOARD_PORT = BOARD_PORTS[model]     # install.sh --port + toml [board]
    konstant_campaign.BUDGET_WALL_S = int(budget_h * 3600)
    konstant_on.RUN_TIMEOUT_S = int(CAP_H[model] * 3600)   # honest log lines (kw is the real cap)

    def run_instance(iid: str, ep_root: Path, **kw):     # worker + gate route through it
        kw.setdefault("model", _m)
        # timeout_s MUST inject: the wrapped default binds RUN_TIMEOUT_S at DEF time (trap = MODEL).
        kw.setdefault("timeout_s", int(CAP_H[model] * 3600))
        # TOKENS (lead ruling 2026-11-26): per-episode proxy health + one restart;
        # if restart fails the leg falls back DIRECT LOUDLY (rows keep flowing,
        # sidecars tell the token truth — a telemetry part must never kill the arm).
        leg = _TOKEN_LEG
        t0 = time.time()
        if leg.get("on") and not gpu3090_tokens.health():
            if not gpu3090_tokens.ensure_proxy(leg["root"], log):
                leg["on"] = False
                konstant_on.PROXY_PORT = 0       # write-time merge OFF: no proxy/0 lie on rows
                konstant_on.TOKENS_ROOT = ""     # after a proxy death — rows keep s1 note,
                gpu3090_tokens.swap_toml(konstant_on.ws_for(_m), False, log)
                log(f"token-proxy DEAD mid-leg [{_m}] — leg falls back DIRECT; "
                    f"remaining rows disclose tokens_source=lane-direct-proxy-dead")
        try:
            return _RUN_INSTANCE(iid, ep_root, **kw)
        finally:
            try:
                if leg.get("root") is not None:
                    rec = gpu3090_tokens.record_episode(leg["root"], iid, ep_root, t0,
                                                        not leg.get("on"))
                    log(f"EPISODE TOKENS [{_m}] {iid}: {rec['tokens_source']} {rec.get('tokens')}")
            except Exception as exc:              # telemetry NEVER breaks a graded episode
                log(f"token sidecar FAILED for {iid}: {type(exc).__name__}: {exc}")

    def ensure_workspace(model: str = "", ep_root: Optional[Path] = None, **kw):
        # PARAM NAMES MUST MATCH THE WRAPPED FN: main() calls ensure_workspace(ep_root=...)
        # by KEYWORD (a renamed param collided — crashed first real launch, bf9c2ad).
        ws = _ENSURE_WS(model or _m, ep_root, **kw)
        board_ready(ws)
        # POST-BUILD LANE SWAP (0.3.0 cutover lesson 2026-11-29): leg-boot swaps BEFORE
        # the first twin exists on a fresh era ("NO lane config found" while the twin
        # was yet to be copytree'd) — a freshly built twin would boot its phases
        # DIRECT. Per-episode idempotent swap covers fresh builds AND drift.
        if _TOKEN_LEG.get("on"):
            try:
                gpu3090_tokens.swap_toml(ws, True, log)
            except Exception as exc:
                log(f"post-build lane swap FAILED [{model or _m}]: {type(exc).__name__}: {exc} "
                    f"— episode proceeds DIRECT (rows disclose lane-direct)")
        # POST-PROVISION VERSION ASSERT (11/24 get.sh-race lesson): every episode re-proves
        # the twin IMPORTS the bound version from site-packages — a get.sh/pip without a
        # pinned version now fails the NEXT episode loudly, mid-pass, not silently graded.
        if (ws / ".built").exists():
            okv, lab = version_gate(model or _m)
            if not okv:
                raise RuntimeError(f"twin version DEFECT (episode refused): {lab}")
        log(f"EPISODE HARNESS [{model or _m}]: {harness_id()}")
        # era-interpreter assert (agent-20 31d62ab lesson): a pruned uv-py3.8 makes
        # era_python() fall back to 3.10 SILENTLY and build 2013-era picks wrong — loud.
        if not Path(konstant_env.PY38).exists():
            raise RuntimeError(f"era interpreter MISSING ({konstant_env.PY38}) — "
                               f"builder would silently fall back to {sys.version_info[:2]}")
        return ws

    def subset_ids(ep_root: Path, shared: Optional[Path] = None):
        # Signature parity with konstant_campaign.subset_ids(ep_root, shared) — main()
        # passes shared POSITIONALLY (line 444, era of --subset-file); a narrower wrapper
        # TypeError'd the fresh 100-carrier launch live 2026-11-29. Carrier precedence:
        # explicit shared arg > G3090_SUBSET_FILE env > legacy cache; a named-but-missing
        # carrier RAISES in every branch (no silent legacy fallback, lead ruling 11-27).
        if shared is not None:
            if not Path(shared).exists():
                raise RuntimeError(f"subset carrier (shared arg) missing: {shared} — refusing silent legacy fallback")
            return Path(shared).read_text(encoding="utf-8").split()[:n]
        return planned_ids(ep_root, n)              # env-carrier switch respected (lead ruling 11-27)

    konstant_on.run_instance = run_instance             # type: ignore[assignment]
    konstant_on.ensure_workspace = ensure_workspace     # type: ignore[assignment]
    konstant_campaign.subset_ids = subset_ids           # type: ignore[assignment]


def run_model(model: str, args: argparse.Namespace) -> int:
    ep = ep_root_of(model)
    configure(model, args.n, args.budget_h)
    # TOKEN LEG CANARY GATE (MC12710 2026-11-26): recycle the proxy for this model's
    # tokens root, prove end-to-end usage attribution on OUR wire (header-case class),
    # then route the twin through it — or run DIRECT, loudly. A proxy defect can never
    # harm the arm: red canary = zero swaps, zero buffering risk.
    root = RESULTS / "_tokens" / model
    try:
        gpu3090_tokens.kill_proxy(log)
        on = gpu3090_tokens.canary(root, log)
        gpu3090_tokens.swap_toml(konstant_on.ws_for(model), on, log)
    except Exception as exc:      # instrument boot must NEVER kill the arm (death-loop law)
        on = False
        log(f"TOKENS [{model}]: instrument boot defect {type(exc).__name__}: {exc} "
            f"— leg runs DIRECT")
        try:
            gpu3090_tokens.swap_toml(konstant_on.ws_for(model), False, log)
        except Exception:
            pass
    if not on:
        log(f"TOKENS [{model}]: canary RED — leg runs DIRECT; every row discloses "
            f"tokens_source=lane-direct-proxy-dead")
    _TOKEN_LEG.update(root=root, on=on)
    # WRITE-TIME MERGE (lead 2026-11-27: "the row is the record the owner audits; a
    # ping that outruns the row is the class we've been hunting"). With the leg GREEN
    # konstant_on.run_instance stamps the episode's proxy totals onto the row itself
    # (input/output/total_tokens + tokens_source=proxy), so a graded row carries its
    # tokens WITHOUT a separate back-merge pass racing the ledger. token_proxy is
    # swapped for the NOMETRIC surface: :8090 carries zero token counters, so the
    # lane_window SANITY BOUND is None (never the fleet lane's :8888 deltas — bogus
    # bound from another host). Canary RED / DIRECT fallback -> PROXY_PORT=0: konstant_on
    # writes no token columns and the row honestly keeps tokens_unmeasured_s1.
    konstant_on.token_proxy = gpu3090_tokens.NOMETRIC            # type: ignore[assignment]
    konstant_on.PROXY_PORT = gpu3090_tokens.PROXY_PORT if on else 0
    konstant_on.TOKENS_ROOT = str(root) if on else ""
    k_eff = min(args.k, parallel_n(model))          # fix B1: never over-book the slots
    log(f"MODEL START {model}: {BASE_URL} ep={ep.relative_to(REPO)} twin={konstant_on.ws_for(model)} "
        f"board={konstant_on.BOARD_PORT} k={k_eff}/{parallel_n(model)}slots (asked {args.k}) first-{args.n} budget={args.budget_h}h cap={CAP_H[model]:.0f}h")
    sys.argv = ["benchpro.konstant_campaign", "--ep-root", str(ep), "--k", str(k_eff),
                "--gate-prefer", args.gate_prefer]
    return konstant_campaign.main()                 # flash's loop, our config


def board_path_ok(ws: Path) -> bool:
    """Every live serve of THIS twin must carry ws/bin-local FIRST in its PATH: konstant
    phases fork from the BOARD's env, and 0.2.0's DSH_HOME guard (G-02/G-05) kills EVERY
    phase at intake without it — flash_v20's 49-instant-death class, lead-verified on
    our :8491 2026-11-23. /proc/<pid>/environ is the truth; port-alive proves nothing."""
    pids = subprocess.run(["pgrep", "-f", f"{ws}/.venv.*board serve"],
                          capture_output=True, text=True, errors="replace").stdout.split()
    for pid in pids:
        try:
            env = Path(f"/proc/{pid}/environ").read_bytes().decode(errors="replace").split("\0")
        except OSError:
            return False
        pth = [e[5:] for e in env if e.startswith("PATH=")]
        if not (pth and pth[0].startswith(str(ws / "bin-local"))):
            return False
    return True


def board_ready(ws: Path, tries: int = 24) -> None:
    """BOARD READY-GATE (MC12710 19:4x): a wiped var/board.db leaves the twin at schema 0;
    `board start` REFUSES schema-0 rc=1 and konstant_on.ensure_workspace IGNORES that rc —
    tasks died minutes later as "board unreachable". Readiness = AUTHENTICATED project-list
    AND board-env PATH identity; a mis-env'd/failed board is KILLED and restarted with
    ws/bin-local first (the only env a healthy board may spawn under), schema faults
    self-heal via conditional board init (healthy tokens never rotate)."""
    b, err = ws / "bin" / "konstant", "no probe"
    env = {**os.environ, "PATH": f"{ws / 'bin-local'}:{os.environ['PATH']}"}
    for _ in range(tries):
        try:
            r = subprocess.run([str(b), "project", "list"], capture_output=True, text=True, errors="replace", timeout=60)
        except OSError as exc:
            raise RuntimeError(f"twin board NEVER READY at {ws}: bin probe failed: {exc}") from exc
        if r.returncode == 0 and board_path_ok(ws):
            return
        err = (r.stderr or r.stdout)[-160:] if r.returncode else "board PATH lacks bin-local"
        subprocess.run(["pkill", "-f", f"{ws}/.venv.*board serve"], capture_output=True)
        st = subprocess.run([str(b), "board", "start"], capture_output=True, text=True, errors="replace", timeout=120, env=env)
        if "board init" in st.stderr + st.stdout:   # schema fault: init (idempotent-safe:
            subprocess.run([str(b), "board", "init"], capture_output=True, text=True, errors="replace", timeout=120, env=env)
        time.sleep(5)
    raise RuntimeError(f"twin board NEVER READY at {ws}: {err}")


def harness_id() -> str:
    """Per-episode dsh HARNESS identity (mirror of the per-row konstant_version idea):
    node path + sha of the dsh entry script. The 11/25 03:38 fleet-harness upgrade
    (node moved / node_modules nulled) broke every twin's phase-exec guard silently —
    with this on the chain line, harness drift is self-disclosing per episode."""
    try:
        import hashlib
        node = subprocess.run(["bash", "-lc", "command -v node"], capture_output=True,
                              text=True, errors="replace", timeout=15).stdout.strip()
        js = Path.home() / "opt/deepseek-harness/apps/cli/lib/bin.js"
        sha = hashlib.sha256(js.read_bytes()).hexdigest()[:12] if js.exists() else "MISSING"
        return f"node={Path(node).resolve() if node else '?'} bin.js@{js.parent.parent.parent.relative_to(Path.home())}={sha}"
    except Exception:
        return "?"


def episode_live(model: str) -> bool:
    """Live task-run on THIS twin's venv = proof-of-service (fix B2; the launcher uses the
    same fact for adopt-or-wait, fix B3). /proc cmdline scan."""
    tag = f"bench-pro-konstant/{model}/.venv"
    for d in Path("/proc").iterdir():
        try:
            cmd = d.joinpath("cmdline").read_bytes().decode(errors="replace")
        except OSError:
            cmd = ""
        if d.name.isdigit() and tag in cmd and "task run" in cmd:
            return True
    return False


def live_sequencer() -> Optional[int]:
    """Chain singleton, /proc-cmdline verified (recycled pid must not block refire)."""
    try:
        pid = int(CHAIN_PID.read_text().strip())
    except (OSError, ValueError):
        return None
    if pid == os.getpid():
        return None
    try:
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return None
    return pid if "konstant_gpu3090" in cmd else None


def main() -> int:
    ap = argparse.ArgumentParser(prog="benchpro.konstant_gpu3090",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--model", choices=MODELS, help="run ONE model only (operator/debug)")
    ap.add_argument("--k", type=int, default=K_DEFAULT)
    ap.add_argument("--n", type=int, default=N_DEFAULT, help="first-N of the subset plan")
    ap.add_argument("--budget-h", type=float, default=BUDGET_H_DEFAULT)
    ap.add_argument("--min-vanilla-rows", type=int, default=100, help="vanilla rows pre-GPU (50x1xboth arms=100)")
    ap.add_argument("--gate-prefer", default=GATE_PREFER_DEFAULT)
    ap.add_argument("--dry-run", action="store_true", help="config+plan only; read-only")
    a = ap.parse_args()
    models = [a.model] if a.model else MODELS

    if a.dry_run:                                   # verification (b): config + plan only
        out = []
        for m in models:
            configure(m, a.n, a.budget_h)           # same configure the real chain uses
            ep = ep_root_of(m)
            out.append({"model": m, "base_url": konstant_on.LANE_BASE_URL, "board": konstant_on.BOARD_PORT,
                        "ep_root": str(ep.relative_to(REPO)), "k_eff": min(a.k, parallel_n(m)),
                        "slots": parallel_n(m), "cap_h_eff": konstant_on.RUN_TIMEOUT_S / 3600,
                        "planned": len(planned_ids(ep, a.n)), "terminal": len(terminal_ids(ep / "rows.jsonl")),
                        "model_done": model_done(ep, a.n), "version_gate": list(version_gate(m))})
        print(json.dumps({"gpu_gate": vanilla_state(a.min_vanilla_rows), "models": out}, indent=1))
        return 0

    if (other := live_sequencer()):
        log(f"sequencer pid {other} is live — one chain at a time, this start exits")
        return 0
    RESULTS.mkdir(parents=True, exist_ok=True)
    CHAIN_PID.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    sha = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                         capture_output=True, text=True, errors="replace", timeout=15).stdout.strip()
    CHAIN_SHA.write_text(sha + "\n", encoding="utf-8")   # ensure stale-code guard stamp
    log(f"chain start pid={os.getpid()} sha={sha[:8]} models={models} k={a.k} n={a.n} budget_h={a.budget_h}")

    wait_gate("gpu-free", lambda: vanilla_state(a.min_vanilla_rows), " — holding the chain")
    for m in models:
        ep = ep_root_of(m)
        if model_done(ep, a.n):
            log(f"SKIP {m}: model_done (budget-stopped or all planned rows terminal)")
            continue
        # OWNER BINDING: 0.2.0 STRUCTURALLY (lead owns the install; we only read)
        wait_gate("konstant-version", lambda: version_gate(m),
                  f" != required {REQUIRED_KONSTANT_VERSION} — holding (owner binding MC12710)",
                  ok_note=f" == {REQUIRED_KONSTANT_VERSION} — {m} cleared")
        if m == ORNITH: wait_gate("gpu_ready", marker_state, " — waiting for agent-21 load-test")
        if episode_live(m):                         # fix B2: own episode = proof-of-service
            log(f"{m}: own episode LIVE — proof-of-service; serve+decode probes skipped")
        else:
            ok, why = served_probe(m)
            if not ok:
                log(f"{m}_NOT_SERVED: {why} — CHAIN STOPPED (never run a model that "
                    "isn't served; ensure refires later — busy is NOT not-served)")
                return 0
            log(f"{m} served: {why}")
            probe_decode(m)                         # measured t/s vs the CAP_H band
        rc = run_model(m, a)
        if rc:
            log(f"campaign {m} rc={rc} -> chain stops (.gate_blocked = operator stop)")
            return rc
    CHAIN_DONE.touch()
    log("CHAIN_DONE: all 3090 models done/budget-stopped (ensure stops refiring)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
