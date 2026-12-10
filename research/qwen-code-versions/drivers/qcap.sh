# Paths: S is the session scratchpad of 2026-11-25/26; the drivers expect the npm tarball unpacked at $S/qwen-npm/x/package and the patched copy at $S/qwen-patched.
#!/bin/bash
# usage: qcap.sh <rundir> <model> [settings.json|-] [extra env...]
# Runs Qwen 0.25.2's shipped cli.js offline (capture-preload.mjs) up to its first model request, with Harbor 0.27.0's argv.
S=/tmp/claude-1000/-home-mark-research/1418af0b-126a-4c4b-b9ef-b82dde03ca5b/scratchpad
R=$1; MODEL=$2; SETTINGS=$3; shift 3
rm -rf $R; mkdir -p $R/home $R/app
if [ "$SETTINGS" != "-" ]; then mkdir -p $R/home/.qwen; cp $SETTINGS $R/home/.qwen/settings.json; fi
PROMPT="$(cat $S/task-regex-log.txt; printf x)"; PROMPT="${PROMPT%x}"
cd $R/app; [ -n "$PRE_CMD" ] && eval "$PRE_CMD"
BASE=http://127.0.0.1:47811/r/TRIAL/v1
env -i HOME=$R/home PATH=$PATH CAPTURE_OUT=$R/capture.jsonl OPENAI_API_KEY=dummy-key OPENAI_BASE_URL=$BASE OPENAI_MODEL="$MODEL" "$@" \
  timeout 120 node --import $S/scripts/capture-preload.mjs $S/qwen-npm/x/package/cli.js --yolo --auth-type openai --model "$MODEL" --openai-api-key dummy-key --openai-base-url $BASE --chat-recording "--prompt=$PROMPT" </dev/null > $R/stdout.txt 2>&1
echo exit=$?
