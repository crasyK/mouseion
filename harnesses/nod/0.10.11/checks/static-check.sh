#!/usr/bin/env bash
# The static check of the Nod 0.10.11 rebuild, without any model or endpoint:
#  1. the rebuild replays the smoke's recording with its port log (TOKEN-IDENTICAL expected);
#  2. a copy with one byte changed in one recorded agent request must fail (NOT TOKEN-IDENTICAL).
# Nod's own offline drive (runs/2026-12-10-nod-rec1/record-nod.sh MODE=mock: Nod's server, Postgres and the
# workspace container on the gaming PC against driver/mock_model.mjs) needs Docker and is not part of this check.
# Usage: checks/static-check.sh <work-dir> [recording.jsonl]    (tsx from mouseion's node_modules)
set -euo pipefail
WORK=$1
HERE=$(cd "$(dirname "$0")/.." && pwd)
MOUSEION=$(cd "$HERE/../../.." && pwd)
REC=${2:-$MOUSEION/recordings/openrouter/nod-latest-email__j6l6LeD.jsonl}
cd "$MOUSEION"
mkdir -p "$WORK/mutated"
node --import tsx "$HERE/run.ts" replay "$REC" --report "$WORK/replay.txt" >/dev/null || true
tail -1 "$WORK/replay.txt"
cp "${REC%.jsonl}.world.jsonl" "$WORK/mutated/recording.world.jsonl"
python3 -I - "$REC" "$WORK/mutated/recording.jsonl" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
lines = [json.loads(l) for l in open(src) if l.strip()]
agent = [e for e in lines if e["path"].endswith("/chat/completions") and '"tools"' in (e.get("req_text") or "")]
e = agent[len(agent) // 2]
i = e["req_text"].index("Nod")
e["req_text"] = e["req_text"][:i] + "Mod" + e["req_text"][i + 3:]   # one byte: N -> M
open(dst, "w").write("".join(json.dumps(x) + "\n" for x in lines))
print(f"mutated seq {e['seq']} at offset {i}")
PY
if node --import tsx "$HERE/run.ts" replay "$WORK/mutated/recording.jsonl" --report "$WORK/mutated.txt" >/dev/null; then
  echo "FAIL: the one-byte change was not caught"; exit 1
fi
tail -1 "$WORK/mutated.txt"
