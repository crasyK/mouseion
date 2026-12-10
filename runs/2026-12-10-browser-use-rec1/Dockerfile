# syntax=docker/dockerfile:1.7
# Mouseion, browser-use 1.0.12 recording run 1: browser-use as a user script runs it (run_task.py), a local headless
# Chromium, and an offline world (MiniWoB++ pages served in the container).
#   docker build -t mouseion/browser-use:1.0.12-rec1 .     (record-browser-use.sh does this when the image is missing)
# python:3.12.13-slim-trixie, index digest of 2026-12-09 (registry-1.docker.io); 3.12.13 is the research venv's Python
FROM python:3.12.13-slim-trixie@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36

# Chromium and its fonts from Debian trixie as snapshot.debian.org had them on 2026-12-09 (security updates included):
# the same browser, fonts and layout in every build. browser-use finds it through BH_CHROME_PATH.
ARG SNAPSHOT=20261209T000000Z
RUN printf 'Types: deb\nURIs: http://snapshot.debian.org/archive/debian/%s\nSuites: trixie trixie-updates\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n\nTypes: deb\nURIs: http://snapshot.debian.org/archive/debian-security/%s\nSuites: trixie-security\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' \
      "$SNAPSHOT" "$SNAPSHOT" > /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --no-install-recommends chromium fonts-liberation fonts-dejavu-core ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /opt/mouseion \
 && { chromium --version; dpkg-query -W chromium fonts-liberation fonts-dejavu-core; } > /opt/mouseion/chromium-version.txt

# browser-use 1.0.12 and its 59 dependencies, as `uv pip compile browser-use==1.0.12 --python-version 3.12
# --exclude-newer 2026-12-09` resolved them (the research venv's freeze, research/browser-use-versions/README.md),
# every file hash-checked (browser_use-1.0.12-py3-none-any.whl: sha256 af66ab64…). --no-deps: the lock is the set.
COPY requirements-lock-py312.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/requirements-lock-py312.txt \
 && pip check \
 && python -c "import browser_use, importlib.metadata as m; print('browser-use', m.version('browser-use'))"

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

COPY run_task.py serve_miniwob.py smoke.html tasks.json /opt/mouseion/
COPY worker_site/sitecustomize.py /opt/mouseion/worker_site/

# A non-root user (uid 1000, so the trial folder the script mounts at /out is writable); Chromium runs with
# --no-sandbox in a container (browser-use adds it: /.dockerenv). The worker tap is on PYTHONPATH (session.ENV_ALLOW
# passes it to the REPL worker). Telemetry, the update check and the cloud auto-login off. The proxy variables send
# anything that isn't the loopback or the recording proxy to a dead port (Chromium's own traffic and cells' http_get
# included): the world is offline.
RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/mouseion/worker_site \
    ANONYMIZED_TELEMETRY=false \
    BROWSER_USE_NO_UPDATE_CHECK=1 \
    BROWSER_USE_AUTO_LOGIN=false \
    BH_CHROME_PATH=/usr/bin/chromium \
    http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 all_proxy=http://127.0.0.1:9 \
    HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 \
    no_proxy=127.0.0.1,localhost,::1,192.0.2.1 NO_PROXY=127.0.0.1,localhost,::1,192.0.2.1
ENTRYPOINT ["python", "/opt/mouseion/run_task.py"]
