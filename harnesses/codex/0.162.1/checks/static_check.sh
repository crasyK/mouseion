#!/usr/bin/env bash
# The Codex 0.162.1 static check: the shipped binary's own requests, offline, replayed through the rebuild.
#
#   harnesses/codex/0.162.1/checks/static_check.sh <codex binary> <scratch dir>
#
# <codex binary>: vendor/x86_64-unknown-linux-musl/bin/codex from @openai/codex@0.162.1-linux-x64 (sha256 below).
# Builds netjail (tools/netjail/netjail.c) and the runner (cargo build --release -j 4), runs every
# scenario through capture.py (Codex in the jail → a test instance of proxy/recorder.py → kit_stub.py, all on
# 127.0.0.1), replays each recording, then the telemetry comparison, the one-byte change and the synthetic recordings.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
CODEX=$1; S=$2
mkdir -p "$S"
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
want=628e35487d888a28f0427fc37501da529dd3d81fcbad7a2c3421c1e8670d92e1
got=$(sha256sum "$CODEX" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "codex binary sha256 $got (want $want)"; exit 1; }
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
(cd "$ENTRY" && cargo build --release -j 4 -q) || { bad "cargo build"; exit 1; }
RUN="$ENTRY/target/release/codex-rebuild"
verdict() {  # <recording> <expected token verdict prefix> <expected wire prefix>
  out=$("$RUN" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT)'); wire=$(echo "$out" | grep -E '^WIRE')
  echo "  $tok | ${wire:0:45}"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
}
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$CODEX" "$S/netjail" "$f" "$S" | grep -v "jail log"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  out=$("$RUN" replay "$rec")
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  echo "$out" | grep -q "identical JSON (bytes differ" && bad "$name: a request is identical only as JSON"
  # nothing outside loopback in the jail log but refused DNS lookups (plugin sync: github.com, chatgpt.com)
  grep -v "REFUSED dns query for '\(github.com\|api.github.com\|chatgpt.com\|github.com\..*\)'\|dns socket, allowed\|child exited" "$S/$name/jail.log" | grep . && bad "$name: jail log has other entries"
done
say "== telemetry: the same scenario without analytics.enabled = false"
sed 's/"s1-basic"/"s1-telemetry-on"/' "$HERE/scenarios/s1-basic.json" > "$S/s1-telemetry-on.json"
python3 -I "$HERE/capture.py" "$CODEX" "$S/netjail" "$S/s1-telemetry-on.json" "$S" --config telemetry-on | grep -v "jail log"
verdict "$S/s1-telemetry-on/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
python3 -I - "$S" <<'PY' || fail=1
import json, re, sys
S = sys.argv[1]
def reqs(n): return [json.loads(json.loads(l)["req_text"]) for l in open(f"{S}/{n}/recording.jsonl").read().split("\n") if l.strip()]
def model_bytes(r):
    s = json.dumps({"input": r["input"], "tools": r["tools"], "reasoning": r["reasoning"]}, ensure_ascii=False)
    s = re.sub(r"(msg|fco)_[0-9a-f-]{36}", "ID", s); s = re.sub(r"(rs|msg|fc)_[0-9a-f]{32}_\d+", "ID", s)
    return re.sub(r"Chunk ID: [0-9a-f]{6}", "C", s).replace("s1-telemetry-on", "s1-basic")
a, b = reqs("s1-basic"), reqs("s1-telemetry-on")
same = len(a) == len(b) and all(model_bytes(x) == model_bytes(y) for x, y in zip(a, b))
flags = [json.loads(r["client_metadata"]["x-codex-turn-metadata"])["analytics_enabled"] for r in (a[0], b[0])]
ab = [("ab.chatgpt.com" in open(f"{S}/{n}/jail.log").read()) for n in ("s1-basic", "s1-telemetry-on")]
print(f"  input, tools, reasoning equal: {same}; analytics_enabled off/on: {flags}; ab.chatgpt.com tried off/on: {ab}")
sys.exit(0 if same and flags == [False, True] and ab == [False, True] else 1)
PY
say "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$("$RUN" replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q '^turn 2 (seq 2): 1 differences' && echo "$out" | grep -q 'input\[6\].arguments' || bad "the one-byte change was not caught at request 2, input[6].arguments"
verdict "$S/synthetic-cut/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
out=$("$RUN" replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not a model|^WIRE"
echo "$out" | grep -q "^WIRE: 1 recorded request(s) the copy doesn't send" || bad "the extra request was not reported"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
