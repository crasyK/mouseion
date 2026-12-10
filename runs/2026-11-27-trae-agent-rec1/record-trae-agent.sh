#!/usr/bin/env bash
# Mouseion, Trae Agent main e839e559 recording run 1: the original Trae Agent (Harbor 0.27.0's trae-agent adapter,
# wrapper mouseion_trae_agent.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the
# homeserver's recording proxy, on the Responses API (the user's decision 14: `openai/<model>`, no --api-format; the
# proxy translates to KIT's Chat Completions). Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and
# keeps Windows awake for the run; undoes both on exit. Smoke first:
#   ONLY="fix-git" JOB=trae-agent-e839e55-smoke ./record-trae-agent.sh
set -euo pipefail

JOB=${JOB:-trae-agent-e839e55-rec1}
COMMIT=e839e559ac61bdd0e057c375dd1dee391fee797d
TASKS=(fix-git cobol-modernization overfull-hbox regex-log log-summary-date-ranges sqlite-db-truncate
       nginx-request-logging openssl-selfsigned-cert polyglot-c-py constraints-scheduling)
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

# Effort: none. Trae has no reasoning setting (its model config rejects unknown keys) and sends no extra body; as fx
# (decision 11), it runs without effort and the proxy adds none. Route: `openai/…` without --api-format = Trae's
# `openai` provider = the Responses API (Harbor would write provider `openai` for any --api-format too).
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_trae_agent:MouseionTraeAgent -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --ak version="$COMMIT" \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
