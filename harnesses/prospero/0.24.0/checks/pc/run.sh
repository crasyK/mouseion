#!/bin/sh
# Inside the capture container (no network): the scripted endpoint, then one `prospero run` as the Harbor wrapper
# runs it (cwd /app with an AGENTS.md, a git repo, the same prospero.ini but for the URL), then the state directory.
set -e
SCRIPT=$1; shift
python3 /cap/fakeprov.py 8789 "/cap/scenarios/$SCRIPT" /out/requests.jsonl & sleep 0.5
mkdir -p /root/.config/prospero /app && cp /cap/prospero.ini /root/.config/prospero/prospero.ini
cd /app; git init -q . 2>/dev/null; printf 'Use tabs.\n' > AGENTS.md; echo hello > a.txt
export MOUSEION_PROXY_KEY=testkey
set +e; prospero run "$@" > /out/stdout.jsonl 2> /out/stderr.txt; echo "exit $?" >> /out/stderr.txt; set -e
sleep 1
tar -czf /out/home.tgz -C /root .local/state/prospero
