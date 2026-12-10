#!/usr/bin/env bash
# usage: vibe_run.sh <scenario.json> <work dir> [extra vibe args...]
# Runs Mistral Vibe 3.1.5's own vibe-rs + app-server offline, as Harbor 0.27.0 starts it, every connect() blocked.
set -u
SC=$(readlink -f "$1"); W=$2; shift 2
S=/tmp/claude-1000/-home-mark-research/59eafe28-6acc-4e70-9e9b-c687b8f79f3b/scratchpad
V=$S/venv-vibe
[ -d "$W" ] && chmod -R u+w "$W"; rm -rf "$W"; mkdir -p "$W/home" "$W/vibe-home" "$W/out" "$W/app"
python3 -I - "$SC" "$W" <<'PY'
import json, sys
from pathlib import Path
sc = json.loads(Path(sys.argv[1]).read_text()); w = Path(sys.argv[2])
(w / "vibe-home/config.toml").write_text(sc["config_toml"])
for name, text in sc.get("files", {}).items():
    p = w / "app" / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
(w / "task.txt").write_text(sc["instruction"])
(w / "git.flag").write_text("1" if sc.get("git") else "")
PY
if [ -s "$W/git.flag" ]; then (cd "$W/app" && git init -q -b main && git add -A && git -c user.name=t -c user.email=t@example.com commit -qm "initial commit" && echo dirty >> a.txt); fi
TASK=$(cat "$W/task.txt")
cd "$W/app"
env -i PATH="$V/bin:/usr/local/bin:/usr/bin:/bin" HOME="$W/home" VIBE_HOME="$W/vibe-home" LANG=C.UTF-8 \
  MOUSEION_PROXY_KEY=sk-DUMMY VIBE_SCENARIO="$SC" VIBE_OUT="$W/out" \
  VIBE_APP_SERVER_CMD="$V/bin/python -I $S/scripts/vibe_app_wrap.py" \
  timeout 240 strace -f -qq -e trace=connect -e inject=connect:error=ENETUNREACH -o "$W/strace.log" \
  "$V/lib/python3.12/site-packages/vibe/_bin/vibe-rs" --auto-approve --trust --output text "$@" --prompt="$TASK" \
  > "$W/stdout.txt" 2> "$W/stderr.txt" < /dev/null
echo "exit=$?"
