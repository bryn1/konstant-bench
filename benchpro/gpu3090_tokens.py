"""Token measurement wiring for the 3090 arm (MC 12710, lead ruling 2026-11-26).

Uses benchpro.token_proxy (agent-20, 2888a13) — WIRE TO IT, never fork it. The
proxy is the only token source on this lane: llama-swap's :8090/metrics has ZERO
token counters (canary 2026-11-26: llamaswap_cpu_* only), so token_proxy's
vllm-style lane_window returns None here — the engine's own final-chunk usage
(stream_options.include_usage, honored by llama.cpp b11008) is the source of
record, captured by the proxy's shadow parser.

Failure discipline (lead: 'proxy death = infra row + restart, never a silent
killer'), resolved into leg-level mechanics: before a leg's toml swap AND before
every episode we /health-probe; a dead proxy gets one restart; if restart fails
the leg falls back to DIRECT lane — LOUD in the chain log and in every episode
sidecar (tokens_source='lane-direct-proxy-dead'), never silent: episodes still
get graded rows (the row belongs to the arm, not to the proxy), the token gap is
disclosed per row. A mid-episode proxy death fails that episode's phase calls
(connection-refused -> empty-patch/infra row, retryable) and the NEXT episode
restarts the proxy.

CANARY GATE before any toml swap: one streamed instance-id request through the
proxy must come back with usage PARSED BY THE PROXY into its jsonl. This is the
guard against proxy-side defects on our wire — e.g. llama.cpp sends header case
'Content-Type' while vLLM sends 'content-type': a case-sensitive lookup makes
the proxy buffer every stream and log usage={} (canary-proven 2026-11-26;
agent-20 notified). A RED canary means the leg runs direct — arm harm is
impossible, and his fix activates the wiring with no change here.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import token_proxy

LANE_ORIGIN = "http://192.168.5.230:8090"
LANE_URL = f"{LANE_ORIGIN}/v1"
PROXY_PORT = 8992
PROXY_URL = f"http://127.0.0.1:{PROXY_PORT}/v1"
CANARY_ID = "canary__gpu3090-canary-1"


def _get(url: str, timeout: float = 3.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def health() -> dict | None:
    try:
        return json.loads(_get(f"http://127.0.0.1:{PROXY_PORT}/health"))
    except Exception:
        return None


def kill_proxy(log) -> None:
    """Leg boundary = zero live episodes: recycle the proxy per leg so each model's
    jsonl lands under ITS tokens root (the proxy pins its root at launch)."""
    subprocess.run(["pkill", "-f", f"benchpro.token_proxy --port {PROXY_PORT}"],
                   capture_output=True)
    for _ in range(10):
        if not health():
            return
        time.sleep(0.5)
    log("token-proxy: old instance refused to die — canary may attribute to stale root")


def ensure_proxy(tokens_root: Path, log) -> bool:
    """Relaunch-on-death (same CLI; jsonl appends, no reset needed).

    POST-REBOOT LESSON (death-loop 2026-11-26 16:0x-17:5xZ): opening proxy.log
    into a per-leg root that does not exist yet raised INTO THE CHAIN. Instrument
    boot is now belt-and-braces: create the root first, and ANY exception here is
    a RED canary (fall back direct LOUD), never arm death."""
    try:
        if health():
            return True
        tokens_root.mkdir(parents=True, exist_ok=True)
        logf = (tokens_root / "proxy.log").open("ab")
        subprocess.Popen(
            [sys.executable, "-m", "benchpro.token_proxy", "--port", str(PROXY_PORT),
             "--upstream", LANE_ORIGIN, "--tokens-root", str(tokens_root)],
            stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(10):
            time.sleep(1)
            if health():
                log(f"token-proxy up on :{PROXY_PORT} (root={tokens_root})")
                return True
        log("token-proxy: FAILED to come up within 10 s")
        return False
    except Exception as exc:
        log(f"token-proxy BOOT DEFECT (canary goes RED, leg runs DIRECT): "
            f"{type(exc).__name__}: {exc}")
        return False


def loaded_model() -> str:
    """The swap endpoint serves ONE loaded model: asking for a different one
    SWAPS IT and murders in-flight episodes. Canaries must use the loaded id."""
    d = json.loads(_get(f"{LANE_ORIGIN}/v1/models", timeout=8))
    for m in d["data"]:
        if (m.get("status") or {}).get("value") == "loaded":
            return m["id"]
    raise RuntimeError("no loaded model on llama-swap")


def canary(tokens_root: Path, log) -> bool:
    """Green = proxy parsed usage out of a real streamed response it attributed."""
    if not ensure_proxy(tokens_root, log):
        return False
    try:
        mid = loaded_model()
    except Exception as exc:
        log(f"token-proxy canary: cannot read loaded model: {exc}")
        return False
    body = json.dumps({"model": mid, "max_tokens": 6, "stream": True,   # NO stream_options: we test the proxy's injection
                       "messages": [{"role": "user", "content": f"reply OK {CANARY_ID}"}]}).encode()
    # COLD-START TOLERANCE (0.3.0 cutover 2026-11-29: canary RED'd at timeout=120 while
    # llama-swap loaded a 35B MoE behind a busy queue — measured 525.8s for a 4-token
    # completion). A healthy proxy looked dead; the leg ran direct and lost its cohort.
    # Model-load is NORMAL latency on this lane, not a defect: budget 900s, two attempts.
    t0 = time.time()
    for attempt in (1, 2):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{PROXY_PORT}/v1/chat/completions",
                                         data=body, headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=900) as r:
                while r.read(65536):
                    pass
            break
        except Exception as exc:
            log(f"token-proxy canary: attempt {attempt}/2 failed after "
                f"{round(time.time() - t0)}s: {exc}")
            if attempt == 2:
                return False
            time.sleep(30)
    time.sleep(1)
    try:
        tot = token_proxy.episode_totals(tokens_root, CANARY_ID, t0 - 2, time.time() + 2)
    except Exception as exc:
        log(f"token-proxy canary: totals read failed: {type(exc).__name__}: {exc}")
        return False
    ok = tot["requests"] >= 1 and tot["total"] > 0
    log(f"token-proxy canary: {'GREEN' if ok else 'RED'} {tot}")
    return ok


def swap_toml(ws: Path, use_proxy: bool, log) -> None:
    """The swap lives in the bench-side generated configs (konstant code untouched
    BY LAW). Idempotent string swap of the endpoint lines. BOTH configs matter and
    I learned this the hard way (proxy saw only its canary while phases streamed
    direct, 2026-11-26): konstant.toml [harness.endpoint] is konstant's own probe
    view, while the DSH PHASES resolve their lane from .dsh/konstant.patch.yml
    (baseURL:) — the file the build generated from the twin's lane at install."""
    done = 0
    for rel, pat in (("konstant.toml", 'base_url = "{u}"'),
                     (".dsh/konstant.patch.yml", 'baseURL: "{u}"')):
        f = ws / rel
        if not f.exists():
            continue
        s = f.read_text(encoding="utf-8")
        src, dst = (LANE_URL, PROXY_URL) if use_proxy else (PROXY_URL, LANE_URL)
        if pat.format(u=dst) in s:
            done += 1
            continue
        if pat.format(u=src) not in s:
            log(f"token-proxy cfg: NO endpoint line in {rel} — NOT swapping it")
            continue
        f.write_text(s.replace(pat.format(u=src), pat.format(u=dst)), encoding="utf-8")
        done += 1
        log(f"token-proxy cfg: {rel} endpoint -> {dst}")
    if done == 0:
        log(f"token-proxy cfg: NO lane config found under {ws} — leg stays direct")


def record_episode(tokens_root: Path, iid: str, ep_root: Path, t0: float,
                   direct_fallback: bool) -> dict:
    """Sidecar per episode next to the row's data; tokens_source states the truth."""
    t1 = time.time()
    out = {"instance": iid, "t0": round(t0, 1), "t1": round(t1, 1),
           "lane_window_bound": None,
           "bound_note": "llama-swap :8090 metrics carry no token counters (canary "
                         "2026-11-26); engine usage chunks are the source of record"}
    if direct_fallback:
        out.update(tokens_source="lane-direct-proxy-dead", tokens=None)
    else:
        tot = token_proxy.episode_totals(tokens_root, iid, t0 - 2, t1 + 2)
        try:
            seen_lines = sum(1 for _ in (tokens_root / f"{iid}.jsonl").open(encoding="utf-8"))
        except OSError:
            seen_lines = 0
        if not tot["requests"] and not tot["unattributed"] and not seen_lines:
            src = "lane-no-traffic"           # episode died before ANY inference call
        elif tot["requests"] and tot["total"]:
            # (infra deaths must not be mislabeled as proxy defects)
            src = "proxy" if not tot["unattributed"] else "proxy+unattributed-flag"
        elif tot["unattributed"]:
            src = "proxy-window"          # attributable=0 but window traffic exists
        else:
            src = "proxy-empty-flag"      # requests came back usage-free = proxy defect
        out.update(tokens_source=src, tokens=tot)
    try:
        (ep_root / f"{iid}.tokens.json").write_text(json.dumps(out) + "\n", encoding="utf-8")
    except OSError as exc:
        out["sidecar_error"] = str(exc)[:160]
    return out


class _LaneBoundNeutralized:
    """Module-surface swapped in for konstant_on.token_proxy on the 3090 (lead
    2026-11-27 merge ruling). episode_totals stays REAL (proxy jsonl). lane_window is
    neutralized to None: llama-swap :8090 carries NO token counters (verified via
    /metrics, canary 2026-11-26) while the real fn's DEFAULT base is the fleet lane
    at :8888 — its deltas stamped into 3090 rows would be a bogus 'sanity bound'
    measured on someone else's hardware."""

    episode_totals = staticmethod(token_proxy.episode_totals)

    @staticmethod
    def lane_window(*_a, **_k):
        return None


NOMETRIC = _LaneBoundNeutralized()
