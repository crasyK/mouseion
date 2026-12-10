#!/bin/bash
# usage: kcap.sh <rundir> <model> <config.toml|-> [extra env...]
# Runs Kimi Code 2.2.0's shipped dist/main.mjs offline (capture-preload.mjs) with Harbor 0.27.0's argv and env,
# up to its first model request. KIMI_CODE_HOME is <rundir>/logs/agent/.kimi-code (Harbor: /logs/agent/.kimi-code).
S=/tmp/claude-1000/-home-mark-research/1418af0b-126a-4c4b-b9ef-b82dde03ca5b/scratchpad
R=$1; MODEL=$2; CFG=$3; shift 3
rm -rf $R; mkdir -p $R/home $R/app $R/logs/agent/.kimi-code
if [ "$CFG" != "-" ]; then cp $CFG $R/logs/agent/.kimi-code/config.toml; fi
PROMPT="$(cat $S/task-regex-log.txt; printf x)"; PROMPT="${PROMPT%x}"
cd $R/app; [ -n "$PRE_CMD" ] && eval "$PRE_CMD"
BASE=http://127.0.0.1:47811/r/TRIAL/v1
env -i HOME=$R/home PATH=$PATH CAPTURE_OUT=$R/capture.jsonl \
  KIMI_MODEL_API_KEY=dummy-key KIMI_MODEL_BASE_URL=$BASE KIMI_MODEL_PROVIDER_TYPE=openai \
  KIMI_CODE_HOME=$R/logs/agent/.kimi-code KIMI_DISABLE_TELEMETRY=true KIMI_CODE_NO_AUTO_UPDATE=true NO_COLOR=true \
  KIMI_MODEL_NAME="$MODEL" "$@" \
  timeout 120 node --import $S/scripts/capture-preload.mjs ${EXTRA_IMPORT:+--import $EXTRA_IMPORT} ${KIMI_CLI:-$S/kimi-npm/x/package/dist/main.mjs} --prompt "$PROMPT" --output-format stream-json </dev/null > $R/stdout.txt 2>&1
echo exit=$?
