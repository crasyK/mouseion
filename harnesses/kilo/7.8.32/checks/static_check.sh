#!/usr/bin/env bash
# The Kilo CLI 7.8.32 static check: the shipped binary's own requests, offline, replayed through the rebuild.
#
#   harnesses/kilo/7.8.32/checks/static_check.sh <kilo binary> <scratch dir>
#
# <kilo binary>: package/bin/kilo from npm @kilocode/cli-linux-x64@7.8.32 (tarball shasum
# 565165512c56c3d94d20c915dc97d2203da92436; the binary's sha256 below), unpatched. Builds netjail
# (tools/netjail/netjail.c), regenerates harness.yaml/title.yaml (round trip), runs every scenario
# through capture.py (Kilo in the jail → a test instance of proxy/recorder.py → kit_stub.py, all on 127.0.0.1),
# replays each recording, compares the model bytes with telemetry off and on, then the one-byte change and the
# synthetic recordings (tamper.py). Scenarios with `"clock": true` run Kilo with clockstep.so (built here from
# clockstep.c) preloaded, so the stub can step its wall clock back (NOTES.md gap 16). Prints ALL OK or what failed.
#
# Needs a quiet machine (decision 22): whether Kilo sends its title before it exits is a race in Kilo itself (gap 7);
# under load s4-slowtitle and s5-title lost it. A scenario whose title line isn't as expected is captured and checked
# once more before the failure counts; every other check stays as strict.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
KILO=$(readlink -f "$1"); S=$(mkdir -p "$2" && cd "$2" && pwd)
fail=0; bad() { echo "FAIL: $*"; fail=1; }
want=474675d07e520067440df780a239f05bded6da2ae9b78bb2b5d2c2291ab03046
got=$(sha256sum "$KILO" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "kilo binary sha256 $got (want $want)"; exit 1; }
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
gcc -O2 -shared -fPIC -o "$S/clockstep.so" "$HERE/clockstep.c" -ldl 2>/dev/null || { bad "clockstep build"; exit 1; }
(cd "$MOUSEION" && "$TOP/.venv/bin/python" "$HERE/build_yaml.py") || bad "build_yaml.py"
replay() { (cd "$MOUSEION" && node --import tsx "$ENTRY/run.ts" replay "$1"); }
verdict() {  # <recording> <expected token verdict prefix> <expected wire prefix>
  out=$(replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT)'); wire=$(echo "$out" | grep -E '^WIRE'); ttl=$(echo "$out" | grep '^title:')
  echo "  $tok | ${wire:0:48} | ${ttl:0:70}"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences|stopped' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
  echo "$out" | grep -q "identical JSON (bytes differ" && bad "$1: a request is identical only as JSON"
}
scenario() {  # <scenario file>: capture and check one scenario
  f=$1; name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$KILO" "$S/netjail" "$f" "$S" | grep -v "jail log"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; return; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  # nothing outside loopback but refused DNS lookups of the catalogs and (telemetry on) PostHog
  grep -v "REFUSED dns query for '\(models.dev\|ai-gateway.kilo.ai\|us.i.posthog.com\)\(\.[a-z0-9-]*\.ts\.net\)\?'\|dns socket, allowed\|child exited" "$S/$name/jail.log" | grep . && bad "$name: jail log has other entries"
}
for f in "$HERE"/scenarios/*.json; do scenario "$f"; done
echo "== Kilo's store order after a clock step (gap 16): seen where the scenario steps the clock, nowhere else"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json); [ -f "$S/$name/recording.jsonl" ] || continue
  notes=$(replay "$S/$name/recording.jsonl" | grep "clock stepped back")
  if grep -q '"clock": true' "$f"; then [ -n "$notes" ] || bad "$name: the clock step left no trace in Kilo's order"
  else [ -z "$notes" ] || bad "$name: a clock step read from a scenario without one: $notes"; fi
done
expect_clock() {  # <scenario> <pattern in the replay's clock note>
  replay "$S/$1/recording.jsonl" | grep "clock stepped back" | grep -q "$2" && echo "  $1: $2" || bad "$1: no clock note with '$2'"
}
expect_clock s10-clock-parts "bash call_p3 sorted before its step start"
expect_clock s11-clock-message "the assistant message sorts before the user message"
expect_clock s12-clock-text "text, bash call_t1 sorted before its step start"
echo "== the title as each scenario expects it"
expect_title() {  # <scenario> <pattern in the replay's title line>; once more on a miss (Kilo's title race, see the top)
  replay "$S/$1/recording.jsonl" | grep -q "^title: .*$2" && return
  echo "  $1: title line lacks '$2' (Kilo's own race?): captured once more"
  scenario "$HERE/scenarios/$1.json"
  replay "$S/$1/recording.jsonl" | grep -q "^title: .*$2" || bad "$1: title line lacks '$2' (twice)"
}
expect_title s1-basic "exited before it sent the title"
expect_title s4-slowtitle "cut off as recorded"
expect_title s5-title "completed"
expect_title s7-short "wouldn't name the session"
echo "== telemetry off (s1-basic) and on (s5-title): the same main requests"
python3 -I - "$S" <<'PY' || fail=1
import json, re, sys
S = sys.argv[1]
def reqs(n):
    out = []
    for l in open(f"{S}/{n}/recording.jsonl").read().split("\n"):
        if not l.strip():
            continue
        t = json.loads(l)["req_text"]
        if "You are a title generator" in t:
            continue
        t = t.replace(f"/{n}/", "/SCEN/")
        out.append(re.sub(r"Message time: [0-9T:-]+Z", "Message time: T", t))
    return out
a, b = reqs("s1-basic"), reqs("s5-title")
same = len(a) == len(b) == 4 and a == b
print(f"  4 main requests byte-equal apart from paths and message time: {same}")
sys.exit(0 if same else 1)
PY
echo "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$(replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q '^main 2 (seq 2): 1 differences' && echo "$out" | grep -q 'tool_calls\[0\].function.arguments' \
  || bad "the one-byte change was not caught at main 2, tool_calls[0].function.arguments"
verdict "$S/synthetic-cut/recording.jsonl" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED ("
verdict "$S/synthetic-notitle/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
out=$(replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not a model|^TOKEN|^WIRE"
echo "$out" | grep -q "^WIRE: 1 recorded request(s) the copy doesn't send" && echo "$out" | grep -q "^TOKEN-IDENTICAL (" \
  || bad "the extra request was not reported as expected"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
