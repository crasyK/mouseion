#!/usr/bin/env bash
# COMPACTION RUN (runs/2026-12-08-prime-agent-midrun-compact1/, 2026-12-08; docs/compaction-proof-plan.md, decisions 25-26): rec1's
# record-prime-agent.sh with only these changes: the setting in README.md; TASKS = the plan's long tasks (the chain
# runs the smoke first: ONLY=fix-git JOB=prime-agent-0.10.5-midrun-compact1-smoke); agent timeout x3, fixed. rec1's header follows.
# Mouseion, Prime Agent 0.10.5 recording run 1: the original Prime Agent (our own Harbor wrapper, Harbor has no adapter;
# mouseion_prime_agent.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's
# recording proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the
# run; undoes both on exit. Smoke first: ONLY="fix-git" JOB=prime-agent-0.10.5-smoke ./record-prime-agent.sh
set -euo pipefail

JOB=${JOB:-prime-agent-0.10.5-midrun-compact1}
TASKS=(cobol-modernization make-mips-interpreter overfull-hbox)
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

# Effort: Prime's own `--thinking high` (the wrapper's command) → "reasoning_effort":"high" on every agent turn; the
# endpoint goes into ~/.prime/agent/models.json (the wrapper). The kernel is pre-warmed at install (~300 MB from PyPI):
# setup takes longer than other harnesses', SETUP_TIMEOUT_X raises Harbor's setup timeout if the smoke needs it.
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_prime_agent:MouseionPrimeAgent -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/_overflow/20000/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions \
  --agent-timeout-multiplier 3 --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
