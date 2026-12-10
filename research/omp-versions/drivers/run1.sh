#!/bin/bash
# run1.sh LABEL PORT SCRIPT(or -) TASK [extra omp args]
set -e
SP=${SP:?scratchpad}; W=$SP/work/omp   # drivers copied to $W/drv, netjail compiled there, omp binary in $SP/omp-bin
L=$1; P=$2; S=$3; T=$4; shift 4
H=$W/runs/$L/home; A=$W/runs/$L/app
rm -rf $W/runs/$L; mkdir -p $H/.omp/agent $A
sed "s/47902/$P/" $W/drv/scenarios/models.yml > $H/.omp/agent/models.yml
[ -n "$WIN" ] && sed -i "s/contextWindow: 200000/contextWindow: $WIN/" $H/.omp/agent/models.yml
cp $W/drv/scenarios/config.yml $H/.omp/agent/config.yml
[ -n "$AGENTS" ] && (cd $A && git init -q . && printf "Use tabs.\n" > AGENTS.md)
printf 'line one\nline two\nline three\n' > $A/a.txt; printf 'some notes\n' > $A/notes.txt
SA=(); [ "$S" != "-" ] && SA=(--script $W/drv/scenarios/$S)
python3 -I $W/drv/scap.py --label $L --workdir $W/runs --port $P --cwd $A --after ${AFTER:-6} --min-model ${MINM:-1} --min-total ${MINT:-0} --max-wait ${MAXW:-90} "${SA[@]}" \
  --env HOME=$H --env PATH=/usr/local/bin:/usr/bin:/bin --env MOUSEION_PROXY_KEY=stub-key --env TERM=dumb \
  -- $SP/omp-bin/omp-linux-x64 -p --mode json --thinking high "$@" "$T"
