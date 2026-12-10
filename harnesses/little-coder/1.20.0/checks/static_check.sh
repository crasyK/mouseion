#!/usr/bin/env bash
# Static check of the little-coder 1.20.0 rebuild against the original, offline.
#
#   checks/static_check.sh <little-coder package dir> [<work dir>]
#
# <little-coder package dir>: an install of little-coder@1.20.0 (npm; its own pi 0.83.0 under
# node_modules/@earendil-works/pi-coding-agent), i.e. the directory holding AGENTS.md and .pi/extensions.
# 1. harness.yaml is what build_yaml.py writes from the package's AGENTS.md (prompt byte for byte).
# 2. Each scenario (scenarios/*.json) runs the original: pi --mode rpc with all 31 extensions, spawned as the
#    Harbor adapter spawns it (capture.py), against a scripted mock endpoint on 127.0.0.1; every other connection is
#    refused (block.mjs); ShellSession's proxy requests are answered with canned text. The requests pi sends
#    (startup probes included) become a recording in the proxy's format (to_rec.py), which run.ts replays.
# 3. A one-byte change in a recorded request must make the replay fail.
# No model-chosen command runs: in TB mode ShellSession only asks the adapter, which here is capture.py.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENTRY="$(dirname "$HERE")"
ROOT="$(cd "$ENTRY/../../.." && pwd)"
PKG="${1:?usage: static_check.sh <little-coder package dir> [work dir]}"
WORK="${2:-$(mktemp -d)}"
mkdir -p "$WORK"
fail=0

if python3 -I "$HERE/build_yaml.py" "$PKG/AGENTS.md" --check; then echo "OK   harness.yaml from AGENTS.md"; else echo "FAIL harness.yaml"; fail=1; fi

for s in "$HERE"/scenarios/*.json; do
  name="$(basename "$s" .json)"
  out="$WORK/$name"
  rm -rf "$out"
  LC_PKG="$PKG" python3 -I "$HERE/capture.py" "$s" "$out" > "$out.capture.txt" 2>&1 || true
  python3 -I "$HERE/to_rec.py" "$out/requests.jsonl" "$out.jsonl"
  if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$out.jsonl" --report "$out.report.txt" > /dev/null 2>&1); then
    echo "OK   $name: $(tail -1 "$out.report.txt") [$(cat "$out.capture.txt" | tr '\n' ' ')]"
  else
    echo "FAIL $name"; sed 's/^/     /' "$out.report.txt" | grep -v "identical, same bytes" | head -40; fail=1
  fi
done

# One byte changed in the last request of the first scenario: a "z" in the model id becomes "y".
first="$(ls "$HERE"/scenarios/*.json | head -1)"; first="$WORK/$(basename "$first" .json)"
python3 -I - "$first.jsonl" "$WORK/changed.jsonl" <<'EOF'
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1])]
i = max(k for k, l in enumerate(lines) if l["method"] == "POST")
t = lines[i]["req_text"]
j = t.index('"z-ai/')
lines[i]["req_text"] = t[:j + 1] + "y" + t[j + 2:]
open(sys.argv[2], "w").write("".join(json.dumps(l) + "\n" for l in lines))
EOF
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$WORK/changed.jsonl" > "$WORK/changed.report.txt" 2>&1); then
  echo "FAIL a one-byte change went unnoticed"; fail=1
else
  echo "OK   one-byte change caught: $(grep -m1 differences "$WORK/changed.report.txt")"
fi

if [ "$fail" = 0 ]; then echo "ALL OK"; else echo "SOME CHECKS FAILED"; fi
exit "$fail"
