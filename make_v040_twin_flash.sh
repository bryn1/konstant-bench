#!/usr/bin/env bash
# FRESH v0.4.0 ON-twin per DeepSWE board — flash side. Same law as the ornith
# recipe (make_v040_twin.sh, e637ef7): fresh workspace+memory per board, cold
# start disclosed per pass; source = clean v0.4.0 tag worktree (tree 2965e4be…,
# NEVER HEAD). Deltas from the ornith recipe are ONLY: lane model, lane BASE =
# the token proxy (attribution flows for the ON arm too — the lead's addendum:
# token+time mandatory BOTH arms), bin-local source twin, board port range.
set -euo pipefail
TWIN="${1:?usage: $0 <twin e.g. flash-O1> <board-port e.g. 8596>}"
PORT="${2:?usage: $0 <twin> <board-port>}"
SRC=/tmp/k040-src
BASE=http://172.17.0.1:8897/v1   # the running proxy's bind (host-reachable too);
                                 # LAN-bind needs a second instance — see 61040f5 note
MODEL=qwen3.8-flash-next
ROOT=/home/claudecode/bench-pro-konstant
[ -d "$SRC/src/konstant" ] || { echo "missing tag worktree $SRC (git -C ~/konstant-src worktree add /tmp/k040-src v0.4.0)" >&2; exit 1; }
[ -d "$ROOT/$TWIN" ] && { echo "refusing: $ROOT/$TWIN exists (fresh-per-board law: retire, never reuse)" >&2; exit 1; }
rsync -a --exclude='.git/' --exclude='.github/' --exclude='__pycache__/' \
      --exclude='dist/' --exclude='*.egg-info/' "$SRC/" "$ROOT/$TWIN/"
cp -a "$ROOT/flash_v030/bin-local" "$ROOT/$TWIN/bin-local"
( cd "$ROOT/$TWIN" && PATH="$PWD/bin-local:$PATH" ./install.sh --port "$PORT" --yes >/tmp/${TWIN}-install.log 2>&1 )
python3 - "$ROOT/$TWIN/konstant.toml" "$BASE" "$MODEL" <<PYEOF
from pathlib import Path
import sys
p = Path(sys.argv[1]); s = p.read_text()
assert "\n[permissions]" in s and "name = \"dsh\"" not in s.split("[harness]")[1].split("[permissions]")[0].replace("# name", "")
block = ('name = "dsh"\nmodel = "%s"\n\n[harness.endpoint]\nbase_url = "%s"\n\n[permissions]'
         % (sys.argv[3], sys.argv[2]))
p.write_text(s.replace("\n[permissions]", "\n" + block, 1))
PYEOF
( cd "$ROOT/$TWIN" && PATH="$PWD/bin-local:$PATH" ./bin/konstant agents sync >/dev/null )
"$ROOT/$TWIN/.venv/bin/python" -c "import konstant; assert konstant.__version__=='0.4.0', konstant.__version__; print('twin import: 0.4.0 OK')"
/home/claudecode/bench-pro/.venv-swe/bin/python - "$ROOT/$TWIN" <<'PYEOF'
import sys, tomllib
from pathlib import Path
ws = Path(sys.argv[1])
d = tomllib.load((ws / "konstant.toml").open("rb"))
assert d["harness"]["name"] == "dsh" and d["harness"]["endpoint"]["base_url"], d["harness"]
patch = (ws / ".dsh" / "konstant.patch.yml").read_text()
assert "baseURL:" in patch and "konstant-memory" in patch, "lane/memory surface missing"
print("surfaces: toml+harness OK; .dsh/konstant.patch.yml baseURL+memory-mount OK "
      "(session twin untouched by design; fresh var/ = cold memory — witness locus: "
      "var/board.db memory_writes, 0.4.0 source-read)")
PYEOF
echo "TWIN-OK $TWIN port=$PORT lane=$MODEL via-proxy"
