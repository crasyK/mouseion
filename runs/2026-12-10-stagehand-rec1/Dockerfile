# syntax=docker/dockerfile:1.7
# Mouseion, Stagehand 4.5.0 recording run 1: Stagehand v4 as a TypeScript user's script runs it (driver/run_task.mjs:
# localBrowser.launch({headless: true}) + Stagehand.create({browser, model: {generate}})), a local headless Chromium
# with Stagehand's extension loaded by the SDK, and an offline world (MiniWoB++ and local pages served in the container).
#   docker build -t mouseion/stagehand:4.5.0-rec1 .     (record-stagehand.sh does this when the image is missing)
# node:22.24.0-trixie-slim, index digest of 2026-12-09 (Stagehand 4.5.0 needs node >= 22.18)
FROM node:22.24.0-trixie-slim@sha256:8aab0e10f343ab58893adc2250a47ec2bd1d3bf0d255e2d971a3045abbaea4e1

# Chromium (>= 137: Extensions.loadUnpacked over CDP), fonts and python3 (the page server) from Debian trixie as
# snapshot.debian.org had them on 2026-12-09, as browser-use's run.
ARG SNAPSHOT=20261209T000000Z
RUN printf 'Types: deb\nURIs: http://snapshot.debian.org/archive/debian/%s\nSuites: trixie trixie-updates\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n\nTypes: deb\nURIs: http://snapshot.debian.org/archive/debian-security/%s\nSuites: trixie-security\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' \
      "$SNAPSHOT" "$SNAPSHOT" > /etc/apt/sources.list.d/debian.sources \
 && rm -f /etc/apt/sources.list.d/debian.sources.dpkg* \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-dejavu-core ca-certificates python3 \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /opt/mouseion \
 && { chromium --version; dpkg-query -W chromium fonts-liberation fonts-dejavu-core python3; node --version; } > /opt/mouseion/chromium-version.txt

# Stagehand 4.5.0 (npm, sha512 D2t2DCkC…, tarball sha256 362ce821…) with the AI SDK versions its extension bundles
# (ai 7.0.155, @ai-sdk/openai 4.0.8 and their provider packages), from package-lock.json (integrity-checked by npm ci).
COPY driver/package.json driver/package-lock.json /opt/mouseion/driver/
RUN cd /opt/mouseion/driver && npm ci --ignore-scripts --no-audit --no-fund \
 && node -e 'for (const p of ["@browserbasehq/stagehand","ai","@ai-sdk/openai"]) console.log(p, require("./node_modules/"+p+"/package.json").version)' \
 && sha256sum node_modules/@browserbasehq/stagehand/dist/extension/service-worker.js > /opt/mouseion/extension-sha256.txt

# MiniWoB++ v1.1 (Farama-Foundation/miniwob-plusplus, MIT), commit a7658beb: only miniwob/html, checked file by file
ADD --checksum=sha256:ac0d38370a3d5cd5b179e3a4868bdc9e954c9bb61b3a937a36eb697141416584 \
    https://github.com/Farama-Foundation/miniwob-plusplus/archive/a7658beb68e1d3572329e06734c5822bd284ddc8.tar.gz /tmp/miniwob.tar.gz
COPY miniwob-html.sha256 /opt/mouseion/
RUN mkdir -p /opt/miniwob \
 && tar -xzf /tmp/miniwob.tar.gz -C /tmp \
 && mv /tmp/MiniWoB-plusplus-a7658beb68e1d3572329e06734c5822bd284ddc8/miniwob/html /opt/miniwob/html \
 && mv /tmp/MiniWoB-plusplus-a7658beb68e1d3572329e06734c5822bd284ddc8/LICENSE /opt/miniwob/LICENSE \
 && rm -rf /tmp/miniwob.tar.gz /tmp/MiniWoB-plusplus-* \
 && cd /opt/miniwob/html && sha256sum --quiet -c /opt/mouseion/miniwob-html.sha256 \
 && test "$(find . -type f | wc -l)" = "$(wc -l < /opt/mouseion/miniwob-html.sha256)"

COPY serve_pages.py smoke.html tasks.json entry.sh /opt/mouseion/
COPY pages/ /opt/mouseion/pages/
COPY driver/run_task.mjs /opt/mouseion/driver/

# A non-root user (uid 1000 is node's in this image, so the trial folder mounted at /out is writable). The proxy
# variables send anything Chromium reaches for that isn't the loopback to a dead port: the world is offline. Node's
# fetch (the callback) ignores them and reaches the recording proxy directly.
RUN mkdir -p /out && chown node /out
USER node
WORKDIR /home/node
ENV CHROME_PATH=/usr/bin/chromium \
    http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 all_proxy=http://127.0.0.1:9 \
    HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 \
    no_proxy=127.0.0.1,localhost,::1,192.0.2.1 NO_PROXY=127.0.0.1,localhost,::1,192.0.2.1
ENTRYPOINT ["/opt/mouseion/entry.sh"]
