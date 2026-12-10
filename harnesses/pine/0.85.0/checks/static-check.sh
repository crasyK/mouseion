#!/usr/bin/env bash
# The static check of the pine 0.85.0 rebuild, without any model or endpoint:
#  1. pine's own code (npm @pmndre/pine 0.85.0, installed with --ignore-scripts into $INSTALL) runs the scenarios of
#     checks/drive.mjs in-process with every TCP socket refused and a mock transport, and writes a recording in the
#     proxy's format plus the world (world.json) the run wrapper exports;
#  2. the rebuild replays it (TOKEN-IDENTICAL expected);
#  3. a copy with one byte changed in one recorded request must fail (NOT TOKEN-IDENTICAL).
# Usage: checks/static-check.sh <install-dir> <work-dir>    (Node 24 or later for pine; tsx from mouseion's node_modules)
#   install-dir: npm install --ignore-scripts @pmndre/pine@0.85.0 done there (package-lock: runs/2026-12-10-pine-rec1/image/)
set -euo pipefail
INSTALL=$1
WORK=$2
HERE=$(cd "$(dirname "$0")/.." && pwd)
MOUSEION=$(cd "$HERE/../../.." && pwd)
TZ=UTC node "$HERE/checks/drive.mjs" "$INSTALL" "$WORK/run" all
cd "$MOUSEION"
node --import tsx "$HERE/run.ts" replay "$WORK/run/recording.jsonl" --report "$WORK/replay.txt" >/dev/null || true
tail -1 "$WORK/replay.txt"
mkdir -p "$WORK/mutated"
cp "$WORK/run/world.json" "$WORK/mutated/world.json"
python3 -I - "$WORK/run/recording.jsonl" "$WORK/mutated/recording.jsonl" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
lines = [json.loads(l) for l in open(src) if l.strip()]
chat = [e for e in lines if e["path"].endswith("/chat/completions")]
e = chat[len(chat) // 2]
i = e["req_text"].index("pine")
e["req_text"] = e["req_text"][:i] + "Pine" + e["req_text"][i + 4:]   # one byte: p -> P
open(dst, "w").write("".join(json.dumps(x) + "\n" for x in lines))
print(f"mutated seq {e['seq']} at offset {i}")
PY
if node --import tsx "$HERE/run.ts" replay "$WORK/mutated/recording.jsonl" --report "$WORK/mutated.txt" >/dev/null; then
  echo "FAIL: the one-byte change was not caught"; exit 1
fi
tail -1 "$WORK/mutated.txt"
