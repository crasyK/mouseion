#!/bin/sh
# The trial: the page server on 127.0.0.1:8000 (serve.log), then the driver for task $1.
set -eu
python3 -I /opt/mouseion/serve_pages.py /opt/miniwob/html /opt/mouseion/smoke.html /out/rewards.jsonl /opt/mouseion/pages 8000 \
  2> /out/serve.log &
for i in $(seq 1 50); do python3 -c 'import socket; socket.create_connection(("127.0.0.1", 8000), 1)' 2>/dev/null && break; sleep 0.1; done
exec node /opt/mouseion/driver/run_task.mjs "$1"
