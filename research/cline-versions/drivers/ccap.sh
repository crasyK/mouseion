#!/bin/bash
# usage: ccap.sh <label> <port> [auth|run]   Cline CLI 3.0.75's shipped linux-x64 binary, offline (netjail + stub).
S=/tmp/claude-1000/-home-mark-research/2afae0b1-d0ce-466e-bd43-ec4677d169a0/scratchpad
L=$1; P=$2; MODE=${3:-run}
BIN=$S/dl/cline-npm/x-cline-cli-linux-x64-3.0.75/package/bin/cline
R=$S/runs/$L
MINM=${MINM:-1}; AFTER=${AFTER:-6}; MAXW=${MAXW:-60}
BASE=${BASE:-http://127.0.0.1:$P/r/TRIAL/v1}
PROV=${PROV:-openai-compatible}
mkdir -p $R/home $R/app $R/logs
COMMON=(--env HOME=$R/home --env PATH=/usr/bin:/bin --env TERM=dumb)
if [ "$MODE" = auth ]; then
  python3 -I $S/scripts/capture.py --label $L-auth --workdir $S/runs --port $P --after 3 --max-wait 30 --cwd $R/app "${COMMON[@]}" -- \
    $BIN auth -p $PROV -k sk-DUMMY-KEY -m kit.glm-5.3-flash -b $BASE
  exit
fi
[ -f $R/home/.cline/data/globalState.json ] || { mkdir -p $R/home/.cline/data; echo '{"welcomeViewCompleted": true, "isNewUser": false}' > $R/home/.cline/data/globalState.json; }
[ -n "$PRE_CMD" ] && (cd $R/app && eval "$PRE_CMD")
PROMPT="$(cat ${TASK:-$S/task-regex-log.txt}; printf x)"; PROMPT="${PROMPT%x}"
PROMPT="${PROMPT%$'\n'}"   # Harbor strips the instruction (raw_instruction = instruction.strip())
python3 -I $S/scripts/capture.py --label $L --workdir $S/runs --port $P --after $AFTER --min-model $MINM --max-wait $MAXW --cwd $R/app "${CAPX[@]}" "${COMMON[@]}" \
  --env PROVIDER=openai --env API_KEY=sk-DUMMY-KEY --env MODELID=kit.glm-5.3-flash --env CLINE_WRITE_PROMPT_ARTIFACTS=1 --env CLINE_PROMPT_ARTIFACT_DIR=$R/logs $EXTRA_ENV -- \
  $BIN ${RESUME:+--id $RESUME} -P $PROV -k sk-DUMMY-KEY -m kit.glm-5.3-flash --json --yolo ${THINK:---thinking high} -- "$PROMPT"
