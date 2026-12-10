# Mouseion, little-coder 1.20.0 recording run 1: the controller image. little-coder's own Terminal-Bench 2.0 adapter
# (benchmarks/harbor_adapter) runs pi on the machine that runs Harbor and sends every shell command into the task
# container; here that "host" side is this container, so the files little-coder's extensions read (its cwd and the
# directories above it, the write guard's existsSync) are this image's, not the PC's. Built on recording-pc by
# record-little-coder.sh; its digest goes into each job's image.txt.
FROM node:22.23.1-bookworm-slim
ARG LC_TAG=v1.20.0
ARG LC_SHA256=3efafdd9e84ab01f7f1f075de8787d1eba5a187d5c9e9e06da910481e64d6bdf
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
# The repository at the tag (commit cb10cfce17f4b09f2cc08541d9729f16f58b0eee), as GitHub's tarball of it, checked by
# hash; then its own lock file. --ignore-scripts: little-coder ships none, playwright's browser download is skipped
# (no browser tool in the Terminal-Bench set).
RUN curl -fsSL -o /tmp/lc.tgz "https://api.github.com/repos/itayinbarr/little-coder/tarball/${LC_TAG}" \
 && echo "${LC_SHA256}  /tmp/lc.tgz" | sha256sum -c - \
 && mkdir -p /opt/little-coder && tar -xzf /tmp/lc.tgz -C /opt/little-coder --strip-components=1 && rm /tmp/lc.tgz \
 && cd /opt/little-coder && npm ci --ignore-scripts --no-audit --no-fund \
 && npm ls --depth=0 > /opt/install.txt 2>&1; cat /opt/install.txt
# The provider file (little-coder's LITTLE_CODER_MODELS_FILE): one model under little-coder's own provider name, shaped
# like the shipped models.json entries (32k window, 4096 output tokens, reasoning). The base URL comes per trial from
# LLAMACPP_BASE_URL (little-coder's own override); "$LLAMACPP_API_KEY" is pi 0.83's form for "read the key from the
# environment" (a bare name is sent literally).
COPY models.json /opt/lc-config/models.json
RUN mkdir -p /work && chown node:node /work
# The filesystem the write guard sees, before the run (docker diff after the run adds what changed): type (f, d, l,
# …), path and, for a symbolic link, its target, so existsSync can be answered through links (/bin is one).
RUN find / -xdev \( -path /proc -o -path /sys \) -prune -o -printf '%y\t%p\t%l\n' 2>/dev/null | LC_ALL=C sort -t "$(printf '\t')" -k2,2 > /opt/fs-list.txt
USER node
ENV HOME=/home/node
WORKDIR /work
