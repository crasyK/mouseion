#!/bin/bash
# usage: gcap.sh <label> <port> [--min-model N] [--after S] [extra gemini args...]
# Gemini CLI 0.71.1's shipped bundle, offline (netjail + stub), Harbor 0.27.0's settings and argv.
S=/tmp/claude-1000/-home-mark-research/2afae0b1-d0ce-466e-bd43-ec4677d169a0/scratchpad
L=$1; P=$2; shift 2
CAPX=(); [ -n "$REPLY_IF" ] && CAPX=(--stub-arg "--reply-if $REPLY_IF")
MINM=${MINM:-1}; AFTER=${AFTER:-6}; MAXW=${MAXW:-90}
R=$S/runs/$L
if [ -z "$KEEP_HOME" ]; then rm -rf $R; mkdir -p $R/home/.gemini $R/app; fi
if [ -z "$KEEP_HOME" ]; then
  if [ -n "$SETTINGS" ]; then cp "$SETTINGS" $R/home/.gemini/settings.json; else cp $S/scripts/harbor-settings.json $R/home/.gemini/settings.json; fi
fi
[ -n "$PRE_CMD" ] && (cd $R/app && eval "$PRE_CMD")
PROMPT="$(cat ${TASK:-$S/task-regex-log.txt}; printf x)"; PROMPT="${PROMPT%x}"
BASE=${BASE:-http://127.0.0.1:$P/r/TRIAL/v1}
MODEL=${MODEL:-runtime-kit.glm-5.3-flash-high}
python3 -I $S/scripts/capture.py --label $L --workdir $S/runs --port $P --after $AFTER --min-model $MINM --max-wait $MAXW --cwd $R/app "${CAPX[@]}" \
  --env HOME=$R/home --env PATH=$HOME/.nvm/versions/node/v22.23.1/bin:/usr/bin:/bin --env GEMINI_CLI_TRUST_WORKSPACE=true \
  --env GEMINI_API_KEY=sk-DUMMY-KEY --env GOOGLE_GEMINI_BASE_URL=$BASE $EXTRA_ENV -- \
  $HOME/.nvm/versions/node/v22.23.1/bin/node $NODE_PRE ${BUNDLE:-$S/dl/gemini-npm/x/package/bundle}/gemini.js --yolo "$@" --model=$MODEL "--prompt=$PROMPT"
