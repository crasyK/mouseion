#!/bin/bash
# trae_run.sh LABEL PROVIDER PORT SCENARIO [TASK]: prepare and run trae-cli offline in the jail against mstub.py.
SP=/tmp/claude-1000/-home-mark-research/af95d551-0361-4c64-a1f6-1a8e98845cb0/scratchpad
E=${TRAE_ENV:-lock}; TB=$SP/trae-tool/env-$E/bin; [ "$E" = today ] && TB=$SP/trae-tool/bin
L=$1; P=$2; PORT=$3; S=$4; TASK=${5:-Print the contents of notes.txt.}
R=$SP/runs/$L; rm -rf $R; mkdir -p $R
$TB/../tools/trae-agent/bin/python -I $SP/drivers/trae_prep.py $R $P $PORT $S
KEYENV=OPENAI_API_KEY; [ "$P" = openrouter ] && KEYENV=OPENROUTER_API_KEY
SARG=""; [ "$S" != hold ] && SARG="--stub-arg=--script $R/script.json"
python3 -I $SP/drivers/capture.py --label $L --workdir $SP/runs --port $PORT --after ${AFTER:-4} --min-model ${MINM:-3} \
  --max-wait ${MAXW:-90} --stub mstub.py ${SARG:+"$SARG"} --cwd $R/app --env HOME=$R/home --env TMPDIR=$R/tmp \
  --env PATH=$TB:/usr/bin:/bin --env $KEYENV=sk-DUMMY-KEY --env TERM=dumb $EXTRA_ENV -- \
  $TB/trae-cli run --config-file $R/logs/trae_config.yaml --working-dir . \
  --trajectory-file $R/logs/trae-trajectory.json --patch-path $R/logs/trae-agent.patch --console-type simple "$TASK"
