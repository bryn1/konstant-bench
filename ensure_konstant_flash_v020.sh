#!/usr/bin/env bash
# Self-heal for the MC 12710 flash 0.2.0 RE-RUN (fresh ledger results/konstant_on/
# flash_v020, fresh 60h budget, 12h per-episode cap, 0.2.0 template twin
# ~/bench-pro-konstant/flash_v020). Clone of ensure_konstant_flash.sh with the v020
# scoping — every state file (pidfile, locks, logs, budget, sha stamp) lives under the
# v020 ep-root; twin pinned by KONSTANT_WS. The 0.1.0 ensure (ensure_konstant_flash.sh)
# stays DISABLED by lead ruling — do not re-enable; the 0.1.0 ledger is a frozen
# historical datapoint this script never touches.
# Cron (lead installs when Lane E frees — nothing fires while the 0.1.0 pool runs):
#   */5 * * * * flock -n /home/claudecode/bench-pro/.ensure-konstant-flash-v020.lock bash /home/claudecode/bench-pro/ensure_konstant_flash_v020.sh
#   @reboot   flock -n /home/claudecode/bench-pro/.ensure-konstant-flash-v020.lock bash /home/claudecode/bench-pro/ensure_konstant_flash_v020.sh
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
EP=${EP:-/home/claudecode/bench-pro/results/konstant_on/flash_v020}   # absolute by law (cwd-independence); overridable for the RED/GREEN test
# V0.3.0 MANAGED ERA (owner ruling 2026-11-28, verbatim: "Perhapes abitbintimeky, but
# konstant is as 0.3.0 now. Would a change of konstant version be possible for the next
# batch and onwards?" — SUPERSEDES the 11/22 "0.2.0 aswell" binding, both quotes in the
# commit). $EP/.konstant_ws marker names the twin for NEW launches only; a RUNNING pool
# keeps the twin it booted on (carrier law: no mid-life swap). .era_boundary is stamped
# once at the first marker-live tick — the close-out's version-stratification anchor.
TW_DEF=/home/claudecode/bench-pro-konstant/flash_v020
# POOL-LIVE GUARD: the era marker applies ONLY when NO konstant_campaign for THIS
# ep-root is running — a mid-life board-flake relaunch of a live pool keeps the
# twin it booted on (the relaunch-carrier race: a flake tick re-targeting a live
# pool = two twins feeding one ledger). Dead-pool tick = the natural boundary.
if pgrep -f "konstant_campaign --ep-root $EP" >/dev/null 2>&1; then
  TW=$TW_DEF
else
  TW=$(cat "$EP/.konstant_ws" 2>/dev/null || true); TW=${TW:-$TW_DEF}
fi
if [ "$TW" != "$TW_DEF" ] && [ ! -f "$EP/.era_boundary" ] && [ ! -f "$EP/.paused" ]; then date -Is > "$EP/.era_boundary"; fi   # .paused gate: a frozen campaign must not stamp an era its episodes never ran
BOARD_PORT=$(grep -oP '(?<=^port = )[0-9]+' "$TW/konstant.toml" 2>/dev/null || echo 8481)

ROWS=$EP/rows.jsonl
# n=100 owner scope (2026-11-27): markers set by the OPERATOR at the boundary
# relaunch — .target holds the new target, .subset_file the carrier path, and
# campaign.state.json is rewritten fresh (owner-created scope = fresh clock,
# 96h window). No marker = old-50 semantics, untouched.
TARGET=50
[ -f "$EP/.target" ] && TARGET=$(cat "$EP/.target")
SUBSET_ARG=""
[ -f "$EP/.subset_file" ] && SUBSET_ARG="--subset-file $(cat "$EP/.subset_file")"
# TEST GUARD (live lesson 20:52Z: an EP=/tmp smoke tick LAUNCHED a real campaign —
# EP override re-targets the launch block too; killed at 3 s, twin/board/ledger
# verified untouched). Any test invocation MUST set ENSURE_NO_LAUNCH=1; production
# cron ticks never do. Exits BEFORE the board-guard so a smoke cannot touch the twin.
if [ "${ENSURE_NO_LAUNCH:-0}" = "1" ]; then
  mkdir -p "$EP"; echo "$(date -Is) ensure: ENSURE_NO_LAUNCH=1 — checks-only tick, no launch" >> "$EP/ensure.log"; exit 0
fi
# PAUSE (lead ruling 2026-11-25 06:2xZ, churn wave #2): while $EP/.paused exists the
# tick is READ-ONLY — check the dsh machinery pins against live files, log the verdict,
# NEVER launch. Resume = delete .paused ONLY after the pin line reads PINOK on two
# consecutive ticks (mid-reinstall sync could pin a half-installed node). The check:
# sha every file pinned in the twin's var/machinery.json; any MISSING/DRIFT -> PINDRIFT.
if [ -e "$EP/.paused" ]; then
  PV=$(KWS="$TW" /home/claudecode/bench-pro/.venv/bin/python - <<'PYP' 2>/dev/null
import hashlib, json, os, sys
from pathlib import Path
m = Path(os.environ["KWS"]) / "var" / "machinery.json"
try:
    files = json.loads(m.read_text())["programs"]["dsh"]["files"]
except Exception:
    print("PINDRIFT machinery-unreadable"); raise SystemExit
bad = []
for path, spec in files.items():
    q = Path(path)
    if not q.exists():
        bad.append(f"MISSING:{path}"); continue
    if hashlib.sha256(q.read_bytes()).hexdigest() != spec.get("sha256", ""):
        bad.append(f"DRIFT:{path}")
print("PINDRIFT " + " ".join(bad[:3]) if bad else "PINOK")
PYP
)
  # SIX-consecutive-PINOK resume gate, PLUS real-time age >= 25 min of matching
  # history (lead ruling 2026-11-25 06:4xZ, tightened per agent-22's mirror lesson:
  # tick COUNTS LIE if intervals compress — 6 fast ticks spanned only 10 min on the
  # 3090's first cut and false-resumed into churn). History = epoch line per PINOK
  # tick in $EP/.pinok_hist; ANY failed check truncates it (resets by construction);
  # the live check is APPENDED BEFORE judging so stale-history resume is impossible.
  H="$EP/.pinok_hist"
  if [ "${PV:-PINCHECK-FAILED}" = "PINOK" ]; then date -u +%s >> "$H"; else : > "$H"; fi
  n=$(wc -l < "$H" 2>/dev/null | tr -d ' '); n=${n:-0}
  first=$(head -1 "$H" 2>/dev/null); now=$(date -u +%s)
  if [ -n "$first" ]; then age=$((now-first)); else age=0; fi
  echo "$(date -Is) ensure: PAUSED pin=${PV:-PINCHECK-FAILED} streak=$n/6 age=${age}s/1500s pool=$(cat "$EP/campaign.pid" 2>/dev/null || echo none) — read-only tick, no launch" >> "$EP/ensure.log"
  if [ "$n" -ge 6 ] && [ "$age" -ge 1500 ]; then
    echo "$(date -Is) ensure: RESUMING — 6 consecutive PINOK checks spanning ${age}s >= 1500s (v24 present, harness shas stable)" >> "$EP/ensure.log"
    rm -f "$EP/.paused" "$H"
    exit 0
  fi
  exit 0
fi
# PATH MUST carry the PINNED node (WAVE-#2 TRUTH, self-diagnosis 07:2xZ): konstant's
# pins check WALKS the dsh launcher and resolves `node` via the CALLING PROCESS PATH.
# Cron PATHs carry no node dir, so every task spawn of a cron-launched pool died the
# "program files removed …node-v24…" refusal in ~20 s — the 149-row wave and the
# 04:40/05:15 refire deaths were THIS, not node churn (the churn story was the earlier
# 03:38-04:41 class; two waves, one mislabeled). Node dir comes FROM the twin's own
# machinery pins — never hardcoded, never the lying `current` symlink (it points v20).
ND=$(KWS="$TW" /home/claudecode/bench-pro/.venv/bin/python -c "
import json, os
from pathlib import Path
f = json.loads((Path(os.environ['KWS']) / 'var' / 'machinery.json').read_text())['programs']['dsh']['files']
print(str(next(Path(p) for p in f if '/bin/node' in p).parent))
" 2>/dev/null)
# ORDER MATTERS (sync law, learned the hard way twice today): `agents sync` and every
# pins walk record/resolve `dsh` from the CALLING PATH — the twin's pin must be the
# STOCK shim ($WS/bin-local/dsh, no DSH_HOME export), never the fleet shim in
# .local/bin (exports DSH_HOME=$HOME/.dsh -> phases load seat layers -> konstant
# refuses -> empty_patch). bin-local FIRST, then the pinned node dir.
[ -n "$ND" ] && [ -x "$ND/node" ] && export PATH="$TW/bin-local:$ND:$PATH"
dead(){ ! kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
# TERMINAL rows only (lead ruling 2026-11-23 20:41Z): infra_error is NON-TERMINAL by
# the rows contract — counting raw lines let an 80-line all-infra ledger read as
# "target reached" and the ensure never refired (live bug, pass-2, 2026-11-23 20:0xZ).
rows(){ if [ -f "$1" ]; then grep -c '"status": "ok"' "$1" 2>/dev/null || true; else echo 0; fi; }   # missing file -> single 0 (empty output crashed the -lt launch-guard: smoke-proved 20:5xZ; ||true keeps exit-1-on-zero-match harmless)   # grep -c prints 0 on no-match (and exits 1 — a `|| echo 0` fallback would APPEND a second "0" and break the integer test; proven by the RED leg)
mkdir -p "$EP"   # first tick on a fresh ep-root must not die on >> ensure.log (smoke-proved)
echo "$(date -Is) ensure: tick rows=$(rows "$ROWS") pool=$(cat "$EP/campaign.pid" 2>/dev/null || echo none)$(dead "$EP/campaign.pid" && echo ' [dead]' || echo ' [alive]')" >> "$EP/ensure.log"
# BOARD liveness with TOKEN truth (live incident 15:44Z): a board is a TWIN-level
# daemon that OUTLIVES campaigns — the 0.1.0 twin's board survived its pool's exit,
# kept squatting :8481, and the fresh v020 twin's project adds all got HTTP 401
# (wrong token) -> gate BLOCKED. `board status` is port-based and cannot see that;
# an AUTHENTICATED project list is the true liveness test. On failure: kill whatever
# owns :8481 (that port is the flash-family twin's by spec) and (re)start OUR board.
if ! "$TW/bin/konstant" project list >/dev/null 2>&1; then
  squatter=$(ss -tlnp 2>/dev/null | grep ":$BOARD_PORT " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1)
  [ -n "$squatter" ] && { kill -TERM "$squatter" 2>/dev/null; echo "$(date -Is) ensure: killed :8481 squatter pid=$squatter" >> "$EP/ensure.log"; sleep 2; }
  # PATH MUST carry the twin's bin-local (stock dsh launcher, NO DSH_HOME override):
  # konstant 0.2.0 spawns phases from the BOARD process env; with the seat launcher
  # first the integrity guard refuses every phase ("DSH_HOME ignored...") — the
  # empty_patch class of 19:45-20:10Z. bin-local first = konstant's empty home sticks.
  if ! PATH="$TW/bin-local:$PATH" "$TW/bin/konstant" board start >> "$EP/ensure.log" 2>&1; then
    # schema-0 leg (agent-22's finding e4e8b0d, adopted): `board start` refuses rc=1
    # on an absent/zero schema (a wiped var/board.db), and that swallowed rc reads
    # later as "board unreachable". CONDITIONAL init only when the DB is absent —
    # unconditional re-init ROTATES var/secrets tokens and breaks live workers.
    if [ ! -s "$TW/var/board.db" ]; then
      echo "$(date -Is) ensure: board.db absent — conditional board init (token-safe when absent), then start" >> "$EP/ensure.log"
      "$TW/bin/konstant" board init >> "$EP/ensure.log" 2>&1
      PATH="$TW/bin-local:$PATH" "$TW/bin/konstant" board start >> "$EP/ensure.log" 2>&1
    fi
  else
    echo "$(date -Is) ensure: v020 board (re)started (bin-local PATH)" >> "$EP/ensure.log"
  fi
fi
# TOKEN PROXY generation flip (owner 'Token+ time is what i want', 2026-11-26).
# Marker $EP/.token_proxy = the proxy generation is wanted. Proxy is stateless
# (append-only jsonl) so it may run always; the ENDPOINT flip (toml+sync+board
# restart) only lands at a QUIESCENT tick — live episodes keep the endpoint
# their phases already started on; no half-proxy generations.
if [ -e "$EP/.token_proxy" ]; then
  # OWNERSHIP-aware liveness: a proxy answering :8896 must be OURS (same
  # --tokens-root). A foreign-root proxy (e.g. a canary instance) would swallow
  # every episode line into the wrong tree — health alone cannot see that.
  if pgrep -f "token_proxy --port 8896.*--tokens-root $EP/_tokens" >/dev/null; then :
  elif curl -sf --max-time 3 http://127.0.0.1:8896/health >/dev/null 2>&1; then
    fpid=$(pgrep -f "token_proxy --port 8896" | head -1)
    echo "$(date -Is) ensure: foreign-root proxy pid=$fpid on :8896 — replacing with ours" >> "$EP/ensure.log"
    kill "$fpid" 2>/dev/null; sleep 1
  fi
  if ! pgrep -f "token_proxy --port 8896.*--tokens-root $EP/_tokens" >/dev/null; then
    mkdir -p "$EP/_tokens"
    # FD LAW (third recurrence of the family — LIVE 2026-11-26: this very launch
    # without 3<&- inherited cron's flock fd, the proxy held it for 2.5 h, every
    # flock -n tick self-excluded and the ENSURER DIED SILENTLY — append-only
    # logs make an fd-holding daemon invisible; fuser on the lockfile is the
    # instrument): EVERY daemonized child of this script closes fd 3.
    setsid nohup "$VENV" -m benchpro.token_proxy --port 8896 \
      --upstream 192.168.5.223:8888 --tokens-root "$EP/_tokens" \
      >> "$EP/_tokens/proxy.log" 2>&1 3<&- &
    echo "$(date -Is) ensure: token_proxy launched pid=$! port=8896" >> "$EP/ensure.log"
  fi
  # CANARY GATE (lead adoption 2026-11-26, agent-22's design): the swap executes
  # ONLY on a green live stream THROUGH the actual proxy+engine (usage parsed
  # into the jsonl). Red = stay direct, LOUD — the cohort is disclosed; the arm
  # is never measured-with-a-broken-instrument.
  canary_ok() {
    # launch-race grace: same-tick proxy may not be listening yet (live 2026-11-26:
    # canary curled ms after launch, false-RED, generation ran lane-direct).
    local i=0
    while ! curl -sf --max-time 2 http://127.0.0.1:8896/health >/dev/null 2>&1 && [ $i -lt 20 ]; do
      sleep 1; i=$((i+1))
    done
    rm -f "$EP/_tokens/canary__probe-0.jsonl"
    curl -s --max-time 30 -H 'content-type: application/json' -d \
      '{"model":"qwen3.8-flash-next","max_tokens":4,"stream":true,"messages":[{"role":"user","content":"say OK (token-proxy-canary flash_v020/canary__probe-0/repo)"}]}' \
      http://127.0.0.1:8896/v1/chat/completions >/dev/null 2>&1
    grep -q '"usage": *{' "$EP/_tokens/canary__probe-0.jsonl" 2>/dev/null
  }
  if ! grep -q "127.0.0.1:8896" "$TW/konstant.toml" 2>/dev/null \
     && ! pgrep -f "$TW.*[t]ask run" >/dev/null; then
    if ! canary_ok; then
      echo "$(date -Is) ensure: token CANARY-FAIL through :8896 — staying lane-direct this generation (tokens_source=lane-direct-canary-fail, LOUD)" >> "$EP/ensure.log"
    else
    sed -i 's#base_url = "http://[0-9.:]*/v1"#base_url = "http://127.0.0.1:8896/v1"#' "$TW/konstant.toml"
    PATH="$TW/bin-local:/home/claudecode/.local/node/node-v24.22.2-linux-x64/bin:$PATH" "$TW/bin/konstant" agents sync >> "$EP/ensure.log" 2>&1 \
      && { PATH="$TW/bin-local:/home/claudecode/.local/node/node-v24.22.2-linux-x64/bin:$PATH" "$TW/bin/konstant" board stop >> "$EP/ensure.log" 2>&1; \
           PATH="$TW/bin-local:/home/claudecode/.local/node/node-v24.22.2-linux-x64/bin:$PATH" "$TW/bin/konstant" board start >> "$EP/ensure.log" 2>&1; }
    echo "$(date -Is) ensure: ENDPOINT FLIP to proxy:8896 (canary GREEN, toml+sync+board, quiescent)" >> "$EP/ensure.log"
    fi
  fi
fi
# STALE-CODE guard v2 (0.1.0 doctrine carried over): a pool with ANY in-flight episode
# is untouchable; drift + busy => ALERT-only; kill+refire drift only when QUIESCENT.
if ! dead "$EP/campaign.pid"; then
  pid=$(cat "$EP/campaign.pid")
  sha_now=$(git -C /home/claudecode/bench-pro rev-parse HEAD 2>/dev/null)
  sha_run=$(cat "$EP/campaign.sha" 2>/dev/null)
  if [ "$sha_run" != "$sha_now" ]; then
    if pgrep -f "$TW.*[t]ask run" >/dev/null; then
      echo "$(date -Is) ensure: sha drift (run=${sha_run:-none} now=${sha_now:0:8}) but pid=$pid has IN-FLIGHT episodes — ALERT ONLY, not touching" >> "$EP/ensure.log"
    else
      echo "$(date -Is) ensure: stale pool pid=$pid sha=${sha_run:-none} != HEAD=${sha_now:0:8}, QUIESCENT — kill+refire" >> "$EP/ensure.log"
      kill -TERM "$pid" 2>/dev/null; sleep 3
    fi
  fi
fi
if [ ! -f "$EP/.budget_stopped" ] && [ ! -f "$EP/.gate_blocked" ] && [ "$(rows "$ROWS")" -lt "$TARGET" ] && dead "$EP/campaign.pid"; then
  mkdir -p "$EP"
  # 3<&- closes the inherited cron-flock fd (0.1.0 lesson: an un-closed fd 3 silently
  # disabled every later tick for hours); the runner writes its own campaign.pid.
  TOKENV=""
  # launch env keys off the TOML STATE (agreement by construction): env only if
  # the twin endpoint actually points at the proxy (canary-gated flip landed).
  if grep -q "127.0.0.1:8896" "$TW/konstant.toml" 2>/dev/null; then TOKENV="KONSTANT_PROXY_PORT=8896 KONSTANT_TOKENS_ROOT=$EP/_tokens"; fi
  env KONSTANT_WS="$TW" $TOKENV \
    setsid nohup "$VENV" -m benchpro.konstant_campaign --ep-root "$EP" $SUBSET_ARG 3<&- >> "$EP/campaign.log" 2>&1 &
  echo "$(date -Is) ensure: launched konstant-on-flash-v020 campaign rows=$(rows "$ROWS")" >> "$EP/ensure.log"
fi
# deliverable protection: mirror v020 rows into the git backup (own file name).
BK=/home/claudecode/repo_analasys/.audits/202611191346-bench-pro/out/results-backup
mkdir -p "$BK"
cp -f "$ROWS" "$BK/konstant-on-flash-v020.rows.jsonl" 2>/dev/null
git -C /home/claudecode/repo_analasys add -A "$BK" 2>/dev/null
if ! git -C /home/claudecode/repo_analasys diff --cached --quiet 2>/dev/null; then
  git -C /home/claudecode/repo_analasys -c user.name="orchestrator (12710)" -c user.email="orchestrator@agent-town.local" \
    commit -q -m "chore(bench-pro): guard-copy konstant-on flash v020 rows (MC 12710)" 2>/dev/null
fi
