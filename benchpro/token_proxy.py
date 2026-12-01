"""Token measurement proxy for the bench arms (MC 12710, owner 'Token+ time is
what i want', 2026-11-26).

ONE process per pool generation listens on a bench-local port; the twin's
generated dsh patch/toml points at it (upstream = the real lane). It is a pure
pass-through tee: request bodies are forwarded UNCHANGED except the
observability-only field `stream_options.include_usage` is injected when the
client streams without it (OpenAI-spec field; content untouched — the
arm-under-test (konstant/dsh code) is never patched; the SWAP lives in the
bench-side generated config that ensure already owns).

Attribution at K=8 without per-episode ports: the instance id appears in every
phase request (the task prompt embeds the episode's absolute paths) — the proxy
regexes the first KBs of the body and logs per-request usage lines under
<tokens_root>/<instance_id>.jsonl; unmatched traffic goes to
_unattributed.jsonl and the campaign's window-match merge flags it. Server-side
vllm /metrics deltas are the caller's sanity bound (kept out of this file: the
proxy stays dumb).

Failure discipline: the proxy never rewrites an error into silence — upstream
errors pass through with their status; a proxy exception on a request logs a
death-line and returns 502; process death is detected by the caller via
/health (lead ruling: proxy must never be a silent killer).

CLI: python -m benchpro.token_proxy --port 8896 \
        --upstream http://192.168.5.223:8888 --tokens-root results/konstant_on/_tokens/flash_v020
"""
from __future__ import annotations

import argparse
import http.client
import json
import re
import socket
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

INSTANCE_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*__[A-Za-z0-9._-]+?-\d+)")
DEBUG_BODY_DONE = False  # TEMP DEBUG switch for attrib-mystery (see _relay)
KEY = threading.Lock()
STATS = {"req": 0, "usage_seen": 0, "inj": 0, "bytes": 0}
# Stall bound per upstream READ (re-armed by every piece). 900 s of silence =
# death; the client is answered LOUD (SSE error frame / 502) — see _conn().
STALL_TIMEOUT = 900.0


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream: str = "127.0.0.1:8888"
    tokens_root: Path = Path(".")

    def log_message(self, *a):    # silence stdlib per-request noise
        pass

    def _conn(self):
        host, _, port = self.upstream.partition(":")
        # STALL BOUND (ruling 2026-12-01): a per-READ timeout, not a total-call
        # budget — every received piece re-arms it (http.client semantics). 900 s
        # silence = upstream socket death: the relay raises and answers the
        # client LOUD (error frame / 502), converting a silent hang that froze
        # konstant episodes for hours into a survivable client error (22's
        # control: an error response flows past; silence hangs forever).
        return http.client.HTTPConnection(host, int(port), timeout=STALL_TIMEOUT)

    def _log(self, rec: dict):
        inst = rec.get("instance") or "_unattributed"
        with KEY:
            f = self.tokens_root / f"{inst}.jsonl"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.parent.mkdir(parents=True, exist_ok=True)   # the instrument never
            with f.open("a", encoding="utf-8") as fh:     # dies on a missing dir (agent-22 boot-loop lesson)
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _extract_instance(self, body: bytes) -> str:
        try:
            # window RAISED 48 KB -> 512 KB (DeepSWE run-4 live finding 2026-11-29:
            # mini-swe Responses bodies grow past 48 KB inside an episode; the marker
            # rides in the instructions but large bodies closed the window over it —
            # the marker stays the carrier, the window must not amputate it.)
            m = INSTANCE_RE.search(body[:524288].decode("utf-8", "replace"))
            return m.group(1) if m else ""
        except Exception:
            return ""

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            payload = json.dumps({"ok": True, **STATS}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self._relay("GET", b"")

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        # UPSTREAM-RESET CLASS (flash boards 2026-11-30, fast-fail autopsy):
        # lane resets upstream conns (ConnectionResetError in _relay, 10 log
        # tracebacks). An escaping _relay exception left a keep-alive client
        # connection alive with a POISONED partial response on it — the next
        # request on that connection answered with mixed/HTML garbage and
        # killed the whole mini-swe episode (litellm.APIError: <html>...) in
        # minutes. LAW: a mid-relay transport failure = CONNECTION DEATH
        # (close both sides, name it in the ledger with status -1), never a
        # half-open connection. Clients (litellm) then RETRY at their own
        # level — the transport layer's job is to fail cleanly, not to hang.
        try:
            self._relay("POST", body)
        except (ConnectionError, OSError) as exc:
            self._log({"ts": time.time(), "path": self.path, "instance": None,
                       "status": -1, "error": f"relay-transport-death {type(exc).__name__}"})
            self.close_connection = True
            for s in (getattr(self, "_up_sock", None), self.connection):
                try:
                    if s: s.close()
                except OSError:
                    pass

    def _relay(self, method: str, body: bytes):
        t0 = time.time()
        injected = False
        stream = False
        inst = ""
        if method == "POST" and body:
            inst = self._extract_instance(body)
            if not inst:  # TEMP DEBUG (attrib-mystery, 2026-11-30): the FIRST
                # 16 KB of the FIRST body per process — enough to see where the
                # marker sits (or that it never rode). Remove once named.
                with KEY:
                    global DEBUG_BODY_DONE
                    if not DEBUG_BODY_DONE:
                        DEBUG_BODY_DONE = True
                        open("/tmp/attrib_body_sample.bin", "wb").write(body[:16384])
            try:
                j = json.loads(body)
                stream = bool(j.get("stream"))
                if stream and isinstance(j.get("messages"), list) and "stream_options" not in j:
                    j["stream_options"] = {"include_usage": True}   # observability-only
                    body = json.dumps(j).encode()
                    injected = True
            except (json.JSONDecodeError, AttributeError):
                pass
        hdrs = {k: v for k, v in self.headers.items()
                if k.lower() not in ("host", "content-length", "transfer-encoding", "connection")}
        hdrs["content-length"] = str(len(body))
        try:
            up = self._conn()
            self._up_sock = up.sock  # set post-connect too: relay-death cleanup
            up.request(method, self.path, body=body if body else None, headers=hdrs)
            resp = up.getresponse()
            self._up_sock = getattr(resp, "fp", None) and getattr(resp.fp, "raw", None) and getattr(resp.fp.raw, "_sock", None) or up.sock
        except Exception as exc:                      # upstream dead: 502 + death line
            self._log({"ts": t0, "path": self.path, "instance": inst, "status": -1,
                       "error": f"{type(exc).__name__}: {exc}"[:200]})
            msg = b'{"proxy_error":"upstream unreachable"}'
            self.send_response(502)
            self.send_header("content-length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        status = resp.status
        # pass through headers except hop-by-hop (we always re-frame content).
        # WIRE-CASE LAW (agent-22 live catch 2026-11-26: llama.cpp sends
        # 'Content-Type' capitalised; resp.getheaders() preserves wire case — a
        # case-SENSITIVE lookup read vLLM's lowercase uvicorn only, classified
        # his SSE as non-stream and BUFFERED every phase stream silently):
        # every header INSPECTION is case-insensitive; forwarding keeps wire
        # form untouched.
        out_hdrs = {k: v for k, v in resp.getheaders()
                    if k.lower() not in ("transfer-encoding", "connection", "content-length")}
        _lc = {k.lower(): v for k, v in out_hdrs.items()}
        is_sse = "text/event-stream" in (_lc.get("content-type") or "")
        usage: dict = {}
        chunks = 0
        body_bytes = bytearray()
        if is_sse:
            self.send_response(status)
            for k, v in out_hdrs.items():
                self.send_header(k, v)
            self.send_header("transfer-encoding", "chunked")
            self.end_headers()
            # BYTE-EXACT payload pass-through: each upstream piece is forwarded
            # verbatim inside proper HTTP chunk framing (we declare
            # transfer-encoding: chunked, so WE own the framing — the decoded
            # payload the client reassembles is byte-identical to upstream's);
            # the usage parse runs on a shadow buffer ONLY.
            shadow = b""
            try:
                while True:
                    piece = resp.read1(65536)
                    if not piece:
                        break
                    body_bytes += piece
                    self.wfile.write(b"%x\r\n" % len(piece) + piece + b"\r\n")
                    self.wfile.flush()
                    chunks += 1
                    shadow += piece
                    # parse complete lines whenever the ACCUMULATED buffer holds a
                    # usage marker (small upstream frames can split the token
                    # 'usage' across pieces — trigger must see the whole picture)
                    while b"\n" in shadow:
                        line, shadow2 = shadow.split(b"\n", 1)
                        line = line.strip()
                        if line.startswith(b"data:") and b'"usage"' in line:
                            try:
                                u = json.loads(line[5:].strip()).get("usage")
                                if u:
                                    usage = u
                            except json.JSONDecodeError:
                                pass
                        shadow = shadow2
            except (TimeoutError, socket.timeout) as exc:   # STALL: loud death, never silence
                self._log({"ts": t0, "path": self.path, "instance": inst, "status": -2,
                           "error": f"PROXY-STALL-TIMEOUT after {STALL_TIMEOUT:.0f}s silence",
                           "chunks": chunks})
                err = ('data: {"error":{"type":"proxy_stall","code":"upstream_stall_timeout",'
                       '"message":"proxy closed a stalled upstream stream after '
                       f'{STALL_TIMEOUT:.0f}s of silence"}}\n\n'
                       'data: [DONE]\n\n').encode()
                try:
                    self.wfile.write(b"%x\r\n" % len(err) + err + b"\r\n")
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()
                except OSError:
                    pass
                self.close_connection = True
                return
            self.wfile.write(b"0\r\n\r\n")
        else:
            # INCREMENTAL non-SSE relay (DeepSWE era, 2026-11-29): resp.read()
            # blocks until upstream CLOSES the keep-alive connection — /v1/
            # responses showed +110 s client-visible stall (proxy log: 144 s for
            # a ~30 s upstream call). Relay chunk-by-chunk with our own framing
            # so bytes flow as they arrive; usage parse still runs on the full
            # shadow buffer after the stream ends (non-stream usage is one
            # document — parsing mid-frame is unsound by design).
            self.send_response(status)
            for k, v in out_hdrs.items():
                self.send_header(k, v)
            self.send_header("transfer-encoding", "chunked")
            self.end_headers()
            while True:
                try:
                    piece = resp.read1(65536)
                except (TimeoutError, socket.timeout) as exc:   # STALL on a non-SSE
                    self._log({"ts": t0, "path": self.path, "instance": inst, "status": -2,
                               "error": f"PROXY-STALL-TIMEOUT (non-SSE) after {STALL_TIMEOUT:.0f}s silence"})
                    self.close_connection = True
                    return                                        # partial doc = loud client failure
                if not piece:
                    break
                body_bytes += piece
                self.wfile.write(b"%x\r\n" % len(piece) + piece + b"\r\n")
                self.wfile.flush()
                chunks += 1
            self.wfile.write(b"0\r\n\r\n")
            raw = bytes(body_bytes)
            if status == 200 and b'"usage"' in raw[:200000]:
                try:
                    usage = json.loads(raw).get("usage") or {}
                except (json.JSONDecodeError, ValueError):
                    pass   # Responses-API shape: tokens live under usage.{input,
                    # output}_tokens — mapped at aggregation; the raw document is
                    # preserved verbatim in `usage` for the board parsers
        with KEY:
            STATS["req"] += 1
            if usage:
                STATS["usage_seen"] += 1
            if injected:
                STATS["inj"] += 1
            STATS["bytes"] += len(body_bytes)
        self._log({"ts": round(t0, 3), "t_done": round(time.time(), 3), "path": self.path,
                   "instance": inst, "status": status, "stream": stream,
                   "usage_injected": injected, "chunks": chunks,
                   "bytes": len(body_bytes), "ms_first": round((time.time() - t0) * 1000, 1),
                   "usage": usage})


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    ap = argparse.ArgumentParser(prog="benchpro.token_proxy")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--bind", default="127.0.0.1")   # DeepSWE era: a bridge-gateway bind 
                                       # (172.17.0.1) lets task containers reach the proxy; 
                                       # default unchanged = every SWE-bench carrier identical
    ap.add_argument("--upstream", default="192.168.5.223:8888")
    ap.add_argument("--tokens-root", required=True)
    a = ap.parse_args()
    Handler.upstream = a.upstream.replace("http://", "").rstrip("/")
    Handler.tokens_root = Path(a.tokens_root).resolve()
    Handler.tokens_root.mkdir(parents=True, exist_ok=True)
    srv = Server((a.bind, a.port), Handler)
    print(f"token_proxy port={a.port} upstream={Handler.upstream} root={Handler.tokens_root}",
          flush=True)
    try:
        srv.serve_forever()
    finally:
        print(f"token_proxy EXIT port={a.port} stats={STATS}", flush=True)   # death line
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def episode_totals(tokens_root, instance_id: str, t0: float, t1: float) -> dict:
    """Campaign-side merge: sum per-request usage lines attributable to one
    episode window. Lines in <instance_id>.jsonl inside the window are exact
    (path-pattern attribution); _unattributed.jsonl lines inside the window are
    added but COUNTED SEPARATELY (gross divergence = the caller flags the row —
    never silently trusted)."""
    out = {"prompt": 0, "completion": 0, "total": 0, "requests": 0,
           "unattributed": 0}
    root = Path(tokens_root)
    for name, key in ((f"{instance_id}.jsonl", "requests"), ("_unattributed.jsonl", "unattributed")):
        f = root / name
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not (t0 - 2 <= rec.get("ts", 0) <= t1 + 2):
                continue
            u = rec.get("usage") or {}
            if not u:
                continue
            out["prompt"] += int(u.get("prompt_tokens") or 0)
            out["completion"] += int(u.get("completion_tokens") or 0)
            out["total"] += int(u.get("total_tokens") or 0)
            out[key] += 1
    return out


def lane_window(base: str = "http://192.168.5.223:8888", timeout_s: float = 5.0):
    """(prompt_total, completion_total) cumulative engine counters, or None —
    the campaign takes before/after deltas as the SANITY BOUND (shared lane:
    the bound is an upper bound, disclosed as such)."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"{base}/metrics", timeout=timeout_s) as r:
            m = r.read().decode("utf-8", errors="replace")
        p = sum(float(l.split()[-1]) for l in m.splitlines()
                if l.startswith("vllm:prompt_tokens_total{"))
        # this vLLM fork's name is generation_tokens_total (verified :8888 inventory
        # 2026-11-26; completion_tokens_total does not exist there — silent 0s before)
        c = sum(float(l.split()[-1]) for l in m.splitlines()
                if l.startswith("vllm:completion_tokens_total{")
                or l.startswith("vllm:generation_tokens_total{"))
        return p, c
    except Exception:
        return None
