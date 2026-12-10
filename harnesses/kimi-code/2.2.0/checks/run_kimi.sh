#!/usr/bin/env bash
# Runs Kimi Code 2.2.0's shipped dist/main.mjs offline on one scenario, as Harbor 0.27.0 starts it, with the board's
# effort setting (config.toml), under checks/driver.mjs (scripted model, network blocked, shell commands faked).
#   checks/run_kimi.sh <unpacked npm package dir (with node_modules: ws, qrcode)> <scenario.json> <out dir>
# Writes <out>/recording.jsonl (the proxy's format), <out>/driver.jsonl, <out>/stdout.txt and Kimi's home
# (<out>/logs/agent/.kimi-code: sessions, wire.jsonl). The cwd is <out>/app (scenario "files" written there first;
# "git": true makes it a repository with one commit, done here by the launcher, not by Kimi).
set -euo pipefail
PKG=$(cd "$1" && pwd); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
rm -rf "$OUT"; mkdir -p "$OUT/home" "$OUT/app" "$OUT/logs/agent/.kimi-code"; OUT=$(cd "$OUT" && pwd)
python3 -I - "$SC" "$OUT" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
if sc.get("config_toml", True):
    open(os.path.join(out, "logs/agent/.kimi-code/config.toml"), "w").write('[thinking]\nenabled = true\neffort = "high"\n')
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
json.dump(sc.get("env") or {}, open(os.path.join(out, "extra-env.json"), "w"))
PY
EXTRA=$(python3 -I -c 'import json,sys; print(" ".join(f"{k}={v}" for k,v in json.load(open(sys.argv[1])).items()))' "$OUT/extra-env.json")
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
cd "$OUT/app"
# shellcheck disable=SC2086
env -i HOME="$OUT/home" PATH="$(dirname "$(command -v node)"):/usr/bin:/bin" \
  KDRV_SCENARIO="$SC" KDRV_OUT="$OUT/recording.jsonl" KDRV_LOG="$OUT/driver.jsonl" \
  KIMI_MODEL_PROVIDER_TYPE=openai KIMI_MODEL_BASE_URL=http://127.0.0.1:47811/r/TRIAL/v1 KIMI_MODEL_API_KEY=dummy-key \
  KIMI_MODEL_NAME="${MODEL:-kit.glm-5.3-flash}" KIMI_CODE_HOME="$OUT/logs/agent/.kimi-code" KIMI_DISABLE_TELEMETRY=true \
  KIMI_CODE_NO_AUTO_UPDATE=true NO_COLOR=true $EXTRA \
  timeout "${KDRV_TIMEOUT:-120}" node --import "$HERE/driver.mjs" "$PKG/dist/main.mjs" --prompt "$TASK" --output-format stream-json \
  </dev/null > "$OUT/stdout.txt" 2>&1 && echo "exit=0" || echo "exit=$?"
