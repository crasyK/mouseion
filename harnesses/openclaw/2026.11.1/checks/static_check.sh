#!/usr/bin/env bash
# Static check of the OpenClaw 2026.11.1 rebuild against OpenClaw's own code, offline.
#   checks/static_check.sh <npm install dir with node_modules/openclaw (npm install --ignore-scripts)> <scratch dir>
# Env: NONET (the seccomp launcher, built from research/openclaw-versions/drivers/nonet.c), NODE24 (a Node 24 bin dir).
# 1. checks/run_openclaw.sh runs each scenario through the published package as Harbor starts it (setup, config,
#    `openclaw agent --local --json --thinking high --agent main ...`), every process under nonet, its connections
#    to the proxy's address redirected to Mouseion's own recorder (proxy/recorder.py) in front of a scripted model
#    (checks/jail_model.py), and keeps the recording (model requests, retries, the finalization, embeddings).
#    One scenario at a time (OpenClaw starts dozens of workers; the homeserver runs a study).
# 2. run.ts replays each recording: every request the copy builds must be OpenClaw's, byte for byte.
# 3. The research's first request (research/openclaw-versions/, captured with every socket refused) must come out of
#    the file (prompt and tools).
# 4. A one-byte change in a recorded argument text, and one in the embeddings request, must be caught.
set -uo pipefail
INST=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
fails=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_openclaw.sh" "$INST" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: OpenClaw's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/agent.out)"; fails=$((fails+1)); continue
  fi
  if grep -q '"refused-connect"\|"refused-tls"' "$OUT/$s/driver.jsonl"; then
    echo "$s: OpenClaw tried another host (see $OUT/$s/driver.jsonl)"
  fi
  read -r -a RARGS <<< "$(python3 -I -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("replay", [])))' "$f")" || true
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" "${RARGS[@]}" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt")
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: ${verdict:-no verdict} (see $OUT/$s.report.txt)"; fails=$((fails+1));;
  esac
done
(cd "$ROOT" && node --import tsx "$HERE/research_check.ts") || fails=$((fails+1))
python3 -I - "$OUT/s1-basic/recording.jsonl" "$OUT/s1-onebyte.jsonl" "$OUT/s1-embbyte.jsonl" <<'PY'
import json, sys
src, dst, dst2 = sys.argv[1], sys.argv[2], sys.argv[3]
lines = open(src).read().split("\n")
def write(path, fn):
    out, done = [], False
    for line in lines:
        if line and not done:
            e = json.loads(line)
            new = fn(e)
            if new is not None:
                line, done = json.dumps(new), True
        out.append(line)
    open(path, "w").write("\n".join(out))
def onebyte(e):
    t = e.get("req_text", "")
    i = t.find("cat hello.txt\\\"}")
    if e.get("url_path") == "/v1/chat/completions" and i >= 0:
        e["req_text"] = t[:i] + "C" + t[i + 1:]
        return e
def embbyte(e):
    t = e.get("req_text", "")
    i = t.find("User Model")
    if e.get("url_path") == "/v1/embeddings" and i >= 0:
        e["req_text"] = t[:i] + "u" + t[i + 1:]
        return e
write(dst, onebyte)
write(dst2, embbyte)
PY
for x in onebyte embbyte; do
  if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-$x.jsonl" > "$OUT/s1-$x.report.txt" 2>&1); then
    echo "one-byte change ($x): NOT caught"; fails=$((fails+1))
  else
    echo "one-byte change ($x): caught ($(grep -m1 -E 'differences|embeddings \(seq' "$OUT/s1-$x.report.txt"); $(grep -m1 -E 'arguments|differs' "$OUT/s1-$x.report.txt" | cut -c1-110))"
  fi
done
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
