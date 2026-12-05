#!/bin/bash
# RETIRE-HEADER (desk-nod keepalive shape 2026-12-05, retirement law pre-baked):
#   WHO retires: the lead seat (MC 12928). WHEN: at campaign end — enumerate THIS SCRIPT PATH
#   (results/deepswe/ensure_relay_live.sh) and its crontab line (grep the path, never a prefix)
#   in the end-of-campaign retirement pass, same family as the RETIRED-W3 ensure lines.
# Purpose: the :8897 attribution relay died silently 2026-12-05 (window 02:34:22->07:44Z, cause
# unattributed) and silently voided two episodes born over it. This probe re-launches it with the
# EXACT known-good argv when the port is not LISTEN. One flock, one named log, no supervision
# loop (era-lesson: supervisor-loops die with the dead desk; cron is this host's ops muscle).
set -u
BP=/home/claudecode/bench-pro
LOG="$BP/results/deepswe/relay-ensure.log"
PORT="${RELAY_PORT:-8897}"   # RED-test hook: RELAY_PORT + PROBE_ONLY=1 exercise detection on a dead twin
exec 9>"$BP/results/deepswe/.ensure-relay.flock"
flock -n 9 || exit 0
# SELF-HEAL (2026-12-05): the sanctioned Lane-E recreate flow (MC 13114, owner go) restores a
# pre-recreate crontab snapshot and WIPED this keepalive line minutes after install (observed
# 09:06:31Z root REPLACE; line gone; relay died 09:11Z uncovered). Re-add our own line whenever
# absent — idempotent, path-named; other crontab content untouched.
if ! crontab -l 2>/dev/null | grep -qF "$BP/results/deepswe/ensure_relay_live.sh"; then
  { crontab -l 2>/dev/null; printf '%s\n' "*/5 * * * * $BP/results/deepswe/ensure_relay_live.sh  # MC12928 deepswep2 relay keepalive (RETIRE via script path at campaign end) SELF-HEALED"; } | crontab -
  echo "[$(date -u +%FT%TZ)] RELAY-ENSURE: crontab line was ABSENT -> re-armed" >> "$LOG"
fi
# ORPHAN-EPISODE LEG (2026-12-05, death-#2 lesson): an episode whose DRIVER died while its
# container still runs has no collector at close -> silent loss. Detect, log loud; recovery
# (void-sentinel + re-fire) is the lead seat's decision — cron never kills or writes rows.
for L in "$BP"/results/deepswe/manual-o-serial/*/.on.lock "$BP"/results/deepswe/manual-v/*/.pass.lock; do
  [ -d "$L" ] || continue
  # freshness: alert only for locks young enough to be a live episode (<12 h); era-held locks are older
  find "$L" -maxdepth 0 -mmin -720 2>/dev/null | grep -q . || continue
  if ! pgrep -f 'board_pass(_on)?\.sh' >/dev/null 2>&1; then
    echo "[$(date -u +%FT%TZ)] RELAY-ENSURE: ORPHAN? lock $L held but NO board_pass driver alive" >> "$LOG"
  fi
done
if ss -tln 2>/dev/null | grep -qE "LISTEN[[:space:]].*:${PORT}[[:space:]]"; then
  exit 0
fi
echo "[$(date -u +%FT%TZ)] RELAY-ENSURE: :$PORT not LISTEN -> relaunching" >> "$LOG"
[ "${PROBE_ONLY:-0}" = "1" ] && exit 0
setsid nohup bash -c "cd $BP && exec .venv/bin/python -m benchpro.token_proxy --port 8897 --bind 172.17.0.1 --upstream 192.168.5.223:8888 --tokens-root results/deepswe/_tokens" >> "$LOG" 2>&1 < /dev/null &
sleep 3
if ss -tln 2>/dev/null | grep -qE "LISTEN[[:space:]].*:8897[[:space:]]"; then
  echo "[$(date -u +%FT%TZ)] RELAY-ENSURE: restored OK" >> "$LOG"
else
  echo "[$(date -u +%FT%TZ)] RELAY-ENSURE: RELAUNCH FAILED (see $LOG above)" >> "$LOG"
fi
