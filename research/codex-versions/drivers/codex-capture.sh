#!/usr/bin/env bash
# codex-capture.sh <run-dir> <config.toml> [extra codex exec args...]
# Runs the shipped Codex 0.162.1 binary with every non-Unix socket refused (nonet, seccomp) so no request
# leaves the machine; CODEX_ROLLOUT_TRACE_ROOT makes Codex write each request it built to <run-dir>/trace.
set -u
S=/tmp/claude-1000/-home-mark-research/87b146b9-a738-4c73-beed-733ee9eeea5a/scratchpad
R=$1; CFG=$2; shift 2
BIN=$S/dl/codex-npm/x64/package/vendor/x86_64-unknown-linux-musl/bin/codex
rm -rf "$R"; mkdir -p "$R/app" "$R/home" "$R/codex-home" "$R/trace"; if [ -n "${SEED:-}" ]; then cp -a "$SEED"/. "$R/app"/; fi
cp "$CFG" "$R/codex-home/config.toml"
printf '{\n  "OPENAI_API_KEY": "sk-placeholder"\n}\n' > "$R/codex-home/auth.json"
TASK=$(cat $S/codex-run1/task.txt)
cd "$R/app" && env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$R/home" SHELL=/bin/bash TERM=dumb LANG=C.UTF-8 \
  CODEX_HOME="$R/codex-home" OPENAI_API_KEY=sk-placeholder OPENAI_BASE_URL=http://192.0.2.1:8788/r/TRIAL/v1 \
  CODEX_API_KEY= CODEX_ROLLOUT_TRACE_ROOT="$R/trace" RUST_LOG=${RUST_LOG:-info} \
  timeout ${TMO:-25} "$S/tools/nonet" "$BIN" exec "$@" -- "$TASK" < /dev/null > "$R/stdout.txt" 2> "$R/stderr.txt"
echo "exit=$?"
T=$(ls -d "$R"/trace/trace-* | head -1)
python3 -I -c "
import json,sys,glob,os
T=sys.argv[1]
ev=[json.loads(l) for l in open(os.path.join(T,'trace.jsonl'))]
reqs=[e['payload']['request_payload']['path'] for e in ev if e['payload']['type']=='inference_started']
print('requests traced:',len(reqs))
if reqs:
  d=json.load(open(os.path.join(T,reqs[0])))
  json.dump(d,open(os.path.join(sys.argv[2],'first-request.json'),'w'),ensure_ascii=False,indent=2)
  open(os.path.join(sys.argv[2],'first-request.compact.json'),'w').write(json.dumps(d,ensure_ascii=False,separators=(',',':')))
  print('keys',list(d.keys()))
  print('tools',[(t.get('type'),t.get('name')) for t in d.get('tools') or []])
  print('input',[(i.get('type'),i.get('role'),list(i.keys())) for i in d['input']])
" "$T" "$R"
