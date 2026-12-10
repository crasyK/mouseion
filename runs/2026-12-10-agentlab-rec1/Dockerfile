# syntax=docker/dockerfile:1.7
# Mouseion, AgentLab 0.4.2 recording run 1: AgentLab's GenericAgent on BrowserGym's MiniWoB++ tasks (run_task.py),
# Playwright's own headless Chromium, the MiniWoB++ pages from the image's disk (file://, no server, no network).
#   docker build -t mouseion/agentlab:0.4.2-rec1 .     (record-agentlab.sh does this when the image is missing)
# python:3.12.13-slim-bookworm, index digest of 2026-12-10 (registry-1.docker.io). Bookworm, not trixie: Playwright
# 1.44.0 (BrowserGym 0.14.3's pin) knows Debian 12's package names for its browser's libraries.
FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

# Debian bookworm as snapshot.debian.org had it on 2026-12-10 (security updates included): the browser's system
# libraries and fonts that `playwright install --with-deps` adds are the same in every build.
ARG SNAPSHOT=20261210T000000Z
RUN printf 'Types: deb\nURIs: http://snapshot.debian.org/archive/debian/%s\nSuites: bookworm bookworm-updates\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n\nTypes: deb\nURIs: http://snapshot.debian.org/archive/debian-security/%s\nSuites: bookworm-security\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' \
      "$SNAPSHOT" "$SNAPSHOT" > /etc/apt/sources.list.d/debian.sources \
 && echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99snapshot \
 && mkdir -p /opt/mouseion

# AgentLab 0.4.2 as `pip install agentlab` installs it, plus browsergym-miniwob (BrowserGym's MiniWoB++ tasks; the
# `browsergym` meta-package AgentLab requires pulls it too): `uv pip compile` of agentlab==0.4.2 and
# browsergym-miniwob==0.14.3 for Python 3.12 with --exclude-newer 2026-12-10 and torch's CPU build (AgentLab requires
# torch; the GenericAgent never imports it), 243 files, every one hash-checked. --no-deps: the lock is the set.
COPY requirements-lock-py312.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu \
      -r /opt/mouseion/requirements-lock-py312.txt \
 && pip check \
 && python -c "import importlib.metadata as m; print({p: m.version(p) for p in ('agentlab', 'browsergym-core', 'playwright', 'openai')})"

# Playwright 1.44.0's own Chromium (build 1117, Chromium 125), as BrowserGym's install note says
# (`playwright install chromium`), with its system libraries from the snapshot above.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* \
 && { ls /opt/ms-playwright; dpkg-query -W | sha256sum; } > /opt/mouseion/browser-version.txt

# git: AgentLab's experiment code imports GitPython, which refuses to load without a git executable (a user who
# installs AgentLab has one; its study records the repositories' commits with it).
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

# tiktoken's cl100k_base (AgentLab counts prompt tokens with gpt-4's encoding when the model's own tokenizer can't be
# found: the run is offline, so it must be in the image). tiktoken checks the file's sha256 itself.
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -c "import tiktoken; print(tiktoken.get_encoding('cl100k_base').name)" && chmod -R a+rX /opt/tiktoken

# MiniWoB++ at the commit BrowserGym's MiniWoB README pins (Farama-Foundation/miniwob-plusplus 7fd85d71, MIT):
# only miniwob/html, checked file by file. MINIWOB_URL points at it with file://, as that README shows.
ADD --checksum=sha256:89cc878fc4769d8815630f5367c5c53b0ad4ae0a98b6fa9663eba83cf99a3807 \
    https://github.com/Farama-Foundation/miniwob-plusplus/archive/7fd85d71a4b60325c6585396ec4f48377d049838.tar.gz /tmp/miniwob.tar.gz
COPY miniwob-html.sha256 /opt/mouseion/
RUN mkdir -p /opt/miniwob \
 && tar -xzf /tmp/miniwob.tar.gz -C /tmp \
 && mv /tmp/MiniWoB-plusplus-7fd85d71a4b60325c6585396ec4f48377d049838/miniwob/html /opt/miniwob/html \
 && mv /tmp/MiniWoB-plusplus-7fd85d71a4b60325c6585396ec4f48377d049838/LICENSE /opt/miniwob/LICENSE \
 && rm -rf /tmp/miniwob.tar.gz /tmp/MiniWoB-plusplus-* \
 && cd /opt/miniwob/html && sha256sum --quiet -c /opt/mouseion/miniwob-html.sha256 \
 && test "$(find . -type f | wc -l)" = "$(wc -l < /opt/mouseion/miniwob-html.sha256)"

COPY run_task.py tasks.json /opt/mouseion/

# A non-root user (uid 1000, so the trial folder mounted at /out is writable). The proxy variables send anything
# that isn't the loopback or the recording proxy to a dead port; HF_HUB_OFFLINE: AgentLab looks for the model's
# tokenizer on the Hugging Face hub first (transformers is installed), which an offline trial refuses at once.
RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 \
    MINIWOB_URL=file:///opt/miniwob/html/miniwob/ \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 all_proxy=http://127.0.0.1:9 \
    HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 \
    no_proxy=127.0.0.1,localhost,::1,192.0.2.1 NO_PROXY=127.0.0.1,localhost,::1,192.0.2.1
ENTRYPOINT ["python", "/opt/mouseion/run_task.py"]
