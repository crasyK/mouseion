#!/usr/bin/env bash
# COMPACTION RUN (runs/2026-12-08-gemini-cli-compact1/, 2026-12-08; docs/compaction-proof-plan.md, decisions 25-26): rec1's
# record-gemini-cli.sh with only these changes: the setting in README.md; TASKS = the plan's long tasks (the chain
# runs the smoke first: ONLY=fix-git JOB=gemini-cli-0.71.1-compact1-smoke); agent timeout x3, fixed. rec1's header follows.
# Mouseion, Gemini CLI 0.71.1 recording run 1: the original Gemini CLI (Harbor 0.27.0's gemini-cli adapter, wrapper
# mouseion_gemini_cli.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's
# recording proxy (generateContent <-> Chat Completions). Runs on recording-pc. Pauses the gateway's `fast` model (flag
# file) and keeps Windows awake for the run; undoes both on exit.
# Smoke first: ONLY="fix-git" JOB=gemini-cli-0.71.1-smoke ./record-gemini-cli.sh
set -euo pipefail

JOB=${JOB:-gemini-cli-0.71.1-compact1}
TASKS=(cobol-modernization make-mips-interpreter path-tracing-reverse qemu-startup)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="fix-git" for a smoke run
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no proxy key: set MOUSEION_PROXY_KEY or put it at $KEYFILE" >&2; exit 2; }
  MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
export MOUSEION_PROXY_KEY

KEEP=
cleanup() {
  rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  echo "cleanup done: pause flag removed (keep-awake ends within 30 s)"
}
trap cleanup EXIT

touch "$FLAG"
"$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/keepawake.ps1")" < /dev/null &
KEEP=$!
for _ in $(seq 1 30); do
  (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null || break
  sleep 5
done
if (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null; then echo "fast did not stop" >&2; exit 3; fi
echo "fast paused at $(date -Is)"

TASK_ARGS=()
for t in "${TASKS[@]}"; do TASK_ARGS+=(-i "$t"); done

# Model: Harbor's gemini-cli adapter takes only gemini/, google/ or vertex_ai/ names and the generateContent format.
# Effort: Harbor's reasoning_effort=high (alias runtime-kit.glm-5.3-flash-high, thinkingLevel HIGH); the wrapper also
# aliases kit.glm-5.3-flash itself so every request, not only the first, carries it.
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_compact:CompactGeminiCli -m gemini/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format google_generate_content --ak version=0.71.1 --ak reasoning_effort=high \
  --agent-timeout-multiplier 3 --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
