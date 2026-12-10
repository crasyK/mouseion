#!/usr/bin/env bash
# The Code Puppy 0.0.971 static check: Code Puppy's own program (the published wheels, pinned by sha256, unpatched,
# with today's frozen resolution), offline, through a test instance of Mouseion's recorder in front of a scripted
# model, replayed through the rebuild.
#
#   harnesses/code-puppy/0.0.971/checks/static_check.sh <wheel dir> <scratch dir>
#
# <wheel dir> holds code_puppy-0.0.971-py3-none-any.whl and code_puppy_core_plugins-0.0.110-py3-none-any.whl (PyPI).
# 1. A Python 3.13.14 venv (uv) with both wheels and the 121 other pins of
#    research/code-puppy-versions/uv-tool-freeze-0.0.971.txt as constraints (the user's decision: frozen at the
#    2026-11-26 resolution; this step downloads the dependencies once); its freeze must equal that file, and every
#    installed file of the two packages must match its wheel's RECORD hash (unpatched).
# 2. Every scenario (checks/scenarios/*.json) through capture.py: the venv's `code-puppy` with Harbor's argv,
#    extra_models.json and puppy.cfg (plus the wrapper's effort line) in a scratch task folder, inside netjail2
#    (loopback only to the proxy; DNS refused at connect() and logged) → recorder → kit_stub.py. Each recording must
#    replay token-, byte- and wire-identical through run.py; the request headers must be Code Puppy's; the jail log
#    may hold only the PyPI version check's refused lookups (nscd, 127.0.0.53:53) and the allowed proxy port. The
#    tools run for real only on the scenarios' own calls (ls, echo, seq, cat, git in the scratch folder).
# 3. The harness files equal what build_yaml.py writes from the captures; the main prompt without AGENTS.md equals
#    research/code-puppy-versions/system-prompt-0.0.971.txt.
# 4. port_check.py: tools.py's pipeline against Code Puppy's and pydantic-ai's own functions on 82 calls, and
#    tools.to_json against pydantic_core.to_json.
# 5. A one-byte change, a cut recording, an abandoned attempt and an extra request (tamper.py).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
W=$(cd "$1" && pwd); mkdir -p "$2"; S=$(cd "$2" && pwd)
FREEZE="$MOUSEION/research/code-puppy-versions/uv-tool-freeze-0.0.971.txt"
fail=0; bad() { echo "FAIL: $*"; fail=1; }
check_sha() { got=$(sha256sum "$1" | cut -d' ' -f1); [ "$got" = "$2" ] || { bad "$(basename "$1") sha256 $got (want $2)"; exit 1; }; }
CP_WHL="$W/code_puppy-0.0.971-py3-none-any.whl"; PL_WHL="$W/code_puppy_core_plugins-0.0.110-py3-none-any.whl"
check_sha "$CP_WHL" 3d4f05debd0e28e5f2d2e548a5be417243a24d3036ab9ead2dcdd0d9f0e3b88a
check_sha "$PL_WHL" 943eeb7b5bcb70047e294158a42ccc5554977c065434167829150ecf3f9be196
echo "== wheels: code-puppy 0.0.971, code-puppy-core-plugins 0.0.110: sha256 as pinned"
V="$S/venv-cp"
if [ ! -x "$V/bin/code-puppy" ]; then
  grep -v -E '^code-puppy(-core-plugins)?==' "$FREEZE" > "$S/constraints.txt"
  uv venv -q --python 3.13.14 "$V" && uv pip install -q --python "$V/bin/python" --constraints "$S/constraints.txt" \
    "$CP_WHL" "$PL_WHL" || { bad "venv install"; exit 1; }
fi
uv pip freeze --python "$V/bin/python" 2>/dev/null | sed -E 's#^(code-puppy(-core-plugins)?) @ file://.*/code_puppy(_core_plugins)?-([0-9.]+)-py3-none-any\.whl$#\1==\4#' \
  | sort > "$S/freeze.txt"
if diff -q <(sort "$FREEZE") "$S/freeze.txt" >/dev/null; then
  echo "== venv: $(grep -c . "$S/freeze.txt") packages, equal to the 2026-11-26 resolution ($(grep -E '^(pydantic-ai-slim|openai|httpx2)==' "$S/freeze.txt" | tr '\n' ' '))"
else
  bad "the venv's packages differ from the frozen resolution: $(diff <(sort "$FREEZE") "$S/freeze.txt" | head -4 | tr '\n' ' ')"
fi
"$V/bin/python" -I -c "import sys; assert sys.version.split()[0] == '3.13.14', sys.version" || bad "Python is not 3.13.14"
python3 -I - "$V" "$CP_WHL" "$PL_WHL" <<'PY' || fail=1
import base64, csv, glob, hashlib, io, os, sys, zipfile
site = glob.glob(os.path.join(sys.argv[1], "lib", "python3.13", "site-packages"))[0]
n = 0
for whl in sys.argv[2:]:
    z = zipfile.ZipFile(whl)
    rec = next(x for x in z.namelist() if x.endswith(".dist-info/RECORD"))
    for path, h, _size in csv.reader(io.StringIO(z.read(rec).decode())):
        if not h or path.endswith(".pyc"):
            continue
        digest = h.split("=", 1)[1]
        parts = path.split("/")
        if parts[0].endswith(".data") and len(parts) > 2:
            if parts[1] == "scripts":
                continue  # rewritten by the installer
            where = os.path.join(sys.argv[1], *parts[2:]) if parts[1] == "data" else os.path.join(site, *parts[2:])
        else:
            where = os.path.join(site, path)
        got = base64.urlsafe_b64encode(hashlib.sha256(open(where, "rb").read()).digest()).rstrip(b"=").decode()
        if got != digest:
            print(f"FAIL: installed {path} differs from {os.path.basename(whl)}")
            sys.exit(1)
        n += 1
print(f"== installed packages: {n} files equal the wheels' RECORD (unpatched)")
PY
[ -x "$S/netjail2" ] || gcc -O2 -o "$S/netjail2" "$MOUSEION/research/code-puppy-versions/drivers/netjail2.c" 2>/dev/null || { bad "netjail2 build"; exit 1; }
declare -A WANT=(
  [s02-tools]="json_repair's result taken from the recording"
  [s03-shapes]="emoji_filter on each text part's first chunk|with arguments pydantic accepted and the schema doesn't: run as sent"
  [s05-errors]="Code Puppy sends the same request again|HTTP 400: Code Puppy doesn't retry this"
  [s06-subagents]="sub-agent planning-agent-|sub-agent qa-kitten-|sub-agent code-puppy-"
  [s08-compact]="compaction: when and how much"
  [s10-budget]="exceeded max retries count of 3"
  [s12-compact-mix]="compaction: when and how much (2 messages kept)"
  [s13-emoji]="emoji_filter on each text part's first chunk; parts joined by a blank line) (10×)"
)
echo "== scenarios (Code Puppy's own requests through the recorder)"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$V" "$S/netjail2" "$f" "$S/cap" > "$S/cap-$name.out" 2>&1
  sed 's/^/  /' "$S/cap-$name.out" | cut -c1-160
  rec="$S/cap/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  "$PY" -I "$ENTRY/run.py" replay "$rec" > "$S/cap/$name.report" 2>&1
  tok=$(grep -E '^(TOKEN|NOT TOKEN)' "$S/cap/$name.report"); wire=$(grep -E '^(WIRE|NOT WIRE)' "$S/cap/$name.report")
  echo "  $name: $tok | $wire"
  n=$(grep -c . "$rec")
  case "$tok" in "TOKEN-IDENTICAL ($n of $n "*) ;; *) bad "$name: $tok (see $S/cap/$name.report)";; esac
  case "$wire" in "WIRE-IDENTICAL ($n requests)") ;; *) bad "$name: $wire";; esac
  if [ -n "${WANT[$name]:-}" ]; then
    IFS='|' read -r -a pats <<< "${WANT[$name]}"
    for p in "${pats[@]}"; do grep -qF -- "$p" "$S/cap/$name.report" || bad "$name: no '$p' in the report"; done
  fi
  other=$(grep -v -E "child exited|REFUSED connect pid [0-9]+ to (unix:/var/run/nscd/socket|127\.0\.0\.53:53 \(DNS\))|\(allowed\)" "$S/cap/$name/jail.log" | head -3)
  [ -z "$other" ] || bad "$name: unexpected network attempts: $other"
  python3 -I - "$rec" "$name" <<'PY' || fail=1
import json, sys
want = {"accept": "application/json", "content-type": "application/json", "user-agent": "Code-Puppy/0.0.971",
        "x-stainless-lang": "python", "x-stainless-package-version": "3.60.0", "x-stainless-os": "Linux",
        "x-stainless-arch": "x64", "x-stainless-runtime": "CPython", "x-stainless-runtime-version": "3.13.14",
        "x-stainless-async": "async:asyncio", "x-stainless-read-timeout": "180"}
for l in open(sys.argv[1]):
    e = json.loads(l)
    h = {k.lower(): v for k, v in e["req_headers"].items()}
    bad = {k: h.get(k) for k, v in want.items() if h.get(k) != v}
    if bad or e.get("url_path") != "/v1/chat/completions" or h.get("x-stainless-retry-count") not in ("0", "1", "2"):
        print(f"FAIL: {sys.argv[2]} request {e.get('seq')}: headers {bad} path {e.get('url_path')}")
        sys.exit(1)
PY
done
echo "== harness files"
(cd "$MOUSEION" && "$PY" -I "$HERE/build_yaml.py" "$S/cap" --check) || bad "the harness files differ from build_yaml.py's"
"$PY" -I - "$S/cap/s01-text" "$MOUSEION/research/code-puppy-versions/system-prompt-0.0.971.txt" <<'PY' || fail=1
import json, re, sys
body = json.loads(json.loads(open(f"{sys.argv[1]}/recording.jsonl").readline())["req_text"])
system = re.sub(r"Your ID is `code-puppy-[0-9a-f]{6}`", "Your ID is `code-puppy-${AGENT_ID6}`", body["messages"][0]["content"])
ok = system == open(sys.argv[2], encoding="utf-8").read()
print(("  main prompt equals the research's capture" if ok else "FAIL: the recorded prompt differs from the research's")
      + f" ({len(system)} characters)")
sys.exit(0 if ok else 1)
PY
echo "== port check (tools.py against Code Puppy's own pipeline)"
mkdir -p "$S/pc-home"
out=$(cd "$S/pc-home" && env -i HOME="$S/pc-home" PATH=/usr/bin:/bin LANG=C.UTF-8 "$S/netjail2" "$S/pc-jail.log" - \
  "$V/bin/python" -I "$HERE/port_check.py" "$ENTRY" 2>&1)
echo "$out" | grep -E "^(FAIL|NOTE)"; echo "$out" | grep -E "calls compared|floats|strings" | sed 's/^/  /'
echo "$out" | grep -qx "ALL OK" || bad "port check"
echo "== tampering"
python3 -I "$HERE/tamper.py" "$S/cap" >/dev/null
r() { "$PY" -I "$ENTRY/run.py" replay "$S/cap/$1/recording.jsonl" > "$S/cap/$1.report" 2>&1; }
r onebyte && bad "one-byte change: NOT caught"
grep -q "^request 3 (seq 3, code-puppy-[0-9a-f]*): 1 differences" "$S/cap/onebyte.report" \
  && grep -q "^NOT WIRE-IDENTICAL: first difference at request 3" "$S/cap/onebyte.report" \
  && echo "  one-byte change: caught at request 3's argument text" || bad "the one-byte change was not caught at request 3"
r cut; grep -q "^TOKEN-IDENTICAL AS FAR AS RECORDED" "$S/cap/cut.report" && echo "  cut recording: as far as recorded" \
  || bad "cut recording: $(grep -E '^(TOKEN|NOT)' "$S/cap/cut.report")"
r synthetic-abandoned && grep -q "Code Puppy sends the same request again" "$S/cap/synthetic-abandoned.report" \
  && echo "  abandoned attempt: sent again, identical" || bad "synthetic-abandoned"
r synthetic-extra; grep -q "^not replayed: 1 chat request" "$S/cap/synthetic-extra.report" \
  && echo "  extra request: reported as not replayed" || bad "synthetic-extra"
[ "$fail" -eq 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
