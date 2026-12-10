#!/usr/bin/env bash
# Static check of the Continue CLI (`cn`) 1.5.47 rebuild against cn's own code, offline.
#   checks/static_check.sh <npm install dir> <scratch dir>
# The install dir: `npm ci --ignore-scripts` of checks/install/ (package.json + package-lock.json: @continuedev/cli 1.5.47
# and its runtime dependencies as npm resolved them on 2026-11-26; the same lock the wrapper installs from).
# Unpacked and unpatched: step 0 checks the lock's integrity of the package (the npm tarball, sha256 bcf43fd5…3724)
# and the sha256 of the bundle whose code the rebuild ports (dist/index.js) and of its launcher (dist/cn.js).
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE22 (a Node 22 bin dir; 22.23.1 as the
# wrapper pins it). REUSE=1 keeps recordings already in the scratch dir.
# 1. checks/run_cn.sh runs each scenario through the published package as the wrapper starts it (its config file,
#    `cn -p --auto --config … <task>`, its environment), every process under netjail (loopback only, DNS refused), its
#    base URL on Mouseion's own recorder (proxy/recorder.py) in front of a scripted model (checks/jail_model.py).
# 2. harness.yaml and harness-rg.yaml are rebuilt from those renders (build_yaml.py --out) and must equal the files of
#    record.
# 3. run.ts replays each recording: every request the copy builds (main, compaction) must be cn's, byte for byte, with
#    cn's headers.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must be reported.
# 5. The research's renders (research/continue-cli-versions/) must come out of the file.
# 6. Only the scenarios' own shell commands ran (plus cn's own probes, listed); netjail refused only lookups of
#    api.continue.dev (cn's start-up version check, which stays as shipped).
set -uo pipefail
INST=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
# 0. the package is the published one
python3 -I - "$INST" "$HERE/install/package-lock.json" <<'PY' || fails=$((fails+1))
import hashlib, json, sys
inst, lock = sys.argv[1], json.load(open(sys.argv[2]))["packages"]
k = "node_modules/@continuedev/cli"
integ = "sha512-gtpewV3RoIOD9dyTtKIBi1SY0VOHRu3Ehe7C/mmnswm+j34MPyrcQhQaWj/m+jdfGO4fNIKdrgGIlLso1ULDFw=="
want = {
    "dist/index.js": "500cf1ae9637ba397fcb5ae0856fdd31b9ad49ba45a32e277477452be196e5d6",
    "dist/cn.js": "8b9c1d5bff438d558b537e1e8436ae645728bd6f100fa6e7a2a810d01413e18f",
}
bad = []
got = json.load(open(f"{inst}/{k}/package.json"))["version"]
if got != "1.5.47" or lock[k]["version"] != "1.5.47" or lock[k]["integrity"] != integ: bad.append(f"{k} {got}")
for f, h in want.items():
    if hashlib.sha256(open(f"{inst}/{k}/{f}", "rb").read()).hexdigest() != h: bad.append(f)
print("package: " + ("@continuedev/cli 1.5.47 (the npm tarball's integrity); bundle unpatched" if not bad else "DIFFERS: " + ", ".join(bad)))
sys.exit(1 if bad else 0)
PY
RUNS="$ROOT/runs/2026-11-27-continue-cli-rec1"
if cmp -s "$HERE/install/package-lock.json" "$RUNS/cn-package-lock.json" && cmp -s "$HERE/install/package.json" "$RUNS/cn-package.json"; then
  echo "wrapper: installs the same package.json and lock (runs/2026-11-27-continue-cli-rec1/cn-package*.json)"
else echo "wrapper: its cn-package*.json DIFFER from checks/install/"; fails=$((fails+1)); fi
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_cn.sh" "$INST" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: cn's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/cn-stderr.txt)"; fails=$((fails+1)); continue
  fi
done
mkdir -p "$OUT/yaml"
if (cd "$ROOT" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$OUT" --out "$OUT/yaml" > "$OUT/yaml/build.log"); then
  for y in harness.yaml harness-rg.yaml; do
    if cmp -s "$OUT/yaml/$y" "$ENTRY/$y"; then echo "$y: equal to the file rebuilt from cn's renders"
    else echo "$y: DIFFERS from the file rebuilt from cn's renders (diff $OUT/yaml/$y $ENTRY/$y)"; fails=$((fails+1)); fi
  done
else echo "build_yaml: a template doesn't give cn's bytes back ($OUT/yaml/build.log)"; fails=$((fails+1)); fi
total=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  [ -s "$OUT/$s/recording.jsonl" ] || continue
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt" || echo "no verdict (see $OUT/$s.report.txt)")
  n=$(grep -cE "^(main|compaction) [0-9]+ \(seq" "$OUT/$s.report.txt"); total=$((total+n))
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s (exit $(cat "$OUT/$s/exit.txt")): $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
    *) echo "$s: $verdict (see $OUT/$s.report.txt)"; fails=$((fails+1));;
  esac
done
echo "requests compared: $total"
python3 -I - "$OUT/s1-basic/recording.jsonl" "$OUT/s1-onebyte.jsonl" "$OUT/s1-unsent.jsonl" <<'PY'
import json, sys
src, dst, unsent = sys.argv[1:4]
lines = [l for l in open(src).read().split("\n") if l]
out, done = [], False
for line in lines:
    e = json.loads(line)
    t = e.get("req_text", "")
    i = t.find('seq 1 3 #K:b1\\"')
    if not done and e.get("url_path") == "/v1/chat/completions" and i >= 0:
        e["req_text"] = t[:i] + "S" + t[i + 1:]
        line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out) + "\n")
extra = {"seq": 99, "ts": 0, "method": "GET", "path": "/models", "url_path": "/v1/models", "req_headers": {}, "req_text": "", "status": 200, "resp_headers": {}, "resp_text": "{}"}
open(unsent, "w").write("\n".join(lines + [json.dumps(extra)]) + "\n")
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"); $(grep -m1 'arguments' "$OUT/s1-onebyte.report.txt" | cut -c1-90)...)"
fi
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-unsent.jsonl" > "$OUT/s1-unsent.report.txt" 2>&1); then
  echo "unsent request: NOT reported"; fails=$((fails+1))
else
  echo "unsent request: reported ($(grep '^WIRE' "$OUT/s1-unsent.report.txt"))"
fi
(cd "$ROOT" && node --import tsx "$HERE/research_check.ts") || fails=$((fails+1))
python3 -I - "$OUT" "$HERE/scenarios" <<'PY' || fails=$((fails+1))
import glob, json, os, re, sys
out, scen = sys.argv[1], sys.argv[2]
ran, unexpected, refused, own = 0, [], set(), {}
OWN = ("git rev-parse --is-inside-work-tree", "git status --porcelain", "rg --version", "git-ai --version",
       "( cat /var/lib/dbus/machine-id /etc/machine-id 2> /dev/null || hostname ) | head")
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    sc = json.load(open(f))
    allowed = set()
    for r in sc.get("replies", []) + sc.get("compaction", []):
        texts = [c["args"] if isinstance(c["args"], str) else "".join(c["args"]) for c in r.get("calls", []) if c["name"] == "Bash"]
        for d in r.get("deltas", []):
            for tc in d.get("tool_calls", []):
                texts.append(tc.get("function", {}).get("arguments", ""))
        for t in texts:
            m = re.search(r"#K:\w+", t)
            if m: allowed.add(m.group(0))
    try: lines = [json.loads(l) for l in open(os.path.join(out, s, "driver.jsonl"))]
    except FileNotFoundError: lines = []
    for e in lines:
        argv = e.get("argv", [])
        if e["file"].startswith(OWN):
            k = e["file"][:40]
            own[k] = own.get(k, 0) + 1
        elif e["file"] == "/bin/bash" and argv[:2] == ["-l", "-c"]:
            ran += 1
            m = re.search(r"#K:\w+", argv[2] if len(argv) > 2 else "")
            if not m or m.group(0) not in allowed: unexpected.append(f"{s}: {' '.join(argv)[:80]}")
        else: unexpected.append(f"{s}: {e['kind']} {e['file']} {' '.join(argv)[:80]}")
    try:
        for l in open(os.path.join(out, s, "netjail.log")):
            if "REFUSED" in l:
                m = re.search(r"dns query for '([^']*)'", l)
                refused.add(m.group(1) if m else l.strip())
    except FileNotFoundError: pass
print(f"processes: {ran} shell commands, all the scenarios' own (marked #K:); cn's own: " + "; ".join(f"{k} ({v}x)" for k, v in sorted(own.items()))
      if not unexpected else "UNEXPECTED processes: " + "; ".join(unexpected[:12]))
others = sorted(h for h in refused if not h.startswith("api.continue.dev"))
print("network: netjail refused only lookups of api.continue.dev (also tried with the resolver's search domains: cn's version check)" if not others
      else "network: netjail refused " + ", ".join(sorted(refused)))
sys.exit(1 if unexpected or others else 0)
PY
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
