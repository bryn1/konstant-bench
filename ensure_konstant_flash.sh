#!/usr/bin/env bash
# Self-heal for the MC 12710 S3 full-konstant ON campaign (flash-next, Lane E).
# Modeled on ensure_bench3090.sh: cron */5 + @reboot (flock-wrapped there), relaunch via
# pidfile while dead AND terminal rows < TARGET; never past a budget stop (.budget_stopped
# = deterministic first-N is the agreed partial). Resume-safe: the runner skips terminal
# rows and per-instance flocks prevent double-runs; the S1 smoke is left alone by the
# runner's own smoke-inflight detection (smoke.pid + cmdline), so NO lock here is needed.
# Rows mirror into the git-tracked audit backup (same dir + author as ensure_bench3090.sh).
cd /home/claudecode/bench-pro || exit 1
VENV=/home/claudecode/bench-pro/.venv-swe/bin/python
EP=results/konstant_on/flash
ROWS=$EP/rows.jsonl
TARGET=50
dead(){ ! kill -0 "$(cat "$1" 2>/dev/null)" 2>/dev/null; }
rows(){ [ -f "$1" ] && grep -c . "$1" 2>/dev/null || echo 0; }
# Tick heartbeat (lead 2026-11-21: ticks must be VISIBLE — the fd-leak incident made
# them silently die for hours): one line per executed tick, always.
echo "$(date -Is) ensure: tick rows=$(rows "$ROWS") pool=$(cat "$EP/campaign.pid" 2>/dev/null || echo none)$(dead "$EP/campaign.pid" && echo ' [dead]' || echo ' [alive]')" >> "$EP/ensure.log"
# STALE-CODE guard v2 (lead correction 2026-11-21 17:12, binding): kill-on-any-drift was
# a DEATH LOOP — any hygiene commit advances HEAD and every tick then destroys in-flight
# episodes. New law: a pool with ANY running episode is untouchable (the no-restart
# rule's whole point). On sha drift with a BUSY pool: ALERT-only, leave it alone.
# kill+refire drift only at a QUIESCENT point (zero task-runs in flight). Launch-time
# stamping stays (campaign.sha); campaign code itself is untouched during the sweep.
if ! dead "$EP/campaign.pid"; then
  pid=$(cat "$EP/campaign.pid")
  sha_now=$(git -C /home/claudecode/bench-pro rev-parse HEAD 2>/dev/null)
  sha_run=$(cat "$EP/campaign.sha" 2>/dev/null)
  if [ "$sha_run" != "$sha_now" ]; then
    if pgrep -f "[k]onstant task run" >/dev/null; then
      echo "$(date -Is) ensure: sha drift (run=${sha_run:-none} now=${sha_now:0:8}) but pid=$pid has IN-FLIGHT episodes — ALERT ONLY, not touching" >> "$EP/ensure.log"
    else
      echo "$(date -Is) ensure: stale pool pid=$pid sha=${sha_run:-none} != HEAD=${sha_now:0:8}, QUIESCENT — kill+refire" >> "$EP/ensure.log"
      kill -TERM "$pid" 2>/dev/null; sleep 3
    fi
  fi
fi
if [ ! -f "$EP/.budget_stopped" ] && [ ! -f "$EP/.gate_blocked" ] && [ "$(rows "$ROWS")" -lt "$TARGET" ] && dead "$EP/campaign.pid"; then
  # The runner writes campaign.pid with ITS OWN pid (verified singleton at startup);
  # echoing $! here would record the setsid wrapper and race that check — do not.
  # 3<&- : CLOSE the inherited cron-flock fd — proven live 17:28: an un-closed fd 3
  # made the launched campaign hold .ensure-konstant-flash.lock FOREVER, silently
  # skipping every later tick (guard + refire + mirror all dead until pool exit).
  setsid nohup "$VENV" -m benchpro.konstant_campaign 3<&- >> "$EP/campaign.log" 2>&1 &
  echo "$(date -Is) ensure: launched konstant-on-flash campaign rows=$(rows "$ROWS")" >> "$EP/ensure.log"
fi
# deliverable protection: mirror ON rows into the git backup; commit ONLY if changed.
BK=/home/claudecode/repo_analasys/.audits/202611191346-bench-pro/out/results-backup
mkdir -p "$BK"
cp -f "$ROWS" "$BK/konstant-on-flash.rows.jsonl" 2>/dev/null
git -C /home/claudecode/repo_analasys add -A "$BK" 2>/dev/null
if ! git -C /home/claudecode/repo_analasys diff --cached --quiet 2>/dev/null; then
  git -C /home/claudecode/repo_analasys -c user.name="orchestrator (12710)" -c user.email="orchestrator@agent-town.local" \
    commit -q -m "chore(bench-pro): guard-copy konstant-on flash rows (MC 12710)" 2>/dev/null
fi
