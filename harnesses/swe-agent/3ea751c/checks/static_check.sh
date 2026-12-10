#!/usr/bin/env bash
# The SWE-agent main 3ea751c static check: SWE-agent's own code at that commit, unpatched, offline, through a test
# instance of Mouseion's recorder in front of a scripted model, replayed through the rebuild.
#
#   harnesses/swe-agent/3ea751c/checks/static_check.sh <tarball> <scratch dir>
#
# <tarball>: GitHub's archive of the commit, checked by sha256:
#   curl -L -o swe-3ea751c.tar.gz https://codeload.github.com/SWE-agent/SWE-agent/tar.gz/3ea751c087f32b16e039a2233dd6eefecef325d5
# Unpacks it into <scratch>/src, makes <scratch>/venv-swe as Harbor's install does (uv, Python 3.12, `uv pip install
# <repo> 'litellm[mcp]'` with `--exclude-newer 2026-11-25T23:00:00Z`, the wrapper's freeze; then the repo's config/ and
# tools/ copied into site-packages) unless it exists (this step downloads the dependencies), checks the resolution
# (litellm 1.111.0, openai 3.59.0, httpx2 2.16.2, swe-rex 1.4.0) and that every installed file of the sweagent package
# equals the tarball's, makes runtime-effective.yaml with Harbor's own patch script (harbor_patch.py), builds netjail
# (tools/netjail/netjail.c: loopback only, DNS refused and logged), runs port_check.py (texts and
# ported logic against SWE-agent's own), every scenario through capture.py (`sweagent run` with the wrapper's
# arguments, a scripted SWE-ReX runtime: nothing is executed; → proxy/recorder.py → kit_stub.py, all on 127.0.0.1),
# replays each recording, checks headers and the jail's log, then the one-byte change and the synthetic recordings.
# s05-retry waits for tenacity's real back-off (about a minute).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
TARBALL=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); mkdir -p "$2"; S=$(cd "$2" && pwd)
COMMIT=3ea751c087f32b16e039a2233dd6eefecef325d5
fail=0; bad() { echo "FAIL: $*"; fail=1; }
got=$(sha256sum "$TARBALL" | cut -d' ' -f1)
[ "$got" = a02724577cde3c7033343efff74184ad33ca783b9f3b81bea90c13f4c47219a4 ] || { bad "tarball sha256 $got"; exit 1; }
echo "== tarball: SWE-agent $COMMIT, sha256 as pinned"
SRC="$S/src/SWE-agent-$COMMIT"
[ -d "$SRC" ] || { mkdir -p "$S/src" && tar -xzf "$TARBALL" -C "$S/src"; } || { bad "unpack"; exit 1; }
VENV="$S/venv-swe"
if [ ! -x "$VENV/bin/python" ]; then
  uv venv "$VENV" --python 3.12 -q && uv pip install -q --python "$VENV/bin/python" \
    --exclude-newer 2026-11-25T23:00:00Z "$SRC" 'litellm[mcp]' || { bad "venv install"; exit 1; }
  SP=$("$VENV/bin/python" -I -c "import site; print(site.getsitepackages()[0])")
  cp -r "$SRC/config" "$SP/config" && cp -r "$SRC/tools" "$SP/tools" && mkdir -p "$SP/trajectories"
fi
SP=$("$VENV/bin/python" -I -c "import site; print(site.getsitepackages()[0])")
freeze=$(uv pip freeze --python "$VENV/bin/python" 2>/dev/null)
for p in litellm==1.111.0 openai==3.59.0 httpx==0.28.1 httpx2==2.16.2 swe-rex==1.4.0 pydantic==2.14.4 jinja2==3.1.6 \
         tenacity==9.2.1; do
  echo "$freeze" | grep -qx "$p" || bad "resolution: $p not installed ($(echo "$freeze" | grep -i "^${p%%==*}==" ))"
done
echo "== resolution: $(echo "$freeze" | grep -E '^(litellm|openai|httpx|httpx2|swe-rex|pydantic)==' | tr '\n' ' ')"
n=0; for f in $(cd "$SP" && find sweagent config tools -type f -not -path '*__pycache__*'); do
  cmp -s "$SP/$f" "$SRC/$f" || { bad "installed $f differs from the tarball"; break; }; n=$((n + 1))
done
echo "== installed sweagent, config, tools: $n files equal the tarball's (unpatched)"
RT="$S/runtime-effective.yaml"
cp "$SRC/config/default.yaml" "$RT" && "$VENV/bin/python" -I "$HERE/harbor_patch.py" "$RT" high 0 1 1 || bad "harbor patch"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null \
  || { bad "netjail build"; exit 1; }
echo "== port check (texts and logic against SWE-agent's own)"
mkdir -p "$S/pc"
out=$(cd "$S/pc" && env -i PATH=/usr/bin:/bin HOME="$S/pc" LANG=C.UTF-8 "$S/netjail" "$S/pc/jail.log" \
  "$VENV/bin/python" -I "$HERE/port_check.py" "$RT" 2>&1 | grep -E "^(OK  |FAIL|ALL OK|FAILED)")
echo "$out" | grep -E "^FAIL"; echo "$out" | grep -c "^OK" | sed 's/^/  checks OK: /'
echo "$out" | grep -qx "ALL OK" || bad "port check"
verdict() {  # <recording> <expected token prefix> <expected wire prefix>
  out=$("$PY" -I "$ENTRY/run.py" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(WIRE|NOT WIRE)')
  echo "  $tok | $wire"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
  echo "$out" | grep -q "identical JSON (bytes differ" && bad "$1: a request is identical only as JSON"
}
echo "== scenarios (sweagent run on the published commit, through the recorder)"
CAP="$S/cap"; mkdir -p "$CAP"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$VENV/bin/python" "$RT" "$S/netjail" "$f" "$CAP" | grep -v "recorded request(s)"
  rec="$CAP/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  case "$name" in
    s06-context|s08-costlimit) verdict "$rec" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED (";;
    *) verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL (";;
  esac
  left=$(tail -1 "$CAP/$name/events.jsonl")
  [ "$name" = s08-costlimit ] && want='{"outputs_left": 1}' || want='{"outputs_left": 0}'
  [ "$left" = "$want" ] || bad "$name: the scripted runtime ended with $left (a command SWE-agent typed differs)"
  grep -v "child exited" "$CAP/$name/jail.log" | grep -v "connect 127.0.0.53:53 (dns socket" \
    | grep -v "REFUSED dns query for 'raw.githubusercontent.com" | grep . && bad "$name: the jail log has other entries"
  python3 -I - "$rec" "$name" <<'PY' || fail=1
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1]).read().split("\n") if l.strip()]
ok = bool(lines)
for e in lines:
    h = {k.lower(): v for k, v in e["req_headers"].items()}
    body = json.loads(e["req_text"])
    ok &= h.get("user-agent") == "swe-agent/1.1.0" and h.get("x-stainless-package-version") == "3.59.0" \
        and h.get("x-stainless-read-timeout") == "600.0" and e.get("url_path") == "/v1/chat/completions" \
        and "stream" not in body and list(body) == ["model", "messages", "temperature", "tools", "reasoning_effort"]
if not ok:
    print(f"FAIL: {sys.argv[2]}: unexpected request headers, path or body keys")
sys.exit(0 if ok else 1)
PY
done
echo "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$CAP" >/dev/null
out=$("$PY" -I "$ENTRY/run.py" replay "$CAP/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^NOT" | head -3
echo "$out" | grep -q '^request 4 (seq 4): 1 differences' && echo "$out" | grep -q 'tool_calls\[0\].function.arguments' \
  && echo "$out" | grep -q "^NOT WIRE-IDENTICAL: first difference at request 4" \
  || bad "the one-byte change was not caught at request 4's argument text"
verdict "$CAP/synthetic-abandoned/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
out=$("$PY" -I "$ENTRY/run.py" replay "$CAP/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not replayed|^NOT"
echo "$out" | grep -q "^not replayed: 1 chat request" || bad "the extra request was not reported"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
