#!/bin/bash
# z_prep.sh LABEL PORT [reasoningLevel|-] : scratch HOME with a personal provider pointing at the stub
set -e
SP=/tmp/claude-1000/-home-mark-research/1a21e797-18eb-4599-bf5a-c5fd8c0e720d/scratchpad
L=$1; PORT=$2; RL=${3:-high}
R=$SP/runs/$L; rm -rf $R; mkdir -p $R/home/.zcode/v2 $R/app $R/tmp
OPT=""; [ "$RL" != "-" ] && OPT=", \"options\": {\"reasoningLevel\": \"$RL\"}"
cat > $R/home/.zcode/v2/provider_config.json <<J
{
  "schemaVersion": 1,
  "config": {
    "providerConfigRules": {
      "providerRules": [
        {
          "providerId": "kit",
          "providerName": "KIT",
          "config": {
            "group": "standard-personal",
            "access": { "type": "api-key", "apiKey": "sk-DUMMY-KEY" },
            "api": { "type": "openai-chat-completions", "baseUrl": "${BASE:-http://127.0.0.1:$PORT/v1}" },
            "personalModelIds": ["${MODEL:-kit.glm-5.3-flash}"]
          }
        }
      ]
    },
    "modelConfigRules": { "providerModelRules": [], "manualProviderModelRules": [] },
    "defaultModelSelection": { "providerId": "kit", "modelId": "${MODEL:-kit.glm-5.3-flash}"$OPT }
  }
}
J
echo "hello from a scratch file" > $R/app/hello.txt
echo $R
