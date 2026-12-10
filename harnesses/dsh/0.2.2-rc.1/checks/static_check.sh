#!/usr/bin/env bash
# Static check of the DeepSeek Harness (dsh) 0.2.2-rc.1 rebuild against dsh's own code, offline.
#   checks/static_check.sh <npm install dir> <scratch dir>
# The install dir: `npm ci --ignore-scripts` of checks/install/ (package.json + package-lock.json: @deepseek-ai/dsh
# 0.2.2-rc.1 with pi-ai 1.6.1 and openai 7.59.0, as npm resolved the caret ranges on 2026-11-26; tree in
# checks/install/npm-ls.txt). Unpatched: step 0 checks the lock's integrity of dsh and pi-ai and the sha256 of the files
# whose code the rebuild ports.
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE24 (a Node 24 bin dir).
# 1. checks/run_dsh.sh runs each scenario through the published package as Mouseion's wrapper starts it (`dsh headless
#    --patch … --json --permission-mode danger-full-access -- <task>`), under netjail (loopback only, DNS refused), its
#    base URL on Mouseion's own recorder (proxy/recorder.py) in front of a scripted model (checks/jail_model.py).
# 2. harness.yaml and title.yaml are rebuilt from those renders (build_yaml.py --out) and must equal the files of record.
# 3. run.ts replays each recording: every request the copy builds must be dsh's, byte for byte.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must be reported.
# 5. The research's renders (research/dsh-versions/: prompt, tools, first messages) must come out of the files.
# 6. Only the scenarios' own commands ran; netjail refused nothing (or says what).
set -uo pipefail
INST=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
# 0. the package is the published one
python3 -I - "$INST" "$HERE/install/package-lock.json" <<'PY' || fails=$((fails+1))
import hashlib, json, sys
inst, lock = sys.argv[1], json.load(open(sys.argv[2]))["packages"]
want = {"node_modules/@deepseek-ai/dsh": ("0.2.2-rc.1", "sha512-ijR9UEVYkG15Q/Q79JzvzLBzQOQfc63VLr9n6flpwHPhr5IKn2UxthnSoto/P9l7qGd7pPvI1Ra6TW7LH3oKpg=="),
        "node_modules/@earendil-works/pi-ai": ("1.6.1", None), "node_modules/openai": ("7.59.0", None)}
files = {
    "node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js": "1a3ae58f9b4493e15459cc5000ec80f21b5d3f4a9dea6ffb6bc28e5b8817ae8a",
    "node_modules/@deepseek-ai/dsh-agent-loop/lib/index.js": "a6fa8e0c7c90191caf5f4a3bb5c624a86e9845cf3c79d020b71420d0e20ae4c1",
    "node_modules/@deepseek-ai/dsh-compaction-basic/lib/index.js": "eafe4adbccc2b87377e4839f1a6093ebe1a0858caadc6c3dbffef19cb1dbc54b",
    "node_modules/@deepseek-ai/dsh-tools/lib/shared-DTdn5dXO.js": "d02f0d8f36878313b0dae3a1bba5b77f7db4cffc77a0b72772048a36bacf2cf0",
    "node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js": "6cf2c9b68b2557d5119dd948a91a5f986b0eebc010236b5d5907f1b96da0b06b",
    "node_modules/@earendil-works/pi-ai/dist/api/simple-options.js": "7e80e985f50d968dfd4422ed501d87280236470bff996c8f05f18d220dce1e53",
}
bad = []
for k, (v, integ) in want.items():
    got = json.load(open(f"{inst}/{k}/package.json"))["version"]
    if got != v or lock[k]["version"] != v or (integ and lock[k]["integrity"] != integ): bad.append(f"{k} {got}")
for f, h in files.items():
    if hashlib.sha256(open(f"{inst}/{f}", "rb").read()).hexdigest() != h: bad.append(f)
print("package: " + ("dsh 0.2.2-rc.1, pi-ai 1.6.1, openai 7.59.0; ported files unpatched" if not bad else "DIFFERS: " + ", ".join(bad)))
sys.exit(1 if bad else 0)
PY
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_dsh.sh" "$INST" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: dsh's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/dsh-stderr.txt)"; fails=$((fails+1)); continue
  fi
done
mkdir -p "$OUT/yaml"
if (cd "$ROOT" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$OUT/s1-basic" "$OUT/s2-agents-git" --out "$OUT/yaml" > /dev/null); then
  for y in harness.yaml title.yaml; do
    if cmp -s "$OUT/yaml/$y" "$ENTRY/$y"; then echo "$y: equal to the file rebuilt from dsh's renders"
    else echo "$y: DIFFERS from the file rebuilt from dsh's renders (diff $OUT/yaml/$y $ENTRY/$y)"; fails=$((fails+1)); fi
  done
else echo "build_yaml: a template doesn't give dsh's bytes back"; fails=$((fails+1)); fi
total=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  [ -s "$OUT/$s/recording.jsonl" ] || continue
  read -r -a RARGS <<< "$(python3 -I -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("replay", [])))' "$f")" || true
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" "${RARGS[@]}" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt" || echo "no verdict (see $OUT/$s.report.txt)")
  n=$(grep -cE "^(main|title|summary) [0-9]+ \(seq" "$OUT/$s.report.txt"); total=$((total+n))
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
    i = t.find('ls -la #K:b1\\"}')
    if not done and e.get("url_path") == "/v1/chat/completions" and i >= 0:
        e["req_text"] = t[:i] + "L" + t[i + 1:]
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
import glob, json, os, sys
out, scen = sys.argv[1], sys.argv[2]
ran, unexpected, refused = 0, [], []
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    sc = json.load(open(f))
    allowed = set()
    for r in sc.get("replies", []):
        for c in r.get("calls", []):
            if c["name"] == "bash":
                try: allowed.add(json.loads("".join(c["args"]) if isinstance(c["args"], list) else c["args"])["command"])
                except Exception: pass
        acc = {}
        for d in r.get("deltas", []):
            for tc in d.get("tool_calls", []):
                a = acc.setdefault(tc.get("index", 0), {"name": "", "args": ""})
                a["name"] = a["name"] or tc.get("function", {}).get("name", "")
                a["args"] += tc.get("function", {}).get("arguments", "")
        for a in acc.values():
            if a["name"] == "bash":
                try: allowed.add(json.loads(a["args"])["command"])
                except Exception: pass
    try: lines = [json.loads(l) for l in open(os.path.join(out, s, "driver.jsonl"))]
    except FileNotFoundError: lines = []
    for e in lines:
        if e["kind"] == "spawnSync" and e["file"] == "systemd-run": continue  # dsh's start-up probe; not on PATH here
        if e["file"] == "bash" and e["argv"][:1] == ["-c"]:
            ran += 1
            if e["argv"][1] not in allowed: unexpected.append(f"{s}: {e['argv'][1][:80]}")
        else: unexpected.append(f"{s}: {e['file']} {' '.join(e['argv'])[:80]}")
    try: refused += [f"{s}: {l.strip()}" for l in open(os.path.join(out, s, "netjail.log")) if "REFUSED" in l]
    except FileNotFoundError: pass
print(f"processes: {ran} shell commands, all the scenarios' own" if not unexpected else "UNEXPECTED processes: " + "; ".join(unexpected))
print("network: netjail refused nothing (dsh made no connection but the loopback model)" if not refused else "netjail refused: " + "; ".join(refused))
sys.exit(1 if unexpected else 0)
PY
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
