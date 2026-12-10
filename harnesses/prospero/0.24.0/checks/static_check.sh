#!/usr/bin/env bash
# Static check of the Prospero 0.24.0 rebuild, offline.
#
#   checks/static_check.sh [<work dir>]
#
# 1. harness.yaml is what build_yaml.py writes from the system prompt and tool list Prospero itself sent
#    (research/prospero-versions/).
# 2. Each capture (captures/s*.jsonl with its world log) replays token-, byte- and wire-identical. The captures are
#    the real binary, `prospero run` in a container with no network, against a scripted endpoint (pc/fakeprov.py,
#    scenarios/*.json): pc/capture.sh on the PC, then to_rec.py and to_world.py. They cover shell results (exit
#    codes, stderr, a 24 KiB output), read/grep/glob/write/todo_write results, the argument check, an unknown tool,
#    malformed and repairable arguments, the repeat guard, the todo reminder and the stop, length, empty and todo
#    nudges.
# 3. A one-byte change in a recorded request must make the replay fail.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENTRY="$(dirname "$HERE")"
ROOT="$(cd "$ENTRY/../../.." && pwd)"
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
WORK="${1:-$(mktemp -d)}"
mkdir -p "$WORK"
fail=0

if python3 -I "$HERE/build_yaml.py" --check > /dev/null; then echo "OK   harness.yaml from build_yaml.py"; else echo "FAIL harness.yaml"; fail=1; fi

for rec in "$HERE"/captures/s*.jsonl; do
  case "$rec" in *.world.jsonl) continue;; esac
  name="$(basename "$rec" .jsonl)"
  if "$PY" "$ENTRY/run.py" replay "$rec" --world "${rec%.jsonl}.world.jsonl" --report "$WORK/$name.report.txt" > /dev/null 2>&1 \
     && grep -q "also byte-identical" "$WORK/$name.report.txt" \
     && ! grep -q "identical JSON" "$WORK/$name.report.txt"; then
    echo "OK   $name: $(grep -E '^TOKEN' "$WORK/$name.report.txt"); $(grep -E '^WIRE' "$WORK/$name.report.txt")"
  else
    echo "FAIL $name"; grep -v "identical, same bytes" "$WORK/$name.report.txt" | sed 's/^/     /' | head -40; fail=1
  fi
done

# One byte changed in the last chat request of s1: a "z" in the model id becomes "y".
"$PY" -I - "$HERE/captures/s1.jsonl" "$WORK/changed.jsonl" <<'PYEOF'
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1])]
i = max(k for k, l in enumerate(lines) if l["method"] == "POST")
t = lines[i]["req_text"]
j = t.index('"z-ai/')
lines[i]["req_text"] = t[:j + 1] + "y" + t[j + 2:]
open(sys.argv[2], "w").write("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines))
PYEOF
if "$PY" "$ENTRY/run.py" replay "$WORK/changed.jsonl" --world "$HERE/captures/s1.world.jsonl" > "$WORK/changed.report.txt" 2>&1; then
  echo "FAIL a one-byte change went unnoticed"; fail=1
else
  echo "OK   one-byte change caught: $(grep -m1 differences "$WORK/changed.report.txt")"
fi

if [ "$fail" = 0 ]; then echo "ALL OK"; else echo "SOME CHECKS FAILED"; fi
exit "$fail"
