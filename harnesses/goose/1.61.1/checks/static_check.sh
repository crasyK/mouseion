#!/usr/bin/env bash
# The Goose 1.61.1 static check: the released binary's own requests, offline, replayed through the rebuild.
#
#   harnesses/goose/1.61.1/checks/static_check.sh <goose-x86_64-unknown-linux-gnu.tar.gz> <scratch dir>
#
# <archive>: the v1.61.1 release asset from github.com/aaif-goose/goose (sha256 below; the release lists none), unpacked
# unpatched into <scratch>/bin. Builds netjail (tools/netjail/netjail.c) and the runner (cargo build
# --release -j 4), runs every scenario through capture.py (Goose in the jail → a test instance of proxy/recorder.py →
# kit_stub.py, all on 127.0.0.1), checks harness.yaml's generated part against the binary's requests, replays each
# recording, then the provider and telemetry variants, the one-byte change and the synthetic recordings.
#
# Needs a quiet machine (decision 22): the v-builtin comparison sets two captures of the original side by side
# (s2-parallel and v-builtin), and s2's parallel calls finish in either order, Goose's own timing. When it fails,
# v-builtin is captured once more before the failure counts; every other check stays as strict.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
ARCHIVE=$1; S=$(mkdir -p "$2" && cd "$2" && pwd)
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
want=f578c76447adf07f561201f1984318accc8f907f53e8bc07c350fe31b9c4264b
got=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "archive sha256 $got (want $want)"; exit 1; }
mkdir -p "$S/bin" && tar -xzf "$ARCHIVE" -C "$S/bin" || { bad "unpack"; exit 1; }
GOOSE="$S/bin/goose"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
(cd "$ENTRY" && cargo build --release -j 4 -q) || { bad "cargo build"; exit 1; }
RUN="$ENTRY/target/release/goose-rebuild"
verdict() {  # <recording> <expected token verdict prefix> <expected wire prefix>
  out=$("$RUN" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(NOT )?WIRE')
  echo "  $tok | ${wire:0:45}"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
}
jail_ok() {  # nothing outside loopback in the jail log but the refused models.dev lookups (Goose's model catalog)
  grep -v "REFUSED dns query for 'models.dev\(\..*\)\?'\|dns socket, allowed\|child exited" "$1" | grep . && bad "$1 has other entries"
}
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$GOOSE" "$S/netjail" "$f" "$S" | grep -v "root log"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  jail_ok "$S/$name/jail.log"
done
say "== harness.yaml's prompt, tools and compaction request against the binary's requests"
python3 -I "$HERE/build_yaml.py" "$S/s1-basic/recording.jsonl" "$S/s3-compact/recording.jsonl" --check || bad "harness.yaml"
say "== variants: Harbor's built-in openai provider (no reasoning_effort), telemetry as shipped (no GOOSE_TELEMETRY_OFF)"
python3 -I - "$HERE/scenarios/s2-parallel.json" "$S" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
for name, extra in (("v-builtin", {"provider": "openai"}), ("v-telemetry", {"env": {"GOOSE_TELEMETRY_OFF": None}})):
    json.dump({**s, **extra, "name": name}, open(f"{sys.argv[2]}/{name}.json", "w"))
PY
for v in v-builtin v-telemetry; do
  python3 -I "$HERE/capture.py" "$GOOSE" "$S/netjail" "$S/$v.json" "$S" | grep -v "root log"
  verdict "$S/$v/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  jail_ok "$S/$v/jail.log"
done
compare_variants() {
python3 -I - "$S" <<'PY'
import json, re, sys
S = sys.argv[1]
def bodies(n):
    out = []
    for l in open(f"{S}/{n}/recording.jsonl"):
        e = json.loads(l)
        if e.get("req_text"):
            t = e["req_text"].replace(f"/{n}/app", "/APP")
            t = re.sub(r"/tmp/\.tmp[A-Za-z0-9]{6}", "/tmp/SPILL", t)  # the shell's spill folder (random)
            out.append(re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:00 [+-]\d\d:\d\d", "TIME", t))
    return out
a, b, c = bodies("s2-parallel"), bodies("v-telemetry"), bodies("v-builtin")
tele = a == b
strip = [re.sub(r',"reasoning_effort":"high"}$', "}", x) for x in a]
builtin = strip == c and all('"reasoning_effort"' not in x for x in c)
print(f"  telemetry setting changes no body: {tele}; built-in provider = the same bodies without reasoning_effort: {builtin}")
sys.exit(0 if tele and builtin else 1)
PY
}
if ! compare_variants; then
  say "  s2's parallel calls may have finished in another order (Goose's own timing): v-builtin captured once more"
  python3 -I "$HERE/capture.py" "$GOOSE" "$S/netjail" "$S/v-builtin.json" "$S" | grep -v "root log"
  verdict "$S/v-builtin/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  jail_ok "$S/v-builtin/jail.log"
  compare_variants || fail=1
fi
say "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$("$RUN" replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q 'seq 3, Goose.s main): 1 differences' && echo "$out" | grep -q 'messages\[2\].tool_calls\[0\].function.arguments' || bad "the one-byte change was not caught at seq 3, messages[2].tool_calls[0].function.arguments"
out=$("$RUN" replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not a model|^NOT WIRE|^WIRE"
echo "$out" | grep -q "^NOT WIRE-IDENTICAL: 1 recorded request(s) the copy doesn't send" || bad "the extra request was not reported"
out=$("$RUN" replay "$S/synthetic-noprobe/recording.jsonl"); echo "$out" | grep -E "^probe|^NOT WIRE|^WIRE"
echo "$out" | grep -q "^NOT WIRE-IDENTICAL: Goose's /v1/models probe is missing" || bad "the missing probe was not reported"
verdict "$S/synthetic-unanswered/recording.jsonl" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED ("
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
