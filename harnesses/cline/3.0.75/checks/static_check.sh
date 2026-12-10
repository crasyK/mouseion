#!/usr/bin/env bash
# Static check of the Cline CLI 3.0.75 rebuild against Cline's own published binary, offline.
#   checks/static_check.sh <cline-3.0.75.tgz> <cline-cli-linux-x64-3.0.75.tgz> <scratch dir>
# The tarballs: `npm pack cline@3.0.75 @cline/cli-linux-x64@3.0.75`, what `npm install -g cline@3.0.75` puts on
# Harbor's PATH (the Node wrapper `cline/bin/cline` and the Bun binary it spawns). Unpatched: step 0 checks their sha256
# and the binary's, and lays them out as npm does (node_modules/cline, its node_modules/@cline/cli-linux-x64; the
# postinstall cache bin/.cline, a copy of the same binary, is left out: the wrapper then finds the platform package).
# Env: NETJAIL (built from tools/netjail/netjail.c: loopback only, DNS refused, also DNS sent with
# write/writev); NODE_DIR (a Node >= 22 bin dir, Harbor installs Node 22); strace on PATH.
# 1. checks/run_cline.sh runs each scenario (checks/scenarios/*.json) through the binary as Mouseion's wrapper starts it
#    (`cline auth -p openai-compatible … -b <base URL>`, then `cline -P openai-compatible … --json --yolo --thinking high
#    -- <task>`), under netjail and strace, its base URL on Mouseion's own recorder (proxy/recorder.py) in front of a
#    scripted model (checks/jail_model.py). REUSE=1 keeps recordings already in the scratch dir.
# 2. harness.yaml is rebuilt from those renders (build_yaml.py --out) and must equal the file of record.
# 3. run.ts replays each recording: every request the copy builds must be Cline's, byte for byte.
# 4. A one-byte change in a recorded argument text must be caught; a request the copy doesn't send must be reported.
# 5. The research's renders (research/cline-versions/: prompt, tools, first and history requests) must come out of the
#    file and the runner.
# 6. Only the scenarios' own commands ran (besides Cline's own git queries, checkpoint `git stash create` and machine-id
#    lookup); netjail refused only Cline's feature-flag host (data.cline.bot): with the wrapper's telemetry opt-out
#    nothing goes to otel.cline.bot.
set -uo pipefail
WRAP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); TGZ=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
OUT=$(mkdir -p "$3" && cd "$3" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
TOP=$(d="$ENTRY"; while [ ! -f "$d/tools/verify.py" ] && [ "$d" != / ]; do d=$(dirname "$d"); done; echo "$d")  # the Mouseion root (lib, proxy, .venv), also from private/
fails=0
# 0. the package is the published one
WRAP_SHA=af993327bd5ffa017293fc0efcd19372710c722009e252fdcb63e13658a3f336
TGZ_SHA=e2fee40340a2bb248830f8e2a361e4b93b148a9ed90d246e69af3627176ea96d
BIN_SHA=f63e3073dcd3b5d045cca6a78a65250b9baecf7d599a1206276255a5fc4f58fe
if [ "$(sha256sum "$WRAP" | cut -d' ' -f1)" != "$WRAP_SHA" ]; then echo "package: DIFFERS (sha256 of $WRAP)"; exit 1; fi
if [ "$(sha256sum "$TGZ" | cut -d' ' -f1)" != "$TGZ_SHA" ]; then echo "package: DIFFERS (sha256 of $TGZ)"; exit 1; fi
P="$OUT/npm/node_modules/cline"
rm -rf "$OUT/npm"; mkdir -p "$P/node_modules/@cline/cli-linux-x64"
tar -xzf "$WRAP" -C "$P" --strip-components=1; tar -xzf "$TGZ" -C "$P/node_modules/@cline/cli-linux-x64" --strip-components=1
if [ "$(sha256sum "$P/node_modules/@cline/cli-linux-x64/bin/cline" | cut -d' ' -f1)" != "$BIN_SHA" ]; then echo "package: binary DIFFERS"; exit 1; fi
BIN="$P/bin/cline"
echo "package: cline@3.0.75 and @cline/cli-linux-x64@3.0.75 unpatched (sha256 ${WRAP_SHA:0:12}…, ${TGZ_SHA:0:12}…, binary ${BIN_SHA:0:12}…), run through the npm wrapper with $("$NODE_DIR/node" --version)"
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  if [ -z "${REUSE:-}" ] || [ ! -s "$OUT/$s/recording.jsonl" ]; then
    "$HERE/run_cline.sh" "$BIN" "$f" "$OUT/$s" > "$OUT/$s.driver.log" 2>&1
  fi
  if [ ! -s "$OUT/$s/recording.jsonl" ]; then
    echo "$s: Cline's run recorded nothing (see $OUT/$s.driver.log, $OUT/$s/cline-stderr.txt)"; fails=$((fails+1))
  fi
done
mkdir -p "$OUT/yaml"
if (cd "$ROOT" && "$TOP/.venv/bin/python" -I "$HERE/build_yaml.py" "$OUT/s1-basic" "$OUT/s2-agents-git" --out "$OUT/yaml" > /dev/null); then
  if cmp -s "$OUT/yaml/harness.yaml" "$ENTRY/harness.yaml"; then echo "harness.yaml: equal to the file rebuilt from Cline's renders"
  else echo "harness.yaml: DIFFERS from the file rebuilt from Cline's renders (diff $OUT/yaml/harness.yaml $ENTRY/harness.yaml)"; fails=$((fails+1)); fi
else echo "build_yaml: a template doesn't give Cline's bytes back"; fails=$((fails+1)); fi
replay() {  # <label> <recording> <report>
  (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$2" --report "$3" > /dev/null 2>&1)
  local verdict n
  verdict=$(grep -E "^(TOKEN-IDENTICAL|NOT (TOKEN-)?IDENTICAL)" "$3" || echo "no verdict (see $3)")
  n=$(grep -cE "^main [0-9]+ \(seq" "$3"); total=$((total+n))
  case "$verdict" in
    TOKEN-IDENTICAL*) echo "$1: $verdict; $(grep '^WIRE' "$3")$(grep -q '^stand-in' "$3" && echo "; $(grep -c '^stand-in' "$3") stand-in(s)")";;
    *) echo "$1: $verdict (see $3)"; fails=$((fails+1));;
  esac
}
total=0
for f in "$HERE"/scenarios/*.json; do
  s=$(basename "$f" .json)
  [ -s "$OUT/$s/recording.jsonl" ] && replay "$s" "$OUT/$s/recording.jsonl" "$OUT/$s.report.txt"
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
    i = t.find('{\\"commands\\":[\\"ls -la\\"')
    if not done and i >= 0:
        e["req_text"] = t[:i] + t[i:].replace("ls -la", "ls -lA", 1)
        line, done = json.dumps(e), True
    out.append(line)
open(dst, "w").write("\n".join(out) + "\n")
extra = {"seq": 99, "ts": 0, "method": "GET", "path": "/models", "url_path": "/v1/models", "req_headers": {}, "req_text": "", "status": 200, "resp_headers": {}, "resp_text": "{}"}
open(probe, "w").write("\n".join(lines + [json.dumps(extra)]) + "\n")
PY
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-onebyte.jsonl" > "$OUT/s1-onebyte.report.txt" 2>&1); then
  echo "one-byte change: NOT caught"; fails=$((fails+1))
else
  echo "one-byte change: caught ($(grep -m1 'differences' "$OUT/s1-onebyte.report.txt"); $(grep -m1 'arguments' "$OUT/s1-onebyte.report.txt" | cut -c1-110)...)"
fi
if (cd "$ROOT" && node --import tsx "$ENTRY/run.ts" replay "$OUT/s1-probe.jsonl" > "$OUT/s1-probe.report.txt" 2>&1); then
  echo "unsent request: NOT reported"; fails=$((fails+1))
else
  echo "unsent request: reported ($(grep '^WIRE' "$OUT/s1-probe.report.txt"))"
fi
(cd "$ROOT" && node --import tsx "$HERE/research_check.ts" "$OUT/research" | grep -v '^research recordings') || fails=$((fails+1))
for k in first_request first_request_agents_md history_request; do
  replay "research $k" "$OUT/research/research-$k.jsonl" "$OUT/research/$k.report.txt"
done
python3 -I - "$OUT" "$HERE/scenarios" <<'PY' || fails=$((fails+1))
import glob, json, os, re, sys
out, scen = sys.argv[1], sys.argv[2]
EXEC = re.compile(r'execve\("([^"]*)", \[(.*?)\](?:, 0x[0-9a-f]+ /\* \d+ vars \*/)?\) = 0')
MACHINE_ID = "( cat /var/lib/dbus/machine-id /etc/machine-id 2> /dev/null || hostname ) | head -n 1 || :"
GIT_OWN = {("rev-parse", "--is-inside-work-tree"), ("rev-parse", "--show-toplevel"), ("rev-parse", "HEAD"), ("ls-files", "--others"),
           ("stash", "create"), ("branch", "-v"), ("remote", "-v"), ("status", "--short")}
def strings(raw):  # strace's C-style escapes (\n, \", \xHH, octal)
    return [m[1:-1].encode("latin1", "backslashreplace").decode("unicode_escape") for m in re.findall(r'"(?:[^"\\]|\\.)*"', raw)]
def commands(sc):
    allowed, direct = set(), set()
    for r in sc.get("replies", []):
        for c in r.get("calls", []):
            if c["name"] != "run_commands": continue
            try: v = json.loads("".join(c["args"]) if isinstance(c["args"], list) else c["args"])
            except Exception: v = None
            items = []
            if isinstance(v, dict):
                x = v.get("commands", v.get("command", v.get("cmd")))
                if isinstance(x, str):
                    try: x = json.loads(x)
                    except Exception: pass
                items = x if isinstance(x, list) else [x]
            elif isinstance(v, (list, str)): items = v if isinstance(v, list) else [v]
            else:  # an argument text Cline repairs: the scenario's own command strings
                items = re.findall(r'"([^"]+)"', "".join(c["args"]) if isinstance(c["args"], list) else c["args"])
            for it in items:
                if isinstance(it, str): allowed.add(it)
                elif isinstance(it, dict) and isinstance(it.get("command"), str): direct.add(tuple([it["command"]] + it.get("args", [])))
    return allowed, direct
ran, unexpected, refused = 0, [], set()
for f in sorted(glob.glob(os.path.join(scen, "*.json"))):
    s = os.path.basename(f)[:-5]
    allowed, direct = commands(json.load(open(f)))
    words = {a.split()[0] for a in allowed} | {d[0] for d in direct}
    for log in ("execve-auth.log", "execve.log"):
        try: text = open(os.path.join(out, s, log)).read()
        except FileNotFoundError: continue
        for path, raw in EXEC.findall(text):
            argv = strings(raw)
            base = os.path.basename(path)
            if path.endswith("/netjail") or path.endswith("/bin/cline") or base == "node": continue
            if base in ("bash", "sh") and argv[1:2] == ["-c"]:
                if argv[2] in allowed: ran += 1
                elif argv[2] != MACHINE_ID: unexpected.append(f"{s}: {base} -c {argv[2][:80]}")
                continue
            if base == "git" and tuple(a for a in argv[1:] if a != "-C" and not a.startswith("/"))[:2] in GIT_OWN: continue
            if base in ("cat", "head", "hostname") or base in words or tuple(argv) in direct: continue
            unexpected.append(f"{s}: {path} {' '.join(argv[1:])[:80]}")
    try: refused |= {re.sub(r"\.tail[0-9a-z]+\.ts\.net$", "", m) for m in re.findall(r"REFUSED dns query for '([^']+)'", open(os.path.join(out, s, "netjail.log")).read())}
    except FileNotFoundError: pass
print(f"processes: {ran} shell commands, all the scenarios' own (besides Cline's git queries, checkpoint and machine-id lookup)" if not unexpected else "UNEXPECTED processes: " + "; ".join(unexpected))
other = sorted(refused - {"data.cline.bot"})
print("network: netjail refused only Cline's feature-flag fetch (" + ", ".join(sorted(refused)) + ")" if not other else "network: netjail refused " + ", ".join(other))
sys.exit(1 if unexpected or other else 0)
PY
[ "$fails" -eq 0 ] && echo "ALL OK" || echo "$fails FAILED"
