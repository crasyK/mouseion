#!/bin/bash
# usage: cn_run.sh <label> <script.json> <port> [task]  -- runs Continue CLI 1.5.47 headless (cn -p ${CN_AUTO---auto} --config)
# with HOME and the app dir under $S/runs/cn-<label>, env -i, under netjail2 (loopback only to <port>), against scripted_stub.py.
set -u
S=/tmp/claude-1000/-home-mark-research/ce06ae5f-7288-49f1-a650-41617287513f/scratchpad
L=$1; SCRIPT=$2; PORT=$3; TASK=${4:-"Fix the repo. Don't 'break' it: \$HOME {braces} ü"}
R=$S/runs/cn-$L; rm -rf $R; mkdir -p $R/home $R/app $R/cfg
[ -d $S/drivers/cnapp-$L ] && cp -a $S/drivers/cnapp-$L/. $R/app/
if [ -f $S/drivers/cncfg-$L.yaml ]; then sed "s/__PORT__/$PORT/" $S/drivers/cncfg-$L.yaml > $R/cfg/config.yaml; else
cat > $R/cfg/config.yaml <<Y
name: Mouseion KIT
version: 1.0.0
schema: v1
models:
  - name: kit.glm-5.3-flash
    provider: openai
    model: kit.glm-5.3-flash
    apiBase: http://127.0.0.1:$PORT/v1
    apiKey: sk-DUMMY-KEY
    roles:
      - chat
Y
fi
python3 -I $S/drivers/scripted_stub.py --port $PORT --out $R/requests.jsonl --script $SCRIPT > $R/stub.out 2>&1 &
STUB=$!
sleep 1
cd $R/app
timeout ${CN_TIMEOUT:-120} env -i HOME=$R/home PATH=$(dirname $(which node)):/usr/bin:/bin LANG=C.UTF-8 TERM=dumb ${CN_EXTRA_ENV:-} \
  $S/drivers/netjail2 $R/jail.log $PORT \
  $S/cn-install/node_modules/.bin/cn -p ${CN_AUTO---auto} --config $R/cfg/config.yaml ${CN_FLAGS:-} "$TASK" > $R/out.txt 2>&1 </dev/null
echo "exit $?" >> $R/out.txt
kill $STUB 2>/dev/null; wait $STUB 2>/dev/null
echo "requests: $(wc -l < $R/requests.jsonl 2>/dev/null)"; grep REFUSED $R/jail.log | sed 's/pid [0-9]*//' | sort | uniq -c | head -20
