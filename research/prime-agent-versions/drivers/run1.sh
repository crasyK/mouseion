#!/bin/bash
# run1.sh LABEL PORT SCRIPT(or -) TASK [extra prime-agent args]   (env: WIN, AGENTS, AFTER, MAXW, EXTRAENV)
set -e
SP=${SP:?scratchpad}; W=$SP/work/pa; X=$SP/pa-bin/x
L=$1; P=$2; S=$3; T=$4; shift 4
H=$W/runs/$L/home; A=$W/runs/$L/app
rm -rf $W/runs/$L; mkdir -p $H/.prime/agent $A
[ -n "$BASEHOME" ] && cp -al $BASEHOME/. $H/
sed "s/47902/$P/" $W/drv/scenarios/models.json > $H/.prime/agent/models.json
[ -n "$WIN" ] && sed -i "s/\"contextWindow\": 200000/\"contextWindow\": $WIN/" $H/.prime/agent/models.json
[ -n "$AGENTS" ] && (cd $A && git init -q . && printf "Use tabs.\n" > AGENTS.md)
printf 'line one\nline two\nline three\n' > $A/a.txt; printf 'some notes\n' > $A/notes.txt
SA=(); [ "$S" != "-" ] && SA=(--script $W/drv/scenarios/$S)
EA=(); for kv in $EXTRAENV; do EA+=(--env $kv); done
python3 -I $W/drv/scap.py --label $L --workdir $W/runs --port $P --cwd $A --after ${AFTER:-6} --max-wait ${MAXW:-90} "${SA[@]}" \
  --env HOME=$H --env PATH=$H/.local/bin:/usr/local/bin:/usr/bin:/bin --env MOUSEION_PROXY_KEY=stub-key --env TERM=dumb "${EA[@]}" \
  -- $X/prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high "$@" "$T"
