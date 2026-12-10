#!/usr/bin/env bash
# The fx 0.0.16 static check: the shipped binary's own requests, offline, through the recording run's forwarder and a
# test instance of Mouseion's recorder, replayed through the rebuild.
#
#   harnesses/fx/0.0.16/checks/static_check.sh <fx-linux-x86_64.tar.gz of v0.0.16> <scratch dir>
#
# The tarball is the release asset (https://github.com/vercel-labs/fx/releases/download/v0.0.16/fx-linux-x86_64.tar.gz,
# = https://releases.fx.sh/v0.0.16/fx-linux-x86_64.tar.gz), checked by sha256 and unpacked into the scratch dir, never
# patched. Builds netjail (tools/netjail/netjail.c: loopback only, DNS refused and logged) and the
# forwarder (runs/2026-11-27-fx-rec1/mouseion-fwd.c), checks the forwarder byte for byte, checks harness.yaml and
# subagent-run.yaml against build_yaml.py, runs every scenario through capture.py (fx in the jail → mouseion-fwd →
# proxy/recorder.py → kit_stub.py, all on 127.0.0.1; the only commands fx runs are the scenario's own: echo, ls, cat,
# printf in a scratch folder), replays each recording, then the one-byte change and the synthetic recordings.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
TAR=$1; S=$2
mkdir -p "$S"
S=$(cd "$S" && pwd)
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
want_tar=f0fb822c7be546c80bcc89d50521bc1454435e0c6f586e8420c4e2b84fa80599
want_bin=b8670dcc121b4289e2bdcd2a3e226fd64e3def53c976c42b42de72ee69f66cae
got=$(sha256sum "$TAR" | cut -d' ' -f1)
[ "$got" = "$want_tar" ] || { bad "tarball sha256 $got (want $want_tar)"; exit 1; }
rm -rf "$S/fx-bin" && mkdir -p "$S/fx-bin" && tar -xzf "$TAR" -C "$S/fx-bin" fx
FX="$S/fx-bin/fx"
got=$(sha256sum "$FX" | cut -d' ' -f1)
[ "$got" = "$want_bin" ] || { bad "fx sha256 $got (want $want_bin)"; exit 1; }
say "== fx 0.0.16: tarball and binary sha256 as pinned"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
RUNDIR="$MOUSEION/runs/2026-11-27-fx-rec1"
gcc -O2 -static -o "$S/mouseion-fwd" "$RUNDIR/mouseion-fwd.c" 2>/dev/null && strip "$S/mouseion-fwd" || { bad "forwarder build"; exit 1; }
FWD="$RUNDIR/mouseion-fwd"
[ -x "$FWD" ] || { bad "no built forwarder at $FWD"; exit 1; }
if cmp -s "$S/mouseion-fwd" "$FWD"; then say "== forwarder: the shipped binary is this source's static build (same bytes)"
else say "== forwarder: the shipped binary differs from a fresh build here (compiler); checking the shipped one"; fi
say "== forwarder byte check"
python3 -I "$HERE/fwd_check.py" "$FWD" "$S" || bad "forwarder byte check"
say "== harness files"
"$PY" -I "$HERE/build_yaml.py" --check || bad "harness files differ from build_yaml.py"
verdict() {  # <recording> <expected token prefix> <expected wire prefix>
  out=$("$PY" -I "$ENTRY/run.py" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(WIRE|NOT WIRE)')
  echo "  $tok | ${wire:0:60}"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
}
say "== scenarios (fx's own requests through the forwarder and the recorder)"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$FX" "$S/netjail" "$FWD" "$f" "$S" | grep -v "jail log"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  "$PY" -I "$ENTRY/run.py" replay "$rec" | grep -q "identical JSON (bytes differ" && bad "$name: a request is identical only as JSON"
  grep -v "child exited" "$S/$name/jail.log" | grep . && bad "$name: the jail log has entries (an outside connection or DNS query)"
  python3 -I - "$rec" "$name" <<'PY' || fail=1
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1]).read().split("\n") if l.strip()]
hosts = {e["req_headers"].get("host", "") for e in lines}
keys = [list(e["req_headers"]) for e in lines]
ok = all(h.startswith("127.0.0.1:") for h in hosts) and all(k == ["host", "user-agent", "connection", "content-length",
          "content-type", "accept"] for k in keys) and all(e["req_headers"]["user-agent"] == "fx/0.0.16" for e in lines)
if not ok:
    print(f"FAIL: {sys.argv[2]}: unexpected request headers {keys[0]} {hosts}")
sys.exit(0 if ok else 1)
PY
done
say "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$("$PY" -I "$ENTRY/run.py" replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q '^request 2 (seq 2, main): 1 differences' && echo "$out" | grep -q 'tool_calls\[0\].function.arguments' || bad "the one-byte change was not caught at request 2's argument text"
verdict "$S/synthetic-abandoned/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
verdict "$S/synthetic-recovery/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
out=$("$PY" -I "$ENTRY/run.py" replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not replayed|^NOT"
echo "$out" | grep -q "^not replayed: 1 chat request" || bad "the extra request was not reported"
BOARD="$MOUSEION/data/board-samples/trials/runs/20261108-063145-glm-5-3-flash-full-low-74a5/terminal-bench-2.1/regex-log__DPDvgA4"
if [ -d "$BOARD" ]; then
  say "== the board's own fx 0.0.16 trial (fx's session log through the copy; sizes against the board's meter)"
  "$PY" -I "$HERE/board_check.py" "$BOARD" || bad "board trial sizes"
else
  say "== the board trial sample is not here (data/board-samples is git-ignored): skipped"
fi
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
