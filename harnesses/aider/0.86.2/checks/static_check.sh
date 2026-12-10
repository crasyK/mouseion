#!/usr/bin/env bash
# The Aider 0.86.2 static check: Aider's own code (the published wheel, pinned by sha256, unpatched), offline, through
# a test instance of Mouseion's recorder in front of a scripted model, replayed through the rebuild.
#
#   harnesses/aider/0.86.2/checks/static_check.sh <aider_chat-0.86.2-py3-none-any.whl> <scratch dir>
#
# 1. A Python 3.12 venv with the wheel and its exact pins (uv; `uv pip freeze` kept in <scratch>/freeze.txt; must
#    hold litellm 1.81.10 and openai 2.20.0, the wire's writers).
# 2. harness.yaml, commit.yaml, summary.yaml equal what build_yaml.py writes from Aider's prompt sources.
# 3. Every scenario (checks/scenarios/*.json) through capture.py: Aider's `main()` with Harbor's argv and the
#    wrapper's flags in a git-snapshotted scratch task folder, inside netjail (loopback only; DNS refused and logged)
#    and aider_jailed.py (every other connect refused and logged, LiteLLM's cost-map fetch included) → recorder →
#    kit_stub.py. Each recording must replay token-, byte- and wire-identical; the guard and jail logs may hold only
#    refused DNS lookups; scenario-specific lines must be in the report.
# 4. The container-locale system prompt equals research/aider-versions/system-prompt-0.86.2.txt.
# 5. A one-byte change in a recorded request must be caught; so must a recording cut before its last request.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ENTRY=$(dirname "$HERE")
MOUSEION=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
PY="$TOP/.venv/bin/python"
WHL=$1; S=$2
mkdir -p "$S"; S=$(cd "$S" && pwd)
fail=0; bad() { echo "FAIL: $*"; fail=1; }
want=64f6a0c66c9f4633ad9f479bca3e64ebcba02b9da03c6b604b74a44736b2416e
got=$(sha256sum "$WHL" | cut -d' ' -f1)
[ "$got" = "$want" ] || { bad "wheel sha256 $got (want $want)"; exit 1; }
echo "== aider_chat-0.86.2 wheel: sha256 as pinned"
V="$S/venv-aider"
if [ ! -x "$V/bin/python" ]; then
  uv venv -q --python 3.12 "$V" && uv pip install -q --python "$V/bin/python" "$WHL" pip || { bad "venv"; exit 1; }
fi
uv pip freeze --python "$V/bin/python" > "$S/freeze.txt" 2>/dev/null
grep -qx 'litellm==1.81.10' "$S/freeze.txt" && grep -qx 'openai==2.20.0' "$S/freeze.txt" \
  && grep -qE '^aider-chat( @ file://.*/aider_chat-0\.86\.2-py3-none-any\.whl|==0\.86\.2)$' "$S/freeze.txt" \
  || bad "the venv does not hold aider-chat 0.86.2, litellm 1.81.10, openai 2.20.0"
echo "== venv: aider-chat 0.86.2 (the wheel), $(grep -E '^(litellm|openai|httpx|tiktoken)==' "$S/freeze.txt" | tr '\n' ' ')"
SITE=$("$V/bin/python" -I -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
[ -x "$S/netjail" ] || gcc -O2 -o "$S/netjail" "$TOP/tools/netjail/netjail.c" 2>/dev/null || { bad "netjail build"; exit 1; }
echo "== harness files"
"$PY" -I "$HERE/build_yaml.py" "$SITE/aider" --check || bad "harness files differ from build_yaml.py"
declare -A WANT=(
  [first]="the lint report|the reply names repo file"
  [summary]="a summary request follows|copied the history before"
  [summary-late]="copied the history after|the summary replaces the history"
  [summary-split]="splits after message"
  [summary-exit]="came in after Aider's run ended|identical, same bytes"
  [binary]="can't be read as text|Aider drops it from the chat"
  [retry]="Aider sends the same request again"
  [gaveup]="Aider gives up"
  [malformed]="request 2 (seq 2, main): identical"
  [reasoning-only]="request 2 (seq 2, main): identical"
  [quad]="identical, same bytes"
  [url]="the scraped page"
)
echo "== scenarios (Aider's own requests through the recorder)"
for f in "$HERE"/scenarios/*.json; do
  name=$(basename "$f" .json)
  python3 -I "$HERE/capture.py" "$V/bin/python" "$S/netjail" "$f" "$S/cap" | sed 's/^/  /'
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
    for p in "${pats[@]}"; do grep -q -- "$p" "$S/cap/$name.report" || bad "$name: no '$p' in the report"; done
  fi
  python3 -I - "$S/cap/$name" <<'PY' || fail=1
import json, sys
d = sys.argv[1]
guard = [json.loads(l) for l in open(f"{d}/guard.jsonl").read().split("\n") if l.strip()]
other = [g for g in guard if not ("exit" in g or "late_summarizer" in g
         or (g.get("refused") == "dns" and g.get("host") in ("pypi.org", "raw.githubusercontent.com", "example.com")))]
jail = [l for l in open(f"{d}/jail.log").read().split("\n") if l.strip() and "child exited" not in l
        and "REFUSED dns query" not in l and "dns socket, allowed; sends refused" not in l]
if other or jail:
    print(f"FAIL: {d}: unexpected network attempts: {other[:3]} {jail[:3]}")
    sys.exit(1)
PY
done
echo "== system prompt (container locale) against the research's capture"
"$PY" -I - "$S/cap/regexlog/recording.jsonl" "$MOUSEION/research/aider-versions/system-prompt-0.86.2.txt" <<'PY' || fail=1
import json, sys
line = json.loads(open(sys.argv[1]).read().split("\n")[0])
system = json.loads(line["req_text"])["messages"][0]["content"]
ok = system == open(sys.argv[2], encoding="utf-8").read()
print(("  equal" if ok else "FAIL: the recorded system prompt differs from the research's") + f" ({len(system)} characters)")
sys.exit(0 if ok else 1)
PY
echo "== tampering"
"$PY" -I - "$S/cap/first/recording.jsonl" "$S/onebyte.jsonl" "$S/cut.jsonl" <<'PY'
import json, sys
lines = [l for l in open(sys.argv[1]).read().split("\n") if l.strip()]
out, done = [], False
for l in lines:
    e = json.loads(l)
    t = e.get("req_text", "")
    i = t.find("let me look at it first.")
    if not done and i >= 0:
        e["req_text"] = t[:i] + "L" + t[i + 1:]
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
if "$PY" -I "$ENTRY/run.py" replay "$S/cut.jsonl" > "$S/cut.report" 2>&1; then
  bad "cut recording: reported as complete"
else
  echo "  cut recording: caught ($(grep -m1 -E '^(TOKEN|NOT)' "$S/cut.report"))"
fi
[ "$fail" -eq 0 ] && echo "ALL OK" || echo "FAILED"
