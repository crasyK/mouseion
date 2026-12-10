#!/usr/bin/env bash
# The Trae Agent e839e55 static check: Trae's own code, unpatched, offline, through a test instance of Mouseion's
# recorder (its Responses ↔ Chat Completions translation), replayed through the rebuild.
#
#   harnesses/trae-agent/e839e55/checks/static_check.sh <trae-agent archive of e839e559> <scratch dir>
#
# The archive is https://codeload.github.com/bytedance/trae-agent/tar.gz/e839e559ac61bdd0e057c375dd1dee391fee797d
# (sha256 below; the same tree Harbor's `uv tool install … git+https://github.com/bytedance/trae-agent.git@e839e559`
# builds). It is installed, never patched, into the scratch dir as the run's wrapper installs it: `uv tool install
# --python 3.12 -c constraints-uvlock.txt "trae-agent[test,evaluation] @ <archive>"` (the repo's uv.lock versions,
# openai 1.86.0). Set UV_CACHE_DIR / UV_PYTHON_INSTALL_DIR to reuse a cache, TRAE_UV_OFFLINE=1 to install from it
# without network. Then: the installed trae_agent files against the archive (byte for byte) and the installed versions
# against research's freeze-uvlock.txt; harness.yaml against build_yaml.py; every scenario through capture.py (trae-cli
# in netjail → proxy/recorder.py → kit_stub.py, all on 127.0.0.1; the only commands Trae runs are the scenario's own:
# echo, cat in a scratch folder), each recording replayed, its headers checked; then the one-byte change and the
# synthetic recordings.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
R="$MOUSEION/research/trae-agent-versions"
ARCHIVE=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); S=$2
mkdir -p "$S"
S=$(cd "$S" && pwd)
fail=0; say() { echo "$*"; }; bad() { echo "FAIL: $*"; fail=1; }
want=4d5e918ca543d983fd07c5cdee5802de65fb37e05209151e47eac5de59a268a3
got=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "archive sha256 $got (want $want)"; exit 1; }
say "== Trae Agent e839e559: archive sha256 as pinned"
TOOL="$S/trae-tool"
TRAE="$TOOL/bin/trae-cli"
if [ ! -x "$TRAE" ]; then
  say "== installing into $TOOL (uv tool install -c constraints-uvlock.txt)"
  mkdir -p "$TOOL"
  UV_TOOL_DIR="$TOOL/tools" UV_TOOL_BIN_DIR="$TOOL/bin" UV_CACHE_DIR="${UV_CACHE_DIR:-$TOOL/cache}" \
    UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$TOOL/python}" UV_CONCURRENT_DOWNLOADS=4 \
    uv tool install ${TRAE_UV_OFFLINE:+--offline} --python 3.12 -c "$R/drivers/constraints-uvlock.txt" \
    "trae-agent[test,evaluation] @ file://$ARCHIVE" > "$TOOL/install.log" 2>&1 || { bad "install (see $TOOL/install.log)"; exit 1; }
fi
TPY="$TOOL/tools/trae-agent/bin/python"
SITE=$("$TPY" -I -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")
rm -rf "$S/src" && mkdir -p "$S/src" && tar -xzf "$ARCHIVE" -C "$S/src"
SRC=$(ls -d "$S"/src/trae-agent-*)
python3 -I - "$SRC/trae_agent" "$SITE/trae_agent" <<'PY' || fail=1
import sys
from pathlib import Path
a, b = Path(sys.argv[1]), Path(sys.argv[2])
fa = {p.relative_to(a) for p in a.rglob("*.py")}
fb = {p.relative_to(b) for p in b.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
missing = sorted(str(p) for p in fa - fb)
differ = sorted(str(p) for p in fb if not (a / p).is_file() or (a / p).read_bytes() != (b / p).read_bytes())
print(f"  installed trae_agent: {len(fb)} files, {len(fa)} .py in the archive; missing {missing or 'none'}; "
      f"different {differ or 'none'}")
sys.exit(1 if missing or differ else 0)
PY
uv pip freeze --python "$TPY" 2>/dev/null | grep -v '^trae-agent' > "$S/freeze.txt"
if diff -q "$S/freeze.txt" <(grep -v '^trae-agent' "$R/drivers/freeze-uvlock.txt") >/dev/null; then
  say "== installed versions = research's freeze-uvlock.txt ($(wc -l < "$S/freeze.txt") packages; $(grep -E '^openai==' "$S/freeze.txt"))"
else bad "installed versions differ from freeze-uvlock.txt"; diff "$S/freeze.txt" <(grep -v '^trae-agent' "$R/drivers/freeze-uvlock.txt") | head; fi
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$R/drivers/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
say "== harness file"
"$PY" -I "$HERE/build_yaml.py" --check || bad "harness.yaml differs from build_yaml.py"
verdict() {  # <recording> <expected token prefix> <expected wire prefix>
  out=$("$PY" -I "$ENTRY/run.py" replay "$1"); tok=$(echo "$out" | grep -E '^(TOKEN|NOT TOKEN)'); wire=$(echo "$out" | grep -E '^(WIRE|NOT WIRE)')
  echo "  $tok | ${wire:0:60}"
  case "$tok" in "$2"*) ;; *) bad "$1: $tok"; echo "$out" | grep -E '^  |differences' | head -8;; esac
  case "$wire" in "$3"*) ;; *) bad "$1: $wire";; esac
}
say "== scenarios (Trae's own requests through the recorder's Responses translation)"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$TRAE" "$S/netjail" "$f" "$S"
  rec="$S/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  verdict "$rec" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
  "$PY" -I "$ENTRY/run.py" replay "$rec" | grep -q "identical JSON (bytes differ" && bad "$name: a request is identical only as JSON"
  grep -v "child exited" "$S/$name/jail.log" | grep . && bad "$name: the jail log has entries (an outside connection or DNS query)"
  python3 -I - "$rec" "$name" <<'PY' || fail=1
import json, sys
lines = [json.loads(l) for l in open(sys.argv[1]).read().split("\n") if l.strip()]
want = ["Host", "Accept-Encoding", "Connection", "Accept", "Content-Type", "User-Agent", "X-Stainless-Lang",
        "X-Stainless-Package-Version", "X-Stainless-OS", "X-Stainless-Arch", "X-Stainless-Runtime",
        "X-Stainless-Runtime-Version", "X-Stainless-Async", "x-stainless-retry-count", "x-stainless-read-timeout",
        "Content-Length"]  # Authorization is stripped by the recorder
bad = [e["seq"] for e in lines if list(e["req_headers"]) != want or e["req_headers"]["User-Agent"] != "OpenAI/Python 1.86.0"
       or e["req_headers"]["X-Stainless-Package-Version"] != "1.86.0" or e.get("translated") != "responses"]
if bad:
    print(f"FAIL: {sys.argv[2]}: unexpected request headers or route at seq {bad}")
sys.exit(1 if bad else 0)
PY
done
say "== one-byte change and synthetic recordings"
python3 -I "$HERE/tamper.py" "$S"
out=$("$PY" -I "$ENTRY/run.py" replay "$S/onebyte/recording.jsonl"); echo "$out" | grep -E "differences|^  \\$|^NOT" | head -4
echo "$out" | grep -q '^request 2 (seq 2): 1 differences' && echo "$out" | grep -q '^  \$.input\[3\].arguments' || bad "the one-byte change was not caught at request 2's argument text"
verdict "$S/synthetic-cut/recording.jsonl" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED ("
verdict "$S/synthetic-exhausted/recording.jsonl" "TOKEN-IDENTICAL (" "WIRE-IDENTICAL ("
verdict "$S/synthetic-short/recording.jsonl" "TOKEN-IDENTICAL AS FAR AS RECORDED (" "WIRE-IDENTICAL AS FAR AS RECORDED ("
out=$("$PY" -I "$ENTRY/run.py" replay "$S/synthetic-extra/recording.jsonl"); echo "$out" | grep -E "^NOT|^TOKEN"
echo "$out" | grep -q "^NOT WIRE-IDENTICAL: first difference at request 4 of 4 recorded, 3 from the copy" || bad "the extra request was not reported"
[ $fail = 0 ] && echo "ALL OK" || echo "FAILED"
exit $fail
