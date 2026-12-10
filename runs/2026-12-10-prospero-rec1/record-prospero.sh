#!/usr/bin/env bash
# Mouseion, Prospero 0.24.0 recording run 1 (decision 35, specialized round 2, batch 4): `prospero run` in Harbor's
# task containers (our own wrapper, mouseion_prospero.py) on the coding rounds' Terminal-Bench 2.1 tasks, through the
# homeserver's OpenRouter recording proxy (port 8789). Runs on recording-pc.
#
#   ONLY="fix-git" JOB=prospero-0.24.0-smoke ./record-prospero.sh    # the smoke
#   ./record-prospero.sh                                              # the 10 tasks
#
# As little-coder's script: no pause of `fast` (other agents record at the same time; the flag is theirs), two
# trials at a time.
set -euo pipefail

JOB=${JOB:-prospero-0.24.0-rec1}
TASKS=(fix-git cobol-modernization overfull-hbox regex-log log-summary-date-ranges sqlite-db-truncate
       nginx-request-logging openssl-selfsigned-cert polyglot-c-py constraints-scheduling)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"
N=${N:-2}
HERE="$(dirname "$(readlink -f "$0")")"
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
TGZ="$HOME/mouseion/prospero/prospero-0.24.0-linux-x86_64.tar.gz"
SHA256=89ffa830d6a3fb7966ed9083ce7e9e25994b19c636eceaf5fd59d61edfe993a0
URL=https://github.com/skeeto/prospero/releases/download/v0.24.0/prospero-0.24.0-linux-x86_64.tar.gz

[ -r "$KEYFILE" ] || { echo "no proxy key at $KEYFILE" >&2; exit 2; }
export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"

mkdir -p "$(dirname "$TGZ")"
[ -f "$TGZ" ] || curl -fsSL -o "$TGZ" "$URL"
echo "$SHA256  $TGZ" | sha256sum -c -
export MOUSEION_PROSPERO_TGZ="$TGZ"

TASK_ARGS=()
for t in "${TASKS[@]}"; do TASK_ARGS+=(-i "$t"); done

cd "$HOME/mouseion/tb"
echo "harbor starts at $(date -Is): $JOB, ${#TASKS[@]} task(s), $N at a time"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_prospero:MouseionProspero -m openai/z-ai/glm-5.3-flash \
  --base-url "http://192.0.2.1:8789/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n "$N" \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
