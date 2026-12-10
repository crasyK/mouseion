#!/bin/bash
# mm_run.sh LABEL PORT AFTER MINMODEL MAXWAIT "stub args" -- mcode args...
SP=/tmp/claude-1000/-home-mark-research/1a21e797-18eb-4599-bf5a-c5fd8c0e720d/scratchpad
L=$1; PORT=$2; AFTER=$3; MINM=$4; MAXW=$5; STUBARGS=$6; shift 6; [ "$1" = "--" ] && shift
R=$SP/runs/$L
NODEBIN=${NODEBIN:-$HOME/.nvm/versions/node/v22.23.1/bin}
SA=(); [ -n "$STUBARGS" ] && SA=(--stub-arg "$STUBARGS")
python3 -I $SP/drv/capture.py --label $L --workdir $SP/runs --port $PORT --after $AFTER --min-model $MINM --max-wait $MAXW \
  --cwd $R/app "${SA[@]}" --env HOME=$R/home --env TMPDIR=$R/tmp --env PATH=$NODEBIN:/usr/bin:/bin --env LANG=C.UTF-8 \
  --env TERM=dumb --env OPENAI_API_KEY=sk-DUMMY-KEY --env MINIMAX_DATA_DIR=$R/data $EXTRA_ENV -- $NODEBIN/node $SP/mm-inst/node_modules/@minimax-ai/code/cli.js "$@"
