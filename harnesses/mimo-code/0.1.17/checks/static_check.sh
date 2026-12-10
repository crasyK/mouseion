#!/usr/bin/env bash
# The MiMo Code 0.1.17 static check: the released binary's own requests, offline, replayed through the rebuild.
#
#   harnesses/mimo-code/0.1.17/checks/static_check.sh <mimo binary> <scratch dir>
#
# <mimo binary>: `mimo` from the GitHub release asset v0.1.17/mimocode-linux-x64.tar.gz (archive sha256
# 0e08c70e20a67995f0da7ed32af28a8f3621e7269213db6f29fd26cb64cd52b0; the binary's sha256 below), unpatched. Builds
# netjail (tools/netjail/netjail.c), regenerates harness.yaml/title.yaml/writer.yaml (round trip),
# runs every scenario through capture.py (MiMo in the jail → a test instance of proxy/recorder.py → kit_stub.py, all
# on 127.0.0.1), replays each recording, compares the model bytes with analytics off and on, then the one-byte change
# and the synthetic recordings (tamper.py). Prints ALL OK or what failed.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
MIMO=$(readlink -f "$1"); S=$(mkdir -p "$2" && cd "$2" && pwd)
fail=0; bad() { echo "FAIL: $*"; fail=1; }
want=b896793575de00328f636440bfc06c5c8067bdd713410afca8c3de165e3dd3e4
got=$(sha256sum "$MIMO" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "mimo binary sha256 $got (want $want)"; exit 1; }
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
(cd "$MOUSEION" && "$TOP/.venv/bin/python" "$HERE/build_yaml.py") || bad "build_yaml.py"
replay() { (cd "$MOUSEION" && node --import tsx "$ENTRY/run.ts" replay "$1"); }
verdict() {  # <recording> <expected token verdict prefix> <expected wire prefix>
  out=$(replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT)'); wire=$(echo "$out" | grep -E '^WIRE'); ttl=$(echo "$out" | grep '^title:')
  echo "  $tok | ${wire:0:48} | ${ttl:0:60}"
  echo "$out" | grep '^checkpoint writer' | sed 's/^/    /'
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences|stopped|writer' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
  echo "$out" | grep -q "identical JSON (bytes differ" && bad "$1: a request is identical only as JSON"
}
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$MIMO" "$S/netjail" "$f" "$S" | grep -v "jail log"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  # nothing outside loopback but refused DNS lookups of models.dev and (analytics on) tracking.miui.com
  grep -v "REFUSED dns query for '\(models.dev\|tracking.miui.com\)\(\.[a-z0-9-]*\.ts\.net\)\?'\|dns socket, allowed\|child exited" "$S/$name/jail.log" | grep . && bad "$name: jail log has other entries"
done
echo "== what each scenario must show"
expect() {  # <scenario> <pattern in the replay's report>
  replay "$S/$1/recording.jsonl" | grep -q -- "$2" || bad "$1: report lacks '$2'"
}
expect s4-crash "ends the session as MiMo does (harness_end)"
expect s5-checkpoint "checkpoint writer 1: launched before main request 3; inherits 1 message(s) as recorded$"
expect s6-boundary "checkpoint writer 1: launched before main request 8; inherits 3 message(s) as recorded$"
expect s10-writers "checkpoint writer 2: launched before main request 7"
expect s8-slowtitle "^title: the launched run ended with host_end"
grep -q "tracking.miui.com" "$S/s11-analytics/jail.log" || bad "s11-analytics: no analytics attempt in the jail log"
grep -q "tracking.miui.com" "$S/s1-basic/jail.log" && bad "s1-basic: analytics attempted with MIMOCODE_ENABLE_ANALYSIS=false"
echo "== analytics off (s1-basic) and on (s11-analytics): the same model requests"
python3 -I - "$S" <<'PY' || fail=1
import json, re, sys
S = sys.argv[1]
def reqs(n):
    out = []
    for l in open(f"{S}/{n}/recording.jsonl").read().split("\n"):
        if l.strip():
            t = json.loads(l)["req_text"].replace(f"/{n}/", "/SCEN/")
            out.append(re.sub(r"ses_[A-Za-z0-9]+", "ses_X", t))
    return out
a, b = reqs("s1-basic"), reqs("s11-analytics")
same = len(a) == len(b) == 5 and a == b
print(f"  5 requests byte-equal apart from paths and session ids: {same}")
sys.exit(0 if same else 1)
PY
echo "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$(replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q '^main 2 (seq 3): 1 differences' && echo "$out" | grep -q 'tool_calls\[0\].function.arguments' \
  || bad "the one-byte change was not caught at main 2, tool_calls[0].function.arguments"
verdict "$S/synthetic-cut/recording.jsonl" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED ("
out=$(replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not a model|^TOKEN|^WIRE"
echo "$out" | grep -q "^WIRE: 1 recorded request(s) the copy doesn't send" && echo "$out" | grep -q "^TOKEN-IDENTICAL (" \
  || bad "the extra request was not reported as expected"
out=$(replay "$S/synthetic-writer-gap/recording.jsonl"); echo "$out" | grep -E "^writer 1 2 |^NOT"
echo "$out" | grep -qE "^NOT (TOKEN-)?IDENTICAL" && echo "$out" | grep -q "^writer 1 2 (seq [0-9]*): [0-9]* differences" \
  || bad "the writer gap was not reported at writer 1 request 2"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
