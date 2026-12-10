#!/usr/bin/env bash
# Static check of the MiniMax Code (mcode) 0.7.10 rebuild against mcode's own code, offline.
#   checks/static_check.sh <npm install dir> <scratch dir>
# The install dir: `npm ci --ignore-scripts --offline` of checks/install/ (package.json + package-lock.json: @minimax-ai/code
# 0.7.10 and its 47 dependencies as npm resolved them on 2026-11-26) plus better-sqlite3's prebuilt binding
# (better-sqlite3-v12.11.1-node-v127-linux-x64.tar.gz, sha256 94ce113e…b11, extracted into node_modules/better-sqlite3/:
# what its install script fetches; mcode doesn't start without it). Unpacked and unpatched: step 0 checks the lock's
# integrity of the package (the npm tarball, sha256 40e783dd…f7fe) and the sha256 of the bundled files whose code the
# rebuild ports.
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE22 (a Node 22 bin dir; 22.23.1 as the
# wrapper pins it). REUSE=1 keeps recordings already in the scratch dir.
# 1. checks/run_mcode.sh runs each scenario through the published package as the wrapper starts it (Harbor's configure
#    step, the wrapper's config patch, `mcode exec …`), every process under netjail (loopback only, DNS refused), its
#    base URL on Mouseion's own recorder (proxy/recorder.py) in front of a scripted model (checks/jail_model.py).
#    Its data dir is short, as Harbor's /tmp/harbor-mcode: mcode-tools must come up in every scenario but s12, which
#    turns it off (beta.mcodeTools: false) to give the other state's texts (checked from each first request).
# 2. harness.yaml is rebuilt from those renders (build_yaml.py --out; s1, s5, s12) and must equal the file of record.
# 3. run.ts replays each recording: every request the copy builds (probe, main, checkpoint) must be mcode's, byte for byte.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must be reported.
# 5. The research's renders (research/minimax-code-versions/) must come out of the file.
# 6. Only the scenarios' own shell commands ran (plus mcode's own probes, listed); netjail refused only lookups of
#    agent.minimax.cn (mcode's catalog/config GETs and metrics, which stay as shipped).
set -uo pipefail
INST=$(cd "$1" && pwd); OUT=$(mkdir -p "$2" && cd "$2" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
# 0. the package is the published one
python3 -I - "$INST" "$HERE/install/package-lock.json" <<'PY' || fails=$((fails+1))
import hashlib, json, sys
inst, lock = sys.argv[1], json.load(open(sys.argv[2]))["packages"]
k = "node_modules/@minimax-ai/code"
integ = "sha512-WCo1hFYHbC8yubM7t08QL0X0fkZG4ki2zlPx7iVyLddHVqjlhcJjlx0L7d7TDIC3gDWVTcYdLiMm4HacO6D8Iw=="
want = {
    "chunks/chunk-S4BFTQBS.js": "1f7155bd3092564d3ef13f9c3cb9e01b93fdd291e7e0e79cf1f70586501bf5ad",
    "chunks/chunk-RJFP72G2.js": "348efb39084cbb1cf7c946f5b322d6c7c395c9e1ee607138d0cd4fbb45e2c490",
    "chunks/chunk-333BNRHP.js": "8d8cc4872d0bbc4361d03149aadc79ab5f6864baeabd56782730c9f38ad57385",
    "cli.js": "5b097032a5559ffe94a70a17fc600bd5c3d36e573e53fee8a52903c58ba63ec1",
}
bad = []
got = json.load(open(f"{inst}/{k}/package.json"))["version"]
if got != "0.7.10" or lock[k]["version"] != "0.7.10" or lock[k]["integrity"] != integ: bad.append(f"{k} {got}")
for f, h in want.items():
    if hashlib.sha256(open(f"{inst}/{k}/{f}", "rb").read()).hexdigest() != h: bad.append(f)
print("package: " + ("@minimax-ai/code 0.7.10 (the npm tarball's integrity); ported files unpatched" if not bad else "DIFFERS: " + ", ".join(bad)))
sys.exit(1 if bad else 0)
PY
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_mcode.sh" "$INST" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: mcode's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/mcode-stderr.txt)"; fails=$((fails+1)); continue
  fi
done
python3 -I - "$OUT" "$HERE/scenarios" <<'PY' || fails=$((fails+1))
import glob, json, os, sys
out, scen = sys.argv[1], sys.argv[2]
bad = []
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    want = s != "s12-no-mcode-tools"
    try:
        first = next(json.loads(e["req_text"]) for e in map(json.loads, open(os.path.join(out, s, "recording.jsonl")))
                     if e.get("url_path") == "/v1/chat/completions")
    except (FileNotFoundError, StopIteration):
        continue
    listed = "\n- mcode-tools-master: " in first["messages"][0]["content"]
    if listed != want: bad.append(f"{s} ({'ready' if listed else 'not ready'})")
print("mcode-tools: ready in every scenario but s12, as wanted" if not bad else "mcode-tools: WRONG state in " + ", ".join(bad))
sys.exit(1 if bad else 0)
PY
mkdir -p "$OUT/yaml"
if (cd "$ROOT" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$OUT/s1-basic" "$OUT/s5-compact" "$OUT/s12-no-mcode-tools" --out "$OUT/yaml" > /dev/null); then
  if cmp -s "$OUT/yaml/harness.yaml" "$ENTRY/harness.yaml"; then echo "harness.yaml: equal to the file rebuilt from mcode's renders"
  else echo "harness.yaml: DIFFERS from the file rebuilt from mcode's renders (diff $OUT/yaml/harness.yaml $ENTRY/harness.yaml)"; fails=$((fails+1)); fi
else echo "build_yaml: a template doesn't give mcode's bytes back"; fails=$((fails+1)); fi
total=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  [ -s "$OUT/$s/recording.jsonl" ] || continue
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/$s/recording.jsonl" --report "$OUT/$s.report.txt" > /dev/null 2>&1)
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$OUT/$s.report.txt" || echo "no verdict (see $OUT/$s.report.txt)")
  n=$(grep -cE "^(main|checkpoint|probe) ?[0-9]* \(seq" "$OUT/$s.report.txt"); total=$((total+n))
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$s: $verdict; $(grep '^WIRE' "$OUT/$s.report.txt")";;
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
    i = t.find('echo hi #K:b1\\"')
    if not done and e.get("url_path") == "/v1/chat/completions" and i >= 0:
        e["req_text"] = t[:i] + "E" + t[i + 1:]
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
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    sc = json.load(open(f))
    allowed = set()
    for r in sc.get("replies", []) + sc.get("compaction", []):
        texts = []
        for c in r.get("calls", []):
            if c["name"] == "bash":
                texts.append("".join(c["args"]) if isinstance(c["args"], list) else c["args"])
        acc = {}
        for d in r.get("deltas", []):
            for tc in d.get("tool_calls", []):
                a = acc.setdefault(tc.get("index", 0), {"name": "", "args": ""})
                a["name"] = a["name"] or tc.get("function", {}).get("name", "")
                a["args"] += tc.get("function", {}).get("arguments", "")
        texts += [a["args"] for a in acc.values() if a["name"] == "bash"]
        for t in texts:
            m = re.search(r'"command": "((?:[^"\\]|\\.)*)', t)
            if m: allowed.add(json.loads('"' + m.group(1) + '"'))
    try: lines = [json.loads(l) for l in open(os.path.join(out, s, "driver.jsonl"))]
    except FileNotFoundError: lines = []
    for e in lines:
        argv = e.get("argv", [])
        if e["file"] == "git" or (e["file"] == "/bin/bash" and argv[:3] == ["--noprofile", "--norc", "-c"] and "BASH_VERSION" in argv[3]):
            own[e["file"] + " " + " ".join(argv)[:60]] = own.get(e["file"] + " " + " ".join(argv)[:60], 0) + 1   # mcode's start-up probes
        elif e["file"] == "/bin/sh" and "mavis-guarded-shell" in argv:
            ran += 1
            cmd = argv[argv.index("mavis-guarded-shell") + 3] if len(argv) > argv.index("mavis-guarded-shell") + 3 else ""
            if not any(a in cmd for a in allowed): unexpected.append(f"{s}: {cmd[:80]}")
        elif e["kind"] == "spawn" and e["file"].endswith("/node") and argv[:2] == ["--input-type=module", "--eval"]:
            own["node --eval (mcode's shell guardian)"] = own.get("node --eval (mcode's shell guardian)", 0) + 1
        elif e["file"].endswith("/@vscode/ripgrep-linux-x64/bin/rg") and "--files" in argv:
            own["rg --files (the glob tool)"] = own.get("rg --files (the glob tool)", 0) + 1   # s7's scripted glob call
        else: unexpected.append(f"{s}: {e['kind']} {e['file']} {' '.join(argv)[:80]}")
    try:
        for l in open(os.path.join(out, s, "netjail.log")):
            if "REFUSED" in l:
                m = re.search(r"dns query for '([^']*)'", l)
                refused.add(m.group(1) if m else l.strip())
    except FileNotFoundError: pass
print(f"processes: {ran} shell commands, all the scenarios' own; mcode's own: " + "; ".join(f"{k} ({v}x)" for k, v in sorted(own.items()))
      if not unexpected else "UNEXPECTED processes: " + "; ".join(unexpected[:12]))
others = sorted(h for h in refused if not h.startswith("agent.minimax.cn"))
print("network: netjail refused only lookups of agent.minimax.cn (also tried with the resolver's search domains: mcode's GETs and metrics to MiniMax)" if not others
      else "network: netjail refused " + ", ".join(sorted(refused)))
sys.exit(1 if unexpected or others else 0)
PY
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
