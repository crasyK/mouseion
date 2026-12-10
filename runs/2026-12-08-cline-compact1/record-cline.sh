#!/usr/bin/env bash
# COMPACTION RUN (runs/2026-12-08-cline-compact1/, 2026-12-08; docs/compaction-proof-plan.md, decisions 25-26): rec1's
# record-cline.sh with only these changes: the setting in README.md; TASKS = the plan's long tasks (the chain
# runs the smoke first: ONLY=fix-git JOB=cline-3.0.75-compact1-smoke); agent timeout x3, fixed. rec1's header follows.
# Mouseion, Cline CLI 3.0.75 recording run 1: the original Cline CLI (Harbor 0.27.0's cline-cli adapter, wrapper
# mouseion_cline.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's recording
# proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the run; undoes
# both on exit. Smoke first: ONLY="fix-git" JOB=cline-3.0.75-smoke ./record-cline.sh
set -euo pipefail

JOB=${JOB:-cline-3.0.75-compact1}
TASKS=(cobol-modernization make-mips-interpreter path-tracing-reverse qemu-startup)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="fix-git" for a smoke run
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"

[ -r "$KEYFILE" ] || { echo "no proxy key at $KEYFILE" >&2; exit 2; }
export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"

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

# No --base-url: Harbor refuses it for cline-cli. The wrapper writes the proxy URL (mouseion_cline.BASE_URL, the
# trial name for __TRIAL__) with `cline auth -p openai-compatible … -b` and runs Cline with -P openai-compatible
# (Chat Completions). The key reaches Cline as Harbor's API_KEY from OPENAI_API_KEY (provider `openai` of the model
# name). Effort: Harbor's own option, reasoning_effort=high → --thinking high.
cd "$HOME/mouseion/tb"
OPENAI_API_KEY="$MOUSEION_PROXY_KEY" PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_compact:CompactCline -m openai/kit.glm-5.3-flash \
  --ak cline_version=3.0.75 --ak reasoning_effort=high \
  --agent-timeout-multiplier 3 --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
