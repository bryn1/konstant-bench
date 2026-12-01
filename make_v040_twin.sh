#!/usr/bin/env bash
# FRESH v0.4.0 ON-twin per DeepSWE board (ruling B: fresh workspace+memory per board,
# cold-start disclosed per pass). Recipe proven live 2026-11-29 on ornith-v040.
# Source: clean v0.4.0 tag worktree (tree 2965e4be…, NEVER HEAD; rebuild if absent:
#   git -C ~/konstant-src worktree add /tmp/k040-src v0.4.0).
# bin-local (stock-dsh launcher, K-01 law) is copied from the retired-era twin.
# After this: lane swap to the token proxy via benchpro.gpu3090_tokens.swap_toml
# (BOTH konstant.toml and .dsh/konstant.patch.yml — file-identity clause: the phase
# authority is .dsh/konstant.patch.yml's baseURL:; konstant-session.patch.yml is
# per-tick scratch and must NEVER be edited as a lane).
set -euo pipefail
TWIN="${1:?usage: $0 <twin-name e.g. ornith-O1> <board-port e.g. 8497>}"
PORT="${2:?usage: $0 <twin-name> <board-port>}"
SRC=/tmp/k040-src
BASE=http://192.168.5.230:8090/v1
ROOT=/home/claudecode/bench-pro-konstant
[ -d "$SRC/src/konstant" ] || { echo "missing tag worktree $SRC" >&2; exit 1; }
[ -d "$ROOT/$TWIN" ] && { echo "refusing: $ROOT/$TWIN exists (fresh-per-board law: retire, never reuse)" >&2; exit 1; }
rsync -a --exclude='.git/' --exclude='.github/' --exclude='__pycache__/' \
      --exclude='dist/' --exclude='*.egg-info/' "$SRC/" "$ROOT/$TWIN/"
cp -a "$ROOT/.ornith-1.5-35b-a3b.retired-0.2.0-era/bin-local" "$ROOT/$TWIN/bin-local"
( cd "$ROOT/$TWIN" && PATH="$PWD/bin-local:$PATH" ./install.sh --port "$PORT" --yes >/tmp/${TWIN}-install.log 2>&1 )
# dsh harness + lane written INTO the shipped [harness] block (declare-once: appending
# a second [harness] is a TOML 'declare twice' error — live-lesson 2026-11-29)
python3 - "$ROOT/$TWIN/konstant.toml" "$BASE" <<PYEOF
from pathlib import Path
import sys
p = Path(sys.argv[1]); s = p.read_text()
assert "\n[permissions]" in s and "name = \"dsh\"" not in s.split("[harness]")[1].split("[permissions]")[0].replace("# name", "")
block = ('name = "dsh"\nmodel = "ornith-1.5-35b-a3b"\n\n[harness.endpoint]\n'
         f'base_url = "{sys.argv[2]}"\n\n[permissions]')
p.write_text(s.replace("\n[permissions]", "\n" + block, 1))
PYEOF
( cd "$ROOT/$TWIN" && PATH="$PWD/bin-local:$PATH" ./bin/konstant agents sync >/dev/null )
# VERIFY (all instruments, file-identity clause):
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
      "(session twin untouched by design; fresh var/ = cold memory)")
PYEOF
echo "TWIN-OK $TWIN port=$PORT"
