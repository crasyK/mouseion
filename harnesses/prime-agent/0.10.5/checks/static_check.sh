#!/usr/bin/env bash
# The Prime Agent 0.10.5 static check: the shipped binary's own requests, offline, replayed through the rebuild.
#
#   harnesses/prime-agent/0.10.5/checks/static_check.sh <release archive> <base home> <scratch dir>
#
# <release archive>: prime-agent-0.10.5-linux-x64.tar.gz from the GitHub release v0.10.5 (sha256 below; the
# executable inside is checked too). It is unpacked, unchanged, into <scratch>/x.
# <base home>: a home whose uv cache and ~/.local/bin (uv, python3.11) hold what Prime's kernel bootstrap installs
# (research/prime-agent-versions/README.md "The Python kernel"; filled once from PyPI and python-build-standalone).
# Builds netjail (tools/netjail/netjail.c: loopback only, DNS trapped) and the runner (cargo build
# --release -j 4), runs every scenario through capture.py (Prime in the jail → a test instance of proxy/recorder.py →
# kit_stub.py, all on 127.0.0.1), replays each recording, then the telemetry comparison, the one-byte change, the
# header change and the synthetic recordings.
#
# Needs a quiet machine (decision 22): s10-steer depends on Prime's own timing (when the background shell's notice
# arrives; once, under load, the original sent a fourth request). It is captured and checked once more before its
# failure counts; every other check stays as strict.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
ARCHIVE=$1; BASEHOME=$2; S=$3
mkdir -p "$S"
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
want=b9f653f4c32e83a2270f0b52edea6a72c7bdbd1f7b5c3e64c55e75157094f3b3
got=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "archive sha256 $got (want $want)"; exit 1; }
rm -rf "$S/x"; mkdir -p "$S/x"; tar -xzf "$ARCHIVE" -C "$S/x"
got=$(sha256sum "$S/x/prime-agent" | cut -d' ' -f1)
[ "$got" = 610d957b4d5e8ff198e3b73eab85f3865fd1fccaf3483b825e130f06b2464da3 ] || { bad "prime-agent sha256 $got"; exit 1; }
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
(cd "$ENTRY" && cargo build --release -j 4 -q) || { bad "cargo build"; exit 1; }
RUN="$ENTRY/target/release/prime-agent-rebuild"
verdict() {  # <recording> <expected token verdict prefix> <expected wire prefix> [replay args]
  rec=$1; t=$2; w=$3; shift 3
  out=$("$RUN" replay "$rec" "$@"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(NOT )?WIRE')
  echo "  $tok | ${wire:0:45}"
  case "$tok" in "$t"*) ;; *) bad "$rec: $tok"; echo "$out" | grep -E '^  |differences|more:' | head -8;; esac
  case "$wire" in "$w"*) ;; *) bad "$rec: $wire";; esac
}
scenario() {  # <scenario file>: capture and check one scenario
  f=$1; name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$S/x" "$S/netjail" "$f" "$S/runs" "$BASEHOME" | tail -1 | cut -c1-110
  rec="$S/runs/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; return; }
  win=$(python3 -I -c "import json,sys; print(json.load(open(sys.argv[1])).get('window', 200000))" "$f")
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL (" --context-window "$win"
  "$RUN" replay "$rec" --context-window "$win" | grep -q "^note: .*out of recorded order" && echo "  (the two summary requests came in the other order)"
  # nothing outside loopback in the jail log
  grep -v "child exited" "$S/runs/$name/jail.log" | grep . && bad "$name: jail log has other entries"
}
side() {  # <scenario> <recorded requests it must have>
  c=$(grep -c . "$S/runs/$1/recording.jsonl"); [ "$c" = "$2" ] || bad "$1: $c recorded requests (want $2)"
}
steer() {  # s10-steer: its whole check (scenario, request count, the steered notice)
  scenario "$HERE/scenarios/s10-steer.json"; side s10-steer 3
  grep -q '\[bash-done pid:' "$S/runs/s10-steer/recording.jsonl" || bad "s10-steer: no steered [bash-done]"
}
for f in "$HERE"/scenarios/*.json; do
  [ "$(basename "$f" .json)" = s10-steer ] || scenario "$f"
done
say "== expected side requests: s6 prefix summary + review, s7 + shorter retry + /refine, s12 history and prefix"
for n in "s6-compact 9" "s7-refine 11" "s12-history 10" "s9-wake 3" "s11-retry 1"; do side $n; done
grep -q '\[bash-done pid:' "$S/runs/s9-wake/recording.jsonl" || bad "s9-wake: no [bash-done] wake"
say "== s10-steer: a [bash-done] notice steered into the run (Prime's own timing: once more before a failure counts)"
before=$fail; fail=0; steer
if [ $fail != 0 ]; then say "  captured once more (the failure above counts only if this one fails)"; fail=0; steer; fi
[ $before != 0 ] && fail=1
say "== telemetry: s1-basic without DO_NOT_TRACK=1"
python3 -I "$HERE/capture.py" "$S/x" "$S/netjail" "$HERE/scenarios/s1-basic.json" "$S/runs" "$BASEHOME" --telemetry-on | tail -1 | cut -c1-110
verdict "$S/runs/s1-basic-telemetry-on/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
python3 -I - "$S" <<'PY' || fail=1
import json, re, sys
S = sys.argv[1]
def reqs(n):
    out = []
    for l in open(f"{S}/runs/{n}/recording.jsonl"):
        if l.strip():
            t = json.loads(l)["req_text"].replace(f"{S}/runs/{n}/", "RUN/")
            out.append(re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}", "SID", t))
    return out
a, b = reqs("s1-basic"), reqs("s1-basic-telemetry-on")
same = a == b
tried = [open(f"{S}/runs/{n}/jail.log").read().count("REFUSED") for n in ("s1-basic", "s1-basic-telemetry-on")]
print(f"  bodies equal (session id and run folder aside): {same}; refused connections off/on: {tried}")
sys.exit(0 if same else 1)
PY
say "== one-byte change, header change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$("$RUN" replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|arguments" | head -3
echo "$out" | grep -q '^turn 2 (seq 2): 1 differences' && echo "$out" | grep -q 'tool_calls\[1\].function.arguments' || bad "the one-byte change was not caught at request 2"
out=$("$RUN" replay "$S/badheader/recording.jsonl"); echo "$out" | grep -E "header:" | head -2
echo "$out" | grep -q 'header: x-acp-model-request-id differs' || bad "the header change was not caught"
verdict "$S/synthetic-cut/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL (" --context-window 64000
out=$("$RUN" replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not a model|^WIRE"
echo "$out" | grep -q "^WIRE: 1 recorded request(s) the copy doesn't send" || bad "the extra request was not reported"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
