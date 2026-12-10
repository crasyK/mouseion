#!/usr/bin/env bash
# Static check of the Qwen Code 0.25.2 rebuild against Qwen's own code, offline.
#   checks/static_check.sh <npm package dir (@qwen-code/qwen-code@0.25.2 unpacked, sha256 of the tarball
#                           4ff46c2e249b41cf342b14d83b31cae24b0ddd57f77bcbabfeb396241738cf25)> <scratch dir>
# 1. checks/drive.sh runs every scenario through Qwen's shipped cli.js (Harbor's argv, scratch HOME and cwd, every
#    socket blocked, the scripted model of model-preload.mjs) and writes a recording in the proxy's format.
# 2. harness.yaml and extraction.yaml are rebuilt from those renders (build_yaml.py --out) and must equal the files of
#    record: every text the model reads is Qwen's, with only the placeholders put back.
# 3. run.ts replays each recording: every request the copy builds must be Qwen's, byte for byte.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must show in the
#    wire verdict. 5. Nothing but the loopback model was reached.
set -uo pipefail
PKG=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  "$HERE/drive.sh" "$PKG" "$f" "$OUT/$s" || true
  grep -q "^exit=0$" "$OUT/$s/stdout.txt" || { echo "$s: Qwen exited abnormally ($(tail -1 "$OUT/$s/stdout.txt"))"; fails=$((fails+1)); }
done
mkdir -p "$OUT/yaml"
(cd "$ROOT" && "$TOP/.venv/bin/python" "$HERE/build_yaml.py" "$OUT/s1" "$OUT/s5-git" "$OUT/s2-compact" "$OUT/s10-deferred" --out "$OUT/yaml" > /dev/null) \
  || { echo "build_yaml: a template doesn't give Qwen's bytes back"; fails=$((fails+1)); }
for y in harness.yaml extraction.yaml; do
  if cmp -s "$OUT/yaml/$y" "$ENTRY/$y"; then echo "$y: equal to the file rebuilt from Qwen's renders"
  else echo "$y: DIFFERS from the file rebuilt from Qwen's renders (diff $OUT/yaml/$y $ENTRY/$y)"; fails=$((fails+1)); fi
done
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt" || echo "no verdict (see $OUT/$s.report.txt)")
  n=$(grep -c "same bytes" "$OUT/$s.report.txt")
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: $verdict"; fails=$((fails+1));;
  esac
done
python3 -I - "$OUT/s1/recording.jsonl" "$OUT/s1-onebyte.jsonl" "$OUT/s1-probe.jsonl" <<'PY'
import json, sys
src, dst, probe = sys.argv[1:4]
lines = open(src).read().split("\n")
out, done = [], False
for line in lines:
    if line and not done:
        e = json.loads(line)
        t = e.get("req_text", "")
        i = t.find('cat notes.txt\\",\\"description')
        if e.get("url_path") == "/v1/chat/completions" and i >= 0:
            e["req_text"] = t[:i] + "C" + t[i + 1:]
            line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out))
extra = {"seq": 99, "ts": 0, "method": "GET", "path": "/models", "url_path": "/v1/models", "req_headers": {}, "req_text": "", "status": 200, "resp_headers": {}, "resp_text": "{}"}
open(probe, "w").write("\n".join([l for l in lines if l] + [json.dumps(extra)]) + "\n")
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"); $(grep -m1 '\$\.' "$OUT/s1-onebyte.report.txt" | cut -c1-90)...)"
fi
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-probe.jsonl" > "$OUT/s1-probe.report.txt" 2>&1); then
  echo "unsent request: NOT reported"; fails=$((fails+1))
else
  echo "unsent request: reported ($(grep '^WIRE' "$OUT/s1-probe.report.txt"))"
fi
other=$(cat "$OUT"/*/recording.jsonl.side.jsonl 2>/dev/null | python3 -I -c "
import json, sys
seen = set()
for l in sys.stdin:
    e = json.loads(l); seen.add(e.get('url') or e.get('arg'))
print(', '.join(sorted(seen)))")
echo "blocked (never reached): $other"
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
