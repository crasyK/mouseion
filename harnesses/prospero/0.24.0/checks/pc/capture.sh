#!/bin/bash
# On the PC (Docker): checks/pc/capture.sh <scenario> <prompt>  →  out-<scenario>/{requests.jsonl,home.tgz,...}
# Builds mouseion/prospero-cap:0.24.0 once (prospero-0.24.0-linux-x86_64.tar.gz must sit next to this script).
# The container has no network: Prospero talks only to the scripted endpoint inside it.
set -euo pipefail
cd "$(dirname "$0")"
docker image inspect mouseion/prospero-cap:0.24.0 >/dev/null 2>&1 || docker build -q -t mouseion/prospero-cap:0.24.0 .
N=$1; shift
rm -rf "out-$N"; mkdir -p "out-$N"
docker run --rm --network none -v "$PWD":/cap:ro -v "$PWD/out-$N":/out mouseion/prospero-cap:0.24.0 \
  sh /cap/run.sh "$N.json" "$@"
docker run --rm -v "$PWD/out-$N":/out debian:bookworm-slim chown -R "$(id -u):$(id -g)" /out
