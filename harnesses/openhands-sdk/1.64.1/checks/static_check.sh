#!/usr/bin/env bash
# The OpenHands SDK 1.64.1 static check: the published packages' own requests, offline, through a test instance of
# Mouseion's recorder, replayed through the rebuild.
#
#   harnesses/openhands-sdk/1.64.1/checks/static_check.sh <wheel dir> <scratch dir>
#
# <wheel dir> holds the three published wheels, checked by sha256, never patched:
#   openhands_sdk-1.64.1-py3-none-any.whl, openhands_tools-1.64.1-py3-none-any.whl (PyPI), harbor-0.27.0-py3-none-any.whl
#   (PyPI; only its runner script, harbor/agents/installed/openhands_sdk_runner.py, is used).
# Makes <scratch>/venv-oh (uv, Python 3.12, `uv pip install --exclude-newer 2026-11-26T00:00:00Z` of the two wheels and
# fastapi, as the wrapper installs them; this step downloads the dependencies) unless it exists, checks the resolution
# (litellm 1.108.18, openai 2.54.0) and every installed file of the two packages against the wheels' RECORD hashes,
# builds netjail (tools/netjail/netjail.c: loopback only, DNS refused and logged), checks harness.yaml
# against build_yaml.py, runs port_check.py (tools.py against the SDK's own _get_action_event on 51 calls), runs every
# scenario through capture.py (Harbor's runner, unchanged, in the jail → proxy/recorder.py → kit_stub.py, all on
# 127.0.0.1; the only commands the terminal tool runs are the scenario's own: echo, ls, seq, printf, false in a scratch
# folder), replays each recording, then the one-byte change and the synthetic recordings.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
W=$(cd "$1" && pwd); mkdir -p "$2"; S=$(cd "$2" && pwd)
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
check_sha() { got=$(sha256sum "$1" | cut -d' ' -f1); [ "$got" = "$2" ] || { bad "$(basename "$1") sha256 $got (want $2)"; exit 1; }; }
SDK_WHL="$W/openhands_sdk-1.64.1-py3-none-any.whl"; TOOLS_WHL="$W/openhands_tools-1.64.1-py3-none-any.whl"
HARBOR_WHL="$W/harbor-0.27.0-py3-none-any.whl"
check_sha "$SDK_WHL" ab4c18cb62ea7de8845ade2149bf2c1caeeba68458c98996bb300bc7d9182e5b
check_sha "$TOOLS_WHL" 1d7f707cc737eead284a021e51572e2cc9453576af6d8427a1e36f45daade96a
check_sha "$HARBOR_WHL" 79c4eea06e02229e36d85a584b447c907f936b52c02368ded9d0a1bb27bd3a00
say "== wheels: openhands-sdk 1.64.1, openhands-tools 1.64.1, harbor 0.27.0 sha256 as pinned"
VENV="$S/venv-oh"
if [ ! -x "$VENV/bin/python" ]; then
  uv venv "$VENV" --python 3.12 -q && uv pip install -q --python "$VENV/bin/python" --exclude-newer 2026-11-26T00:00:00Z \
    "$SDK_WHL" "$TOOLS_WHL" fastapi || { bad "venv install"; exit 1; }
fi
freeze=$(uv pip freeze --python "$VENV/bin/python" 2>/dev/null)
for p in openhands-sdk==1.64.1 openhands-tools==1.64.1; do
  v=$("$VENV/bin/python" -I -c "import importlib.metadata as m, sys; print(m.version(sys.argv[1]))" "${p%%==*}")
  [ "$v" = "${p##*==}" ] || bad "resolution: ${p%%==*} $v"
done
for p in litellm==1.108.18 openai==2.54.0 httpx==0.28.1 pydantic==2.14.4; do
  echo "$freeze" | grep -qx "$p" || bad "resolution: $p not installed ($(echo "$freeze" | grep -i "^${p%%==*}==" ))"
done
say "== resolution: $(echo "$freeze" | grep -E '^(litellm|openai|httpx|pydantic|fastapi)==' | tr '\n' ' ')"
python3 -I - "$VENV" "$SDK_WHL" "$TOOLS_WHL" <<'PY' || fail=1
import base64, csv, hashlib, io, sys, zipfile, glob, os
site = glob.glob(os.path.join(sys.argv[1], "lib", "python3.12", "site-packages"))[0]
n = 0
for whl in sys.argv[2:]:
    z = zipfile.ZipFile(whl)
    rec = next(x for x in z.namelist() if x.endswith(".dist-info/RECORD"))
    for path, h, _size in csv.reader(io.StringIO(z.read(rec).decode())):
        if not h or path.endswith((".pyc",)):
            continue
        algo, digest = h.split("=", 1)
        got = base64.urlsafe_b64encode(hashlib.sha256(open(os.path.join(site, path), "rb").read()).digest()).rstrip(b"=").decode()
        if got != digest:
            print(f"FAIL: installed {path} differs from {os.path.basename(whl)}")
            sys.exit(1)
        n += 1
print(f"== installed packages: {n} files equal the wheels' RECORD (unpatched)")
PY
mkdir -p "$S/harbor"
python3 -I -c "import zipfile,sys; open(sys.argv[2],'wb').write(zipfile.ZipFile(sys.argv[1]).read('harbor/agents/installed/openhands_sdk_runner.py'))" "$HARBOR_WHL" "$S/harbor/run_agent.py"
check_sha "$S/harbor/run_agent.py" 4315691169036bd88c9b89045c56d1cb147ebf5c827edf3e2ca84544453b5dea
say "== Harbor's runner script (openhands_sdk_runner.py) extracted, sha256 as researched"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
say "== harness file"
"$PY" -I "$HERE/build_yaml.py" --check || bad "harness.yaml differs from build_yaml.py"
say "== port check (tools.py against the SDK's own _get_action_event)"
mkdir -p "$S/pc-home"
if [ ! -d "$S/bin-no-tmux" ]; then  # a container without tmux: the terminal tool's subprocess backend
  mkdir "$S/bin-no-tmux" && for p in /usr/bin/*; do [ "$(basename "$p")" = tmux ] || ln -s "$p" "$S/bin-no-tmux/"; done
fi
out=$(env -i PATH="$S/bin-no-tmux" HOME="$S/pc-home" LANG=C.UTF-8 TZ=UTC OPENHANDS_SUPPRESS_BANNER=1 \
  "$S/netjail" "$S/pc-jail.log" "$VENV/bin/python" -I "$HERE/port_check.py" "$S/pc" 2>&1 | grep -E "^(OK  |FAIL|ALL OK|FAILED)|^     [a-z_ ]+: ")
echo "$out" | grep -E "^(FAIL|     )"; echo "$out" | grep -c "^OK" | sed 's/^/  cases OK: /'
echo "$out" | grep -qx "ALL OK" || bad "port check"
verdict() {  # <recording> <expected token prefix> <expected wire prefix>
  out=$("$PY" -I "$ENTRY/run.py" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(WIRE|NOT WIRE)')
  echo "  $tok | $wire"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
}
say "== scenarios (Harbor's runner on the published packages, through the recorder)"
CAP="$S/cap"; mkdir -p "$CAP"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$VENV/bin/python" "$S/harbor/run_agent.py" "$S/netjail" "$f" "$CAP" | grep -v "recorded request(s)"
  rec="$CAP/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  "$PY" -I "$ENTRY/run.py" replay "$rec" | grep -q "identical JSON (bytes differ" && bad "$name: a request is identical only as JSON"
  # the jail: nothing but loopback; the only refusals are LiteLLM's cost-map lookups (raw.githubusercontent.com)
  grep -v "child exited" "$CAP/$name/jail.log" | grep -v "connect 127.0.0.53:53 (dns socket" \
    | grep -v "REFUSED dns query for 'raw.githubusercontent.com" | grep . && bad "$name: the jail log has other entries"
  python3 -I - "$rec" "$name" <<'PY' || fail=1
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1]).read().split("\n") if l.strip()]
ok = True
for e in lines:
    h = {k.lower(): v for k, v in e["req_headers"].items()}
    body = json.loads(e["req_text"])
    ok &= h.get("user-agent") == "OpenAI/Python 2.54.0" and h.get("x-title") == "OpenHands" \
        and h.get("http-referer") == "https://docs.all-hands.dev/" and h.get("x-litellm-session-id") == body["prompt_cache_key"] \
        and e.get("url_path") == "/v1/chat/completions" and "stream" not in body
if not ok:
    print(f"FAIL: {sys.argv[2]}: unexpected request headers or path")
sys.exit(0 if ok else 1)
PY
done
say "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$CAP" >/dev/null
out=$("$PY" -I "$ENTRY/run.py" replay "$CAP/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^NOT" | head -3
echo "$out" | grep -q '^request 3 (seq 3): 1 differences' && echo "$out" | grep -q 'tool_calls\[0\].function.arguments' \
  && echo "$out" | grep -q "^NOT WIRE-IDENTICAL: first difference at request 3" || bad "the one-byte change was not caught at request 3's argument text"
verdict "$CAP/synthetic-abandoned/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
verdict "$CAP/synthetic-400/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
out=$("$PY" -I "$ENTRY/run.py" replay "$CAP/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^not replayed|^NOT"
echo "$out" | grep -q "^not replayed: 1 chat request" || bad "the extra request was not reported"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
