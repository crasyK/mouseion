#!/usr/bin/env bash
# Static check of the OpenCode 2.2.7 rebuild against OpenCode's own request path, offline.
#   checks/static_check.sh <opencode repo at v2.2.7 with deps (bun install --ignore-scripts)> <scratch dir>
# 1. checks/driver.ts runs each scenario through OpenCode's embedded server with a mock fetch (sockets blocked by
#    block.ts) and writes a recording in the proxy's format (main and title requests, retries, errors).
# 2. run.ts replays each recording: every request the copy builds must be OpenCode's, byte for byte.
# 3. A one-byte change in a recorded argument text must be caught.
# s4-alias: a call of `bash` runs as `shell` (the tool's `aliases`, Fausth 0.7.3; NOTES.md gap 3), identical since
# 2026-12-03 (it differed before).
set -uo pipefail
REPO=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
fails=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  HOME="$OUT/$s-home" timeout 300 bun --preload "$HERE/block.ts" "$HERE/driver.ts" "$REPO" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1 \
    || { echo "$s: driver failed (see $OUT/$s.driver.log)"; fails=$((fails+1)); continue; }
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt")
  case "$s:$verdict" in
    *:TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: $verdict (see $OUT/$s.report.txt)"; fails=$((fails+1));;
  esac
done
python3 -I - "$OUT/s1/recording.jsonl" "$OUT/s1-onebyte.jsonl" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
out, done = [], False
for line in open(src).read().split("\n"):
    if line and not done:
        e = json.loads(line)
        t = e.get("req_text", "")
        i = t.find('notes.txt\\",\\"offset')
        if e.get("url_path") == "/v1/chat/completions" and i >= 0:
            e["req_text"] = t[:i] + "N" + t[i + 1:]
            line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out))
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"))"
fi
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
