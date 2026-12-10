#!/usr/bin/env bash
# Runs the published OpenClaw 2026.11.1 offline on one scenario, as Harbor 0.27.0 starts it with Mouseion's wrapper
# settings: `openclaw setup --baseline --workspace .` in the task directory, the merged config copied to
# ~/.openclaw/openclaw.json, then `openclaw agent --local --json --thinking high --agent main
# --model openai/kit.glm-5.3-flash --message <task>`.
#   checks/run_openclaw.sh <npm install dir (node_modules/.bin/openclaw)> <scenario.json> <out dir>
# Every process runs under `nonet` (seccomp: no socket but AF_UNIX) with checks/oc-driver.mjs preloaded, which
# redirects connections to the proxy's address to checks/jail_model.py (our recorder in front of a scripted model)
# over an abstract Unix socket. Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/driver.jsonl,
# <out>/setup.out, <out>/agent.out (Harbor's openclaw.txt) and leaves <out>/app (the task directory) and <out>/home.
# A scenario's "files" are written into the task directory first; "git": true makes it a repository with one commit;
# "nogit": true runs OpenClaw without git on its PATH (no repository: setup's `git init` fails).
# Env: NONET (the seccomp launcher, built from research/openclaw-versions/drivers/nonet.c), NODE24 (a Node 24 bin dir).
set -euo pipefail
INST=$(cd "$1" && pwd); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
NONET=${NONET:?set NONET to the nonet launcher}; NODE24=${NODE24:?set NODE24 to a Node 24 bin directory}
OC="$INST/node_modules/.bin/openclaw"
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
python3 -I - "$SC" "$OUT" <<'PY'
import copy, json, os, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
if sc.get("git"):  # a task directory that is already a repository with one commit (made here, not by OpenClaw)
    import subprocess
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
# Harbor's _build_full_openclaw_config: setup baseline, the job's openclaw_config, the provider connection, the
# models array, the headless deny. Mouseion's openclaw_config (runs/2026-11-26-openclaw-rec1): the model entry
# with reasoning (for --thinking high) and KIT's window and output limit; nothing else.
def merge(a, b):
    for k, v in b.items():
        if k in a and isinstance(a[k], dict) and isinstance(v, dict): merge(a[k], v)
        else: a[k] = v
    return a
cfg = {"agents": {"defaults": {"workspace": "."}}, "gateway": {"mode": "local"}}
overlay = sc.get("openclaw_config", {"models": {"providers": {"openai": {"models": [
    {"id": "kit.glm-5.3-flash", "name": "kit.glm-5.3-flash", "reasoning": True,
     "maxTokens": 131072, "contextWindow": 524288}]}}}})
merge(cfg, copy.deepcopy(overlay))
prov = cfg.setdefault("models", {}).setdefault("providers", {}).setdefault("openai", {})
prov["baseUrl"] = "http://192.0.2.1:8788/r/TRIAL/v1"
prov["apiKey"] = "${OPENAI_API_KEY}"
if not prov.get("models"):
    prov["models"] = [{"id": "kit.glm-5.3-flash", "name": "kit.glm-5.3-flash"}]
cfg.setdefault("tools", {}).setdefault("deny", [])
if "message" not in cfg["tools"]["deny"]: cfg["tools"]["deny"].append("message")
open(os.path.join(out, "openclaw.upload.json"), "w").write(json.dumps(cfg, indent=2) + "\n")
open(os.path.join(out, "flags.txt"), "w").write(" ".join(sc.get("flags", ["--thinking", "high", "--agent", "main"])))
PY
SOCK="@mouseion-oc-$$-$(basename "$OUT")"
python3 -I "$HERE/jail_model.py" --sock "$SOCK" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" 2> "$OUT/jail.err" &
JAIL=$!
trap 'kill $JAIL 2>/dev/null || true' EXIT
for _ in $(seq 50); do grep -q "jail model:" "$OUT/jail.err" 2>/dev/null && break; sleep 0.1; done
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
read -r -a FLAGS < "$OUT/flags.txt" || true
BINPATH="/usr/local/bin:/usr/bin:/bin"
if python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("nogit") else 1)' "$SC"; then
  # a container without git (the PC's Terminal-Bench images, 2026-11-30): /usr/bin without git, so setup's `git init`
  # fails and the task directory is no repository
  mkdir -p "$OUT/bin"
  for b in /usr/bin/* /usr/local/bin/*; do
    case "$(basename "$b")" in git|git-*) ;; *) ln -sf "$b" "$OUT/bin/$(basename "$b")";; esac
  done
  BINPATH="$OUT/bin"
fi
ENVV=(PATH="$NODE24:$BINPATH" HOME="$OUT/home" SHELL=/bin/bash TERM=dumb LANG=C.UTF-8 TZ=UTC
      USER=root OPENAI_API_KEY="$KEY" OC_SOCK="$SOCK" OC_LOG="$OUT/driver.jsonl"
      NODE_OPTIONS="--import=$HERE/oc-driver.mjs")
cd "$OUT/app"
env -i "${ENVV[@]}" timeout 120 "$NONET" "$OC" setup --baseline --workspace . < /dev/null > "$OUT/setup.out" 2>&1 \
  && echo "setup exit=0" || echo "setup exit=$?"
mkdir -p "$OUT/home/.openclaw" && cp "$OUT/openclaw.upload.json" "$OUT/home/.openclaw/openclaw.json"
env -i "${ENVV[@]}" timeout "${OC_TIMEOUT:-300}" "$NONET" "$OC" agent --local --json "${FLAGS[@]}" \
  --model openai/kit.glm-5.3-flash --message "$TASK" < /dev/null > "$OUT/agent.out" 2>&1 \
  && echo "agent exit=0" || echo "agent exit=$?"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
