#!/usr/bin/env bash
# Static check of the omp (oh-my-pi) 19.2.1 rebuild against omp's own released binary, offline.
#   checks/static_check.sh <omp-linux-x64> <scratch dir> [<omp source checkout at v19.2.1>]
# The binary: the GitHub release asset v19.2.1/omp-linux-x64, unpatched (step 0 checks its sha256 against the
# release's SHA256SUMS.txt value). The source checkout (optional): tag v19.2.1, for step 0's check that the two vendored
# files are omp's own.
# Env: NETJAIL (built from tools/netjail/netjail.c: loopback only, DNS refused, also through write(2)).
# 1. checks/run_omp.sh runs each scenario through the binary as Mouseion's wrapper starts it (`omp -p --mode json
#    --model kit/kit.glm-5.3-flash --thinking high --session-dir … "<task>"`, the wrapper's models.yml and config.yml),
#    under netjail, its base URL on Mouseion's own recorder (proxy/recorder.py) in front of a scripted model
#    (checks/jail_model.py).
# 2. harness.yaml, title.yaml and card.yaml are rebuilt from those renders (build_yaml.py --out) and must equal the files
#    of record.
# 3. run.ts replays each recording: every request the copy builds must be omp's, byte for byte, headers' shapes too.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must be reported.
# 5. The research's renders (research/omp-versions/: prompt, tools, first message) must come out of the files.
# 6. Only the scenarios' own shell commands ran (omp's bash is in-process: checked from omp's session files); the
#    network refusals are listed (omp's catalog lookups at start).
set -uo pipefail
OMP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); OUT=$(mkdir -p "$2" && cd "$2" && pwd); SRC=${3:-}
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
# 0. the binary is the published one; the vendored files are omp's
want=e8b937f9bf023baa147bdd300ad5421af0a6ef8b1f350c47a9a93d5fca94feca
got=$(sha256sum "$OMP" | cut -d' ' -f1)
if [ "$got" = "$want" ]; then echo "binary: omp-linux-x64 19.2.1, sha256 $want (the release's), unpatched"
else echo "binary: DIFFERS (sha256 $got, want $want)"; fails=$((fails+1)); fi
python3 -I - "$ENTRY/vendor" "$SRC" <<'PY' || fails=$((fails+1))
import hashlib, sys, os
vendor, src = sys.argv[1], sys.argv[2]
want = {"json-lexer.ts": "c3ccb7932cd36a39db5c6a2f0cd331c8f91dddb56e621aa29b1f61b4c35757ef",
        "json-parse.ts": "9a5dc5dd2a180fae6066ada73bde5cf3652c1853cf249ca862d60a6631538893"}
bad = []
for name, h in want.items():
    text = open(os.path.join(vendor, name)).read()
    body = text.split("// ---- original file follows ----\n", 1)[1].replace('from "./json-lexer.js";', 'from "./json-lexer";')
    if hashlib.sha256(body.encode()).hexdigest() != h: bad.append(f"vendor/{name}")
    if src and hashlib.sha256(open(os.path.join(src, "packages/utils/src", name), "rb").read()).hexdigest() != h: bad.append(f"source {name}")
print("vendored: json-lexer.ts, json-parse.ts are omp's (sha256" + (", source checked)" if src else ")") if not bad else "vendored: DIFFERS: " + ", ".join(bad))
sys.exit(1 if bad else 0)
PY
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_omp.sh" "$OMP" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: omp's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/omp-stderr.txt)"; fails=$((fails+1)); continue
  fi
done
mkdir -p "$OUT/yaml"
if (cd "$ROOT" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$OUT" --out "$OUT/yaml" > /dev/null); then
  for y in harness.yaml harness-nopy.yaml title.yaml card.yaml; do
    if cmp -s "$OUT/yaml/$y" "$ENTRY/$y"; then echo "$y: equal to the file rebuilt from omp's renders"
    else echo "$y: DIFFERS from the file rebuilt from omp's renders (diff $OUT/yaml/$y $ENTRY/$y)"; fails=$((fails+1)); fi
  done
else echo "build_yaml: a template doesn't give omp's bytes back"; fails=$((fails+1)); fi
total=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  [ -s "$OUT/$s/recording.jsonl" ] || continue
  win=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("window", 200000))' "$f")
  mapfile -t rargs < <(python3 -I -c 'import json,sys; [print(a) for a in json.load(open(sys.argv[1])).get("replay_args", [])]' "$f")
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --window "$win" ${rargs[@]+"${rargs[@]}"} --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt" || echo "no verdict (see $OUT/$s.report.txt)")
  n=$(grep -cE "^(main|handoff|title|card) [0-9]+ \(seq" "$OUT/$s.report.txt"); total=$((total+n))
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: $verdict (see $OUT/$s.report.txt)"; fails=$((fails+1));;
  esac
done
echo "requests compared: $total"
python3 -I - "$OUT/s1-basic/recording.jsonl" "$OUT/s1-onebyte.jsonl" "$OUT/s1-probe.jsonl" <<'PY'
import json, sys
src, dst, probe = sys.argv[1:4]
lines = [l for l in open(src).read().split("\n") if l]
out, done = [], False
for line in lines:
    e = json.loads(line)
    t = e.get("req_text", "")
    i = t.find('echo hi && ls\\"}')
    if not done and e.get("url_path") == "/v1/chat/completions" and i >= 0:
        e["req_text"] = t[:i] + "E" + t[i + 1:]
        line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out) + "\n")
extra = {"seq": 99, "ts": 0, "method": "GET", "path": "/models", "url_path": "/v1/models", "req_headers": {}, "req_text": "", "status": 200, "resp_headers": {}, "resp_text": "{}"}
open(probe, "w").write("\n".join(lines + [json.dumps(extra)]) + "\n")
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"); $(grep -m1 'arguments' "$OUT/s1-onebyte.report.txt" | cut -c1-100)...)"
fi
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-probe.jsonl" > "$OUT/s1-probe.report.txt" 2>&1); then
  echo "unsent request: NOT reported"; fails=$((fails+1))
else
  echo "unsent request: reported ($(grep '^WIRE' "$OUT/s1-probe.report.txt"))"
fi
(cd "$ROOT" && node --import tsx "$HERE/research_check.ts") || fails=$((fails+1))
python3 -I - "$OUT" "$HERE/scenarios" <<'PY' || fails=$((fails+1))
import glob, json, os, re, sys
out, scen = sys.argv[1], sys.argv[2]
ran, unexpected, refused, dbus, other = 0, [], {}, 0, []
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    sc = json.load(open(f))
    allowed = set()
    for r in sc.get("replies", []):
        calls = list(r.get("calls", []))
        for d in r.get("deltas", []):
            for tc in d.get("tool_calls", []):
                calls.append({"name": tc.get("function", {}).get("name"), "args": tc.get("function", {}).get("arguments", ""), "index": tc.get("index")})
        args_by_index = {}
        for c in calls:
            if "index" in c:
                a = args_by_index.setdefault(c["index"], {"name": None, "args": ""})
                a["name"] = a["name"] or c["name"]; a["args"] += c["args"]
            elif c["name"] == "bash":
                try: allowed.add(json.loads("".join(c["args"]) if isinstance(c["args"], list) else c["args"])["command"])
                except Exception: pass
        for a in args_by_index.values():
            if a["name"] == "bash":
                try: allowed.add(json.loads(a["args"])["command"])
                except Exception: pass
    # omp's bash is in-process: the commands it ran are the bash calls in its session files
    for sess in glob.glob(os.path.join(out, s, "logs", "sessions", "**", "*.jsonl"), recursive=True):
        for line in open(sess):
            try: e = json.loads(line)
            except ValueError: continue
            m = e.get("message") or {}
            if m.get("role") != "assistant": continue
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "toolCall" and b.get("name") == "bash":
                    cmd = (b.get("arguments") or {}).get("command")
                    if cmd is None: continue
                    ran += 1
                    if cmd not in allowed: unexpected.append(f"{s}: {cmd[:80]}")
    try:
        for l in open(os.path.join(out, s, "netjail.log")):
            mm = re.search(r"REFUSED dns query for '([^']+)'", l)
            if mm:
                name = mm.group(1)
                if ".ts.net" not in name: refused[name] = refused.get(name, 0) + 1  # the host's search-domain retries
            elif "dbus/system_bus_socket" in l: dbus += 1
            elif "REFUSED" in l: other.append(f"{s}: {l.strip()[:100]}")
    except FileNotFoundError: pass
print(f"processes: {ran} bash calls in omp's sessions, all the scenarios' own" if not unexpected else "UNEXPECTED commands: " + "; ".join(unexpected))
print("network: netjail refused DNS lookups of " + ", ".join(sorted(refused)) + " (omp's catalog refreshes at start)"
      + (f" and {dbus} connections to the system D-Bus" if dbus else "") + "; no model request left loopback"
      + ("; OTHER refusals: " + "; ".join(other) if other else ""))
sys.exit(1 if unexpected or other else 0)
PY
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
