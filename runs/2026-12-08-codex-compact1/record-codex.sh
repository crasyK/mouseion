#!/usr/bin/env bash
# COMPACTION RUN (runs/2026-12-08-codex-compact1/, 2026-12-08; docs/compaction-proof-plan.md, decisions 25-26): rec1's
# record-codex.sh with only these changes: the setting in README.md; TASKS = the plan's long tasks (the chain
# runs the smoke first: ONLY=fix-git JOB=codex-0.162.1-compact1-smoke); agent timeout x3, fixed. rec1's header follows.
# Mouseion, Codex 0.162.1 recording run 1: the original Codex (Harbor 0.27.0's codex adapter, wrapper
# mouseion_codex.py) on the same 10 Terminal-Bench 2.1 tasks as pi's, Hermes's and OpenCode's run 1, through the
# homeserver's recording proxy, which translates Codex's Responses API to KIT's Chat Completions. Runs on recording-pc.
# Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the run; undoes both on exit.
# Smoke first: ONLY="fix-git" JOB=codex-0.162.1-smoke ./record-codex.sh
set -euo pipefail

JOB=${JOB:-codex-0.162.1-compact1}
TASKS=(cobol-modernization make-mips-interpreter overfull-hbox)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="fix-git" for a smoke run
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"
PROXY="http://192.0.2.1:8788/r/__TRIAL__/v1"
# The board's settings (the user's decision 11) and telemetry off (analytics.enabled = false), as Harbor's own config
# option; Harbor writes it to $CODEX_HOME/config.toml with the base URL (the wrapper fills in the trial's id).
CONFIG='{"model_provider":"mouseion","web_search":"disabled","features":{"multi_agent":false},"analytics":{"enabled":false},"model_auto_compact_token_limit":20000,"model_providers":{"mouseion":{"name":"mouseion","base_url":"'"$PROXY"'","env_key":"OPENAI_API_KEY","wire_api":"responses"}}}'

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

cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_codex:MouseionCodex -m openai/kit.glm-5.3-flash \
  --base-url "$PROXY" --api-key-name MOUSEION_PROXY_KEY \
  --ak version=0.162.1 --ak reasoning_effort=high --ak "config=$CONFIG" \
  --agent-timeout-multiplier 3 --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
