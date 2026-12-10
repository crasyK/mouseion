#!/usr/bin/env bash
# The Mistral Vibe 3.1.5 static check: Vibe's own program (the published wheel, pinned by sha256, unpatched),
# offline, through a test instance of Mouseion's recorder in front of a scripted model, replayed through the rebuild.
#
#   harnesses/mistral-vibe/3.1.5/checks/static_check.sh <mistral_vibe-3.1.5-cp312-abi3-manylinux_2_28_x86_64.whl> <scratch dir>
#
# 1. A Python 3.12 venv with the wheel and its exact pins (uv; `uv pip freeze` kept in <scratch>/freeze.txt; must
#    hold httpx2 2.16.0, the wire's writer, and the 100 pins' resolution).
# 2. Every scenario (checks/scenarios/*.json, checks/compaction-captures/<name>.json) through capture.py: the venv's
#    `vibe` (vibe-rs + the Python app server) with Harbor's argv and config.toml in a scratch task folder, inside
#    netjail (loopback only; DNS refused and logged) → recorder → kit_stub.py. Each recording must replay token-,
#    byte- and wire-identical through run.py; the jail log may hold nothing but the child's exit.
# 3. harness.yaml equals what build_yaml.py writes from the text and git captures (prompt and tools are Vibe's).
# 4. The prompt without git or AGENTS.md equals research/mistral-vibe-versions/system-prompt-3.1.5.txt.
# 5. compaction_check.py: the compaction module against the fresh compaction captures and the stored ones
#    (compaction-captures/*.jsonl, with Vibe's own session checkpoints).
# 6. A one-byte change in a recorded request must be caught; so must a recording cut before its last request.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
WHL=$1; S=$2
mkdir -p "$S"; S=$(cd "$S" && pwd)
fail=0; bad() { echo "FAIL: $*"; fail=1; }
want=ff9237c3457ef74341fd99f1847649d769d976f3f93bba2a31f950369303e7ca
got=$(sha256sum "$WHL" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "wheel sha256 $got (want $want)"; exit 1; }
echo "== mistral_vibe-3.1.5 wheel: sha256 as pinned"
V="$S/venv-vibe"
if [ ! -x "$V/bin/vibe" ]; then
  uv venv -q --python 3.12 "$V" && uv pip install -q --python "$V/bin/python" "$WHL" || { bad "venv"; exit 1; }
fi
uv pip freeze --python "$V/bin/python" > "$S/freeze.txt" 2>/dev/null
grep -qx 'httpx2==2.16.0' "$S/freeze.txt" && grep -qx 'mistralai-vibe-harness==0.1.22' "$S/freeze.txt" \
  && grep -qE '^mistral-vibe( @ file://.*/mistral_vibe-3\.1\.5-cp312-abi3-manylinux_2_28_x86_64\.whl|==3\.1\.5)$' "$S/freeze.txt" \
  || bad "the venv does not hold mistral-vibe 3.1.5 with httpx2 2.16.0"
echo "== venv: mistral-vibe 3.1.5 (the wheel), $(grep -c . "$S/freeze.txt") packages, $(grep -E '^(httpx2|pydantic)==' "$S/freeze.txt" | tr '\n' ' ')"
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
declare -A WANT=(
  [git]="Vibe sends the same request again"
  [quirks]="output limit: the reply is discarded|only nameless tool calls"
  [compact]="compaction 1"
  [compact2]="compaction 1"
  [verbatim]="compaction 1: the context becomes 5 message(s) (2 kept)"
  [chain]="compaction 2"
  [reduced]="compaction 1"
  [cutoff]="compaction 1"
)
echo "== scenarios (Vibe's own requests through the recorder)"
for f in "$HERE"/scenarios/*.json "$HERE"/compaction-captures/*.json; do
  case "$f" in *.checkpoint.json) continue;; esac
  name=$(basename "$f" .json)
  for try in 1 2; do  # the app server's start can time out reading the system keyring on a loaded machine
    python3 -I "$HERE/capture.py" "$V" "$S/netjail" "$f" "$S/cap" > "$S/cap-$name.out" 2>&1
    [ "$(cat "$S/cap/$name/exit.txt" 2>/dev/null)" = "0" ] && break
  done
  sed 's/^/  /' "$S/cap-$name.out"
  rec="$S/cap/$name/recording.jsonl"
  [ -f "$rec" ] || { bad "$name: no recording"; continue; }
  w=$(python3 -I -c "import json,re,sys;s=json.load(open(sys.argv[1]));m=re.search(r'max_context_length = (\d+)',s.get('config_extra',''));print(m.group(1) if m else '')" "$f")
  "$PY" -I "$ENTRY/run.py" replay "$rec" ${w:+--window "$w"} > "$S/cap/$name.report" 2>&1
  tok=$(grep -E '^(TOKEN|NOT TOKEN)' "$S/cap/$name.report"); wire=$(grep -E '^(WIRE|NOT WIRE)' "$S/cap/$name.report")
  echo "  $name: $tok | $wire"
  n=$(grep -c . "$rec")
  case "$tok" in "TOKEN-IDENTICAL ($n of $n "*) ;; *) bad "$name: $tok (see $S/cap/$name.report)";; esac
  case "$wire" in "WIRE-IDENTICAL ($n requests)") ;; *) bad "$name: $wire";; esac
  if [ -n "${WANT[$name]:-}" ]; then
    IFS='|' read -r -a pats <<< "${WANT[$name]}"
    for p in "${pats[@]}"; do grep -qF -- "$p" "$S/cap/$name.report" || bad "$name: no '$p' in the report"; done
  fi
  other=$(grep -v "child exited" "$S/cap/$name/jail.log" | head -3)
  [ -z "$other" ] || bad "$name: network attempts: $other"
done
echo "== harness file"
(cd "$MOUSEION" && "$PY" -I "$HERE/build_yaml.py" "$S/cap/text" "$S/cap/git" --check) || bad "harness.yaml differs from build_yaml.py"
echo "== system prompt (no git, no AGENTS.md) against the research's capture"
"$PY" -I - "$S/cap/text" "$MOUSEION/research/mistral-vibe-versions/system-prompt-3.1.5.txt" <<'PY' || fail=1
import json, sys
d = sys.argv[1]
body = json.loads(json.loads(open(f"{d}/recording.jsonl").readline())["req_text"])
system = body["messages"][0]["content"].replace(f"{d}/app", "${CWD}").replace(f"{d}/vibe-home", "${VIBE_HOME}")
ok = system == open(sys.argv[2], encoding="utf-8").read()
print(("  equal" if ok else "FAIL: the recorded system prompt differs from the research's") + f" ({len(system)} characters)")
sys.exit(0 if ok else 1)
PY
echo "== compaction module (fresh captures, then the stored ones with Vibe's checkpoints)"
mkdir -p "$S/fresh"  # compaction_check reads the window from the scenario named like the recording
for n in compact compact2 verbatim chain reduced cutoff; do
  cp "$S/cap/$n/recording.jsonl" "$S/fresh/$n.jsonl"; cp "$HERE/compaction-captures/$n.json" "$S/fresh/$n.json"
done
"$PY" -I "$HERE/compaction_check.py" "$S"/fresh/*.jsonl > "$S/compaction-fresh.txt" 2>&1 \
  && echo "  fresh: $(tail -1 "$S/compaction-fresh.txt")" || bad "compaction_check on the fresh captures (see $S/compaction-fresh.txt)"
"$PY" -I "$HERE/compaction_check.py" > "$S/compaction-stored.txt" 2>&1 \
  && echo "  stored: $(tail -1 "$S/compaction-stored.txt")" || bad "compaction_check on the stored captures (see $S/compaction-stored.txt)"
echo "== tampering"
"$PY" -I - "$S/cap/tools/recording.jsonl" "$S/onebyte.jsonl" "$S/cut.jsonl" <<'PY'
import json, sys
lines = [l for l in open(sys.argv[1]).read().split("\n") if l.strip()]
out, done = [], False
for l in lines:
    e = json.loads(l)
    t = e.get("req_text", "")
    i = t.find('{\\"command\\": \\"ls -la\\"}')
    if not done and i >= 0:
        j = i + len('{\\"command\\": \\"')
        e["req_text"] = t[:j] + "L" + t[j + 1:]
        l, done = json.dumps(e, ensure_ascii=False), True
    out.append(l)
open(sys.argv[2], "w").write("\n".join(out) + "\n")
open(sys.argv[3], "w").write("\n".join(lines[:-1]) + "\n")
PY
if "$PY" -I "$ENTRY/run.py" replay "$S/onebyte.jsonl" > "$S/onebyte.report" 2>&1; then
  bad "one-byte change: NOT caught"
else
  echo "  one-byte change: caught ($(grep -m1 'differences' "$S/onebyte.report" | cut -c1-80))"
fi
if "$PY" -I "$ENTRY/run.py" replay "$S/cut.jsonl" > "$S/cut.report" 2>&1 && ! grep -q "AS FAR AS RECORDED" "$S/cut.report"; then
  bad "cut recording: reported as complete"
else
  echo "  cut recording: caught ($(grep -m1 -E '^(TOKEN|NOT)' "$S/cut.report"))"
fi
[ "$fail" -eq 0 ] && echo "ALL OK" || echo "FAILED"
