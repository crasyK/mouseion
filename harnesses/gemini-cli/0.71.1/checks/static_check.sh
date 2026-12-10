#!/usr/bin/env bash
# The Gemini CLI 0.71.1 static check: the published package's own requests, offline, replayed through the rebuild.
#
#   harnesses/gemini-cli/0.71.1/checks/static_check.sh <google-gemini-cli-0.71.1.tgz> <scratch dir>
#
# The tarball: `npm pack @google/gemini-cli@0.71.1` (sha256 below; checked, then unpacked unpatched into the scratch
# dir). Needs Node 22 at ~/.nvm/versions/node/v22.23.1 (as Harbor's `nvm install 22`) and gcc for netjail
# (tools/netjail/netjail.c: loopback only, every DNS query and every other connect refused and
# logged). For each scenario, capture.py runs `gemini --yolo --model=runtime-kit.glm-5.3-flash-high --prompt=<task>`
# with Harbor 0.27.0's environment and our wrapper's settings.json, in the jail, against a test instance of Mouseion's
# recorder (proxy/recorder.py: its generateContent <-> Chat Completions translation) in front of kit_stub.py (scripted
# KIT-shaped Chat Completions answers); the only commands Gemini CLI runs are the scenarios' own (echo, cat, ls in
# the scratch folder). Then:
#   1. harness.yaml rebuilt from the renders (build_yaml.py) must equal the file of record; so must generalist.yaml
#      (the invoke_agent sub-agent) built from it and the sources (build_generalist.py);
#   2. run.ts replays every recording: every request (main loop, LLM loop check, web tools) byte-identical;
#   3. settings variants: Harbor's settings unchanged (effort HIGH on the first request only), telemetry on, no effort;
#      telemetry off changes no body byte (only the install-id header and the Clearcut lookups go);
#   4. a one-byte change in a recorded argument is caught; a recorded request the copy doesn't send is reported;
#   5. the research's renders come out of the files (research_check.ts);
#   6. the jail refused nothing but the expected lookups (Clearcut with telemetry on, the web_fetch scenario's hosts).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
TGZ=$1; S=$(mkdir -p "$2" && cd "$2" && pwd)
fail=0; bad() { echo "FAIL: $*"; fail=1; }
want=3381cebd8a58b43ab161fd9302d5b1f097ab2eb010278176e8afd3533d1c98bc
got=$(sha256sum "$TGZ" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "tarball sha256 $got (want $want)"; exit 1; }
rm -rf "$S/pkg" && mkdir -p "$S/pkg" && tar xzf "$TGZ" -C "$S/pkg" || { bad "unpack"; exit 1; }
PKG="$S/pkg/package"
[ "$(sha256sum "$PKG/bundle/gemini.js" | cut -d' ' -f1)" = ff83fe9c1188aae0835d12cc70a29954dfb9430cd34a9571e61eafde7325982e ] || bad "bundle/gemini.js sha256"
echo "package: @google/gemini-cli 0.71.1, tarball and bundle/gemini.js as published (unpatched)"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
mkdir -p "$S/cap" "$S/variants"
for c in harbor harbor-alias noeffort; do sed "s/\"s1-basic\"/\"s1-$c\"/" "$HERE/scenarios/s1-basic.json" > "$S/variants/s1-$c.json"; done
cap() { python3 -I "$HERE/capture.py" "$PKG" "$S/netjail" "$@" > /dev/null 2>&1; }
export -f cap; export HERE PKG S
ls "$HERE"/scenarios/*.json | xargs -P 4 -I{} bash -c 'cap {} "$S/cap"'
for c in harbor harbor-alias noeffort; do cap "$S/variants/s1-$c.json" "$S/cap" --config "$c"; done
echo "== 1. harness.yaml"
mkdir -p "$S/yaml"
if (cd "$MOUSEION" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$S/cap/s1-basic" "$S/cap/s2-files-git" "$S/cap/s10-long" --out "$S/yaml"); then
  cmp -s "$S/yaml/harness.yaml" "$ENTRY/harness.yaml" && echo "harness.yaml: equal to the file rebuilt from Gemini CLI's renders" || bad "harness.yaml differs (diff $S/yaml/harness.yaml $ENTRY/harness.yaml)"
else bad "build_yaml: a template doesn't give Gemini CLI's bytes back"; fi
python3 -I "$HERE/build_generalist.py" --print > "$S/yaml/generalist.yaml" && cmp -s "$S/yaml/generalist.yaml" "$ENTRY/generalist.yaml" \
  && echo "generalist.yaml: equal to the file built from harness.yaml and the sources" || bad "generalist.yaml differs (build_generalist.py)"
echo "== 2. replays"
total=0
for d in "$S"/cap/*/; do
  s=$(basename "$d")
  [ -s "$d/recording.jsonl" ] || { bad "$s: nothing recorded (see $d/stderr.txt)"; continue; }
  (cd "$MOUSEION" && node --import tsx "$ENTRY/run.ts" replay "$d/recording.jsonl" --report "$S/$s.report.txt" > /dev/null 2>&1)
  tok=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$S/$s.report.txt" || echo "no verdict")
  wire=$(grep -E "^WIRE" "$S/$s.report.txt" || echo "no wire verdict")
  n=$(grep -cE "^(main|loop|search|fetch|sub-agent [0-9]+) [0-9]+ \(seq" "$S/$s.report.txt"); total=$((total+n))
  printf "%-20s %s | %s\n" "$s" "$tok" "${wire:0:45}"
  case "$tok" in "TOKEN-IDENTICAL ("*) ;; *) bad "$s: $tok"; grep -E "differences|^  |stopped" "$S/$s.report.txt" | head -6;; esac
  case "$wire" in "WIRE-IDENTICAL ("*) ;; *) bad "$s: $wire";; esac
  grep -q "bytes differ" "$S/$s.report.txt" && bad "$s: a request is identical only as JSON"
done
echo "requests compared: $total"
echo "== 3. settings"
python3 -I - "$S/cap" <<'PY' || fail=1
import json, re, sys
C = sys.argv[1]
def rows(s): return [json.loads(l) for l in open(f"{C}/{s}/recording.jsonl") if l.strip()]
def gen(s): return [json.loads(r["req_text"])["generationConfig"] for r in rows(s)]
HIGH = {"thinkingConfig": {"includeThoughts": True, "thinkingLevel": "HIGH"}}
BASE = {"temperature": 1, "topP": 0.95, "topK": 64, "thinkingConfig": {"includeThoughts": True}}
ok = True
for s, want in (("s1-basic", [HIGH, HIGH]), ("s1-harbor-alias", [HIGH, HIGH]), ("s1-harbor", [HIGH, BASE]), ("s1-noeffort", [BASE, BASE])):
    g = gen(s); good = g == want; ok &= good
    print(f"  {s}: generationConfig {'as expected' if good else 'UNEXPECTED: ' + json.dumps(g)}")
def norm(s):
    return [re.sub(r"PGID: \d+", "PGID: N", r["req_text"].replace(f"/cap/{s}/", "/cap/X/")) for r in rows(s)]
same = norm("s1-basic") == norm("s1-harbor-alias")
hdr = ["x-gemini-api-privileged-user-id" in rows(s)[0]["req_headers"] for s in ("s1-basic", "s1-harbor-alias")]
cc = ["play.googleapis.com" in open(f"{C}/{s}/jail.log").read() for s in ("s1-basic", "s1-harbor-alias")]
print(f"  telemetry off vs on: bodies equal up to the shell's PGID: {same}; install-id header off/on: {hdr}; Clearcut lookups off/on: {cc}")
ok &= same and hdr == [False, True] and cc == [False, True]
sys.exit(0 if ok else 1)
PY
echo "== 4. one-byte change and an unsent request"
python3 -I - "$S/cap/s3-parallel-errors/recording.jsonl" "$S/onebyte.jsonl" "$S/extra.jsonl" <<'PY'
import json, sys
src, dst, extra = sys.argv[1:4]
lines = [l for l in open(src).read().split("\n") if l]
out, done = [], False
for line in lines:
    e = json.loads(line)
    t = e["req_text"]
    i = t.find('"command":"echo A"')
    if not done and e["seq"] == 2 and i >= 0:
        e["req_text"] = t[:i] + '"command":"echo B"' + t[i + 18:]
        line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out) + "\n")
probe = {"seq": 99, "ts": 0, "method": "GET", "path": "/v1beta/models", "url_path": "/v1/v1beta/models", "req_headers": {}, "req_text": "", "status": 404, "resp_headers": {}, "resp_text": "{}"}
open(extra, "w").write("\n".join(lines + [json.dumps(probe)]) + "\n")
PY
out=$(cd "$MOUSEION" && node --import tsx "$ENTRY/run.ts" replay "$S/onebyte.jsonl")
echo "$out" | grep -q '^main 2 (seq 2): 1 differences' && echo "$out" | grep -q 'functionCall.args.command' \
  && echo "one-byte change: caught ($(echo "$out" | grep -m1 'functionCall.args.command' | cut -c1-90))" || bad "one-byte change not caught at main 2"
out=$(cd "$MOUSEION" && node --import tsx "$ENTRY/run.ts" replay "$S/extra.jsonl")
echo "$out" | grep -q "^WIRE: 1 recorded request(s) the copy doesn't send" && echo "unsent request: reported" || bad "the extra request was not reported"
echo "== 5. research renders"
(cd "$MOUSEION" && node --import tsx "$HERE/research_check.ts") || fail=1
echo "== 6. network"
for d in "$S"/cap/*/; do
  s=$(basename "$d")
  case "$s" in
    s1-harbor|s1-harbor-alias|s1-noeffort) allow="play\.googleapis\.com";;
    s14-web) allow="example\.com|93\.184\.215\.14";;
    *) allow="^$";;
  esac
  other=$(grep "REFUSED" "$d/jail.log" | grep -Ev "$allow")
  [ -z "$other" ] || bad "$s: jail refused more than expected: $(echo "$other" | head -2)"
done
echo "network: only the expected refusals (Clearcut with telemetry on; s14's web_fetch hosts)"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
