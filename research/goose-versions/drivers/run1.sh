#!/bin/bash
# run1.sh LABEL PORT SCRIPT(or -) [extra goose args]   (env: AFTER, MAXW, EXTRAENV, AGENTS, HOSTPATH)
set -e
SP=${SP:?scratchpad}; W=$SP/work/goose; X=$SP/goose-bin/x
L=$1; P=$2; S=$3; shift 3
H=$W/runs/$L/home; A=$W/runs/$L/app
rm -rf $W/runs/$L; mkdir -p $H/.config/goose $A
cp $W/drv/scenarios/config.yaml $H/.config/goose/config.yaml
cp ${RECIPE:-$W/drv/scenarios/runtime-recipe.yaml} $H/runtime-recipe.yaml
[ -n "$AGENTS" ] && (cd $A && git init -q . && printf "Use tabs.\n" > AGENTS.md)
printf 'line one\nline two\nline three\n' > $A/a.txt; printf 'some notes\n' > $A/notes.txt
SA=(); [ "$S" != "-" ] && SA=(--script $W/drv/scenarios/$S)
EA=(); for kv in $EXTRAENV; do EA+=(--env $kv); done
python3 -I $W/drv/scap.py --label $L --workdir $W/runs --port $P --cwd $A --after ${AFTER:-6} --max-wait ${MAXW:-90} "${SA[@]}" \
  --env HOME=$H --env PATH=/usr/local/bin:/usr/bin:/bin --env TERM=dumb \
  --env GOOSE_MODEL=kit.glm-5.3-flash --env GOOSE_PROVIDER=openai --env OPENAI_HOST=http://127.0.0.1:$P${HOSTPATH-/v1} --env OPENAI_API_KEY=stub-key \
  --env GOOSE_THINKING_EFFORT=high --env XDG_DATA_HOME=$H/logs/xdg-data --env XDG_STATE_HOME=$H/logs/xdg-state "${EA[@]}" \
  -- $X/goose run --recipe $H/runtime-recipe.yaml --output-format stream-json "$@"
