#!/bin/bash
# mm_prep.sh LABEL PORT : Harbor's configure step for mcode (provider add, sed, cp, printf) under the jail
set -e
SP=/tmp/claude-1000/-home-mark-research/1a21e797-18eb-4599-bf5a-c5fd8c0e720d/scratchpad
L=$1; PORT=$2
R=$SP/runs/$L; rm -rf $R; mkdir -p $R/home $R/app $R/tmp $R/data
echo "hello from a scratch file" > $R/app/hello.txt
NODEBIN=${NODEBIN:-$HOME/.nvm/versions/node/v22.23.1/bin}
MC="$NODEBIN/node $SP/mm-inst/node_modules/@minimax-ai/code/cli.js"
BASE=${BASE:-http://127.0.0.1:$PORT/r/__TRIAL__/v1}
export HOME=$R/home TMPDIR=$R/tmp PATH=$NODEBIN:/usr/bin:/bin OPENAI_API_KEY=sk-DUMMY-KEY MINIMAX_DATA_DIR=$R/data LANG=C.UTF-8 TERM=dumb
cd $R/app
J="$SP/drv/netjail $R/prep-jail.log"
$J $MC provider remove --yes custom_provider:harbor-openai < /dev/null > $R/prep-remove.out 2>&1 || true
$J $MC provider add --name 'Harbor OpenAI' --base-url $BASE --api-format openai-completions --model ${MODEL:-kit.glm-5.3-flash} --api-key-env OPENAI_API_KEY < /dev/null > $R/prep-add.out 2>&1
grep -q '^defaultModel:' $R/data/config.yaml
sed -i "s|^defaultModel:.*|defaultModel: custom_provider:harbor-openai/${MODEL:-kit.glm-5.3-flash}|" $R/data/config.yaml
cp $R/data/config.yaml $R/data/harbor-config.yaml
printf %s '\nagents:\n  default:\n    features:\n      webSearch: false\n' >> $R/data/harbor-config.yaml
echo $R
