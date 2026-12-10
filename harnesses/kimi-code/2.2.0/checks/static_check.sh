#!/usr/bin/env bash
# Static check of the Kimi Code 2.2.0 rebuild against Kimi's own code, offline.
#   checks/static_check.sh <unpacked npm package @moonshot-ai/kimi-code@2.2.0, with node_modules (ws, qrcode)> <scratch dir>
# 1. checks/run_kimi.sh runs each scenario through Kimi's shipped dist/main.mjs as Harbor starts it, under
#    checks/driver.mjs (a scripted model in place of fetch, every socket blocked, shell commands faked), and writes a
#    recording in the proxy's format (main, compaction and subagent requests, retries, errors).
# 2. run.ts replays each recording: every request the copy builds must be Kimi's, byte for byte.
# 3. The research's two system-prompt renders (the board's, and git + AGENTS.md) must come out of the template.
# 4. A one-byte change in a recorded argument text must be caught.
set -uo pipefail
PKG=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
fails=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  "$HERE/run_kimi.sh" "$PKG" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  if ! grep -q '^exit=0' "$OUT/$s.driver.log" || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: Kimi's run failed (see $OUT/$s.driver.log, $OUT/$s/stdout.txt)"; fails=$((fails+1)); continue
  fi
  if grep -q '"refused-' "$OUT/$s/driver.jsonl"; then echo "$s: a command was refused (see $OUT/$s/driver.jsonl)"; fails=$((fails+1)); fi
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt")
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: $verdict (see $OUT/$s.report.txt)"; fails=$((fails+1));;
  esac
done
(cd "$ROOT" && node --import tsx "$HERE/prompt_check.ts") || fails=$((fails+1))
python3 -I - "$OUT/s1-basic/recording.jsonl" "$OUT/s1-onebyte.jsonl" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
out, done = [], False
for line in open(src).read().split("\n"):
    if line and not done:
        e = json.loads(line)
        t = e.get("req_text", "")
        i = t.find('ls -la #K:b1\\",')
        if e.get("url_path") == "/v1/chat/completions" and i >= 0:
            e["req_text"] = t[:i] + "L" + t[i + 1:]
            line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out))
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"); $(grep -m1 'arguments' "$OUT/s1-onebyte.report.txt" | cut -c1-120))"
fi
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
