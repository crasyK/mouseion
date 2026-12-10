#!/bin/bash
# usage: dcap.sh <rundir> <patch.yml> [extra dsh args before --]...
# Runs dsh 0.2.2-rc.1 (npm install, scripts off) offline with the capture preload, the board's argv
# (headless --patch <p> --json --permission-mode danger-full-access -- <task>), up to its first model requests.
S=${S:?set S to your scratch directory}
N=$S/dl-node/node-v24.22.3-linux-x64/bin
R=$1; P=$2; shift 2
rm -rf $R; mkdir -p $R/home $R/app $R/dsh-home
PROMPT="$(cat ${TASK_FILE:-$S/task-regex-log.txt}; printf x)"; PROMPT="${PROMPT%x}"
cd $R/app; [ -n "$PRE_CMD" ] && eval "$PRE_CMD"
env -i HOME=$R/home PATH=$N:/usr/bin:/bin CAPTURE_OUT=$R/capture.jsonl CAPTURE_EXIT_AFTER=${KEEP:-2} \
  HLB_DSH_API_KEY=dummy-key DSH_HOME=$R/dsh-home $EXTRA_ENV \
  timeout ${TMO:-120} $N/node --import $S/scripts/capture-preload.mjs ${EXTRA_IMPORT:+--import $EXTRA_IMPORT} \
  ${DSH_BIN:-$S/dl-dsh/inst/node_modules/@deepseek-ai/dsh/lib/bin.js} headless --patch $P --json --permission-mode danger-full-access "$@" -- "$PROMPT" </dev/null > $R/stdout.txt 2> $R/stderr.txt
echo exit=$?
