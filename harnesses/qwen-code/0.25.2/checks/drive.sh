#!/usr/bin/env bash
# Runs Qwen Code 0.25.2's shipped cli.js offline on one scenario, with Harbor 0.27.0's argv, a scratch HOME and cwd,
# `env -i`, stdin /dev/null, every socket blocked; the scripted model (model-preload.mjs) answers and records.
#   checks/drive.sh <package dir (npm @qwen-code/qwen-code@0.25.2, unpacked)> <scenario.json> <outdir>
# Writes <outdir>/recording.jsonl (the recorder's format), <outdir>/recording.jsonl.side.jsonl (blocked routes,
# fetches), <outdir>/stdout.txt (QWEN_CLI=<cli.js> runs a diagnostic copy instead, e.g. one that dumps the tool registry), and leaves <outdir>/home (~/.qwen: sessions, memory) and <outdir>/app.
set -uo pipefail
PKG=$(cd "$1" && pwd); SCEN=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$(mkdir -p "$3" && cd "$3" && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)
rm -rf "$OUT"/*; mkdir -p "$OUT/home" "$OUT/app"
python3 -I - "$SCEN" "$OUT" <<'PY'
import json, os, subprocess, sys
s = json.load(open(sys.argv[1])); out = sys.argv[2]
app = os.path.join(out, "app")
for name, text in (s.get("files") or {}).items():
    p = os.path.join(app, name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
for name, text in (s.get("home_files") or {}).items():
    p = os.path.join(out, "home", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
if s.get("settings") is not None:
    os.makedirs(os.path.join(out, "home", ".qwen"), exist_ok=True)
    p = os.path.join(out, "home", ".qwen", "settings.json")
    open(p, "w").write(json.dumps(s["settings"], indent=2)); os.chmod(p, 0o600)
open(os.path.join(out, "task.txt"), "w").write(s["task"])
open(os.path.join(out, "model.txt"), "w").write(s.get("model", "kit.glm-5.3-flash"))
if s.get("git"):
    env = {"PATH": os.environ["PATH"], "HOME": os.path.join(out, "home"), "GIT_AUTHOR_DATE": "2026-11-20T10:00:00Z",
           "GIT_COMMITTER_DATE": "2026-11-20T10:00:00Z"}
    for c in (["git", "init", "-q", "-b", "main"], ["git", "-c", "user.name=Mouseion", "-c", "user.email=m@example.invalid", "add", "-A"],
              ["git", "-c", "user.name=Mouseion", "-c", "user.email=m@example.invalid", "commit", "-q", "-m", "initial commit"]):
        subprocess.run(c, cwd=app, env=env, check=True)
PY
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
MODEL=$(cat "$OUT/model.txt")
BASE=http://127.0.0.1:47811/r/SYNTH/v1
cd "$OUT/app"
env -i HOME="$OUT/home" PATH="$PATH" LANG=C.UTF-8 TZ="${TZ:-UTC}" MOUSEION_OUT="$OUT/recording.jsonl" MOUSEION_SCENARIO="$SCEN" \
  OPENAI_API_KEY=proxy-key-placeholder OPENAI_BASE_URL=$BASE OPENAI_MODEL="$MODEL" ${MOUSEION_REG:+MOUSEION_REG=$MOUSEION_REG} \
  timeout 300 node --import "$HERE/model-preload.mjs" "${QWEN_CLI:-$PKG/cli.js}" --yolo --auth-type openai --model "$MODEL" \
  --openai-api-key proxy-key-placeholder --openai-base-url $BASE --chat-recording "--prompt=$TASK" \
  </dev/null > "$OUT/stdout.txt" 2>&1
echo "exit=$?" >> "$OUT/stdout.txt"
