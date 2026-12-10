#!/bin/bash
# usage: cp_run.sh <label> <script.json> <port> [task]  -- runs Code Puppy 0.0.971 with Harbor's flags and config,
# HOME and the app dir under $S/runs/<label>, env -i, under netjail2 (loopback only to <port>), against scripted_stub.py.
set -u
S=/tmp/claude-1000/-home-mark-research/ce06ae5f-7288-49f1-a650-41617287513f/scratchpad
L=$1; SCRIPT=$2; PORT=$3; TASK=${4:-"Fix the repo. Don't 'break' it: \$HOME {braces} ü"}
R=$S/runs/$L; rm -rf $R; mkdir -p $R/home/.code_puppy $R/app $R/logs
[ -d $S/drivers/app-$L ] && cp -a $S/drivers/app-$L/. $R/app/
cat > $R/home/.code_puppy/extra_models.json <<J
{
  "openai/kit.glm-5.3-flash": {
    "type": "custom_openai",
    "name": "kit.glm-5.3-flash",${CP_CTX:+
    \"context_length\": $CP_CTX,}
    "custom_endpoint": {
      "url": "http://127.0.0.1:$PORT/v1",
      "api_key": "\$CODE_PUPPY_API_KEY"
    }
  }
}
J
printf '[puppy]\npuppy_name = Puppy\nowner_name = User\nauto_save_session = false\nmodel_settings_openai_kit_glm_5_3_flash_reasoning_effort = high\n' > $R/home/.code_puppy/puppy.cfg
[ -f $S/drivers/extra-cfg-$L ] && cat $S/drivers/extra-cfg-$L >> $R/home/.code_puppy/puppy.cfg
chmod 600 $R/home/.code_puppy/*
python3 -I $S/drivers/scripted_stub.py --port $PORT --out $R/requests.jsonl --script $SCRIPT > $R/stub.out 2>&1 &
STUB=$!
sleep 1
cd $R/app
timeout ${CP_TIMEOUT:-120} env -i HOME=$R/home PATH=$S/uvbin:/usr/bin:/bin LANG=C.UTF-8 TERM=dumb CODE_PUPPY_API_KEY=sk-DUMMY-KEY ${CP_EXTRA_ENV:-} \
  $S/drivers/netjail2 $R/jail.log $PORT \
  $S/uvbin/code-puppy --yolo true --disable-ask-user-question --usage-file $R/logs/code-puppy-usage.json \
  --model openai/kit.glm-5.3-flash --prompt "$TASK" > $R/out.txt 2>&1 </dev/null
echo "exit $?" >> $R/out.txt
kill $STUB 2>/dev/null; wait $STUB 2>/dev/null
echo "requests: $(wc -l < $R/requests.jsonl 2>/dev/null)"; grep -c REFUSED $R/jail.log; grep REFUSED $R/jail.log | sort | uniq -c | head
