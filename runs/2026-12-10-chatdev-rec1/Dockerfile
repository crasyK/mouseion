# syntax=docker/dockerfile:1
# Mouseion, ChatDev 2.2.0 recording run 1: ChatDev's own run.py on its ChatDev_v1 workflow (through the launcher
# mouseion_chatdev.py, which adds the world log), its dependencies as its uv.lock pins them, uv for its uv tools.
#   docker build -t mouseion/chatdev:2.2.0-rec1 .      (record-chatdev.sh does this when the image is missing)
# python:3.12-slim, the index digest Vanna's run used (2026-12-10)
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# ChatDev v2.2.0 (OpenBMB/ChatDev, tag v2.2.0 = 3c72d860d2553f05129b7dff0fd4efdde5b01d2f), the release tarball checked
# by its sha256 (research/chatdev-versions/README.md).
ADD --checksum=sha256:1b99bb7e25549834b746dbcb8b22eb6902362b263dec67791303c0e53da56a6d \
    https://github.com/OpenBMB/ChatDev/archive/refs/tags/v2.2.0.tar.gz /tmp/chatdev.tar.gz
RUN mkdir -p /opt/chatdev && tar -xzf /tmp/chatdev.tar.gz -C /opt/chatdev --strip-components=1 && rm /tmp/chatdev.tar.gz

# Every dependency of uv.lock (`uv export --frozen --no-dev --no-emit-project`) but ddgs and primp (gone from PyPI,
# never imported) and pycairo and rlpycairo (they need
# cairo's headers to build and only deep_research's PDF export imports them, lazily), plus uv 0.10.12 (the last uv
# before the release): every file hash-checked, --no-deps (the lock is the whole set).
COPY requirements-lock-py312.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/requirements-lock-py312.txt \
 && (pip check || true) | grep -v -i -E "cairo" | tee /tmp/pipcheck && ! grep -q . /tmp/pipcheck \
 && python -c "import openai, httpx; print('openai', openai.__version__, 'httpx', httpx.__version__)" && uv --version

# The launcher and the tasks. ChatDev writes WareHouse/<name>_<time>/ (the workspace its agents' programs run in) and
# logs/ under its own folder: both go to the trial's /out/work (record-chatdev.sh mounts the trial's folder at /out).
COPY mouseion_chatdev.py tasks.json /opt/mouseion/
RUN useradd -m -u 1000 runner && mkdir -p /out \
 && ln -s /out/work/WareHouse /opt/chatdev/WareHouse && ln -s /out/work/logs /opt/chatdev/logs \
 && chown -R runner /out /opt/chatdev
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 CHATDEV_ROOT=/opt/chatdev MOUSEION_TASKS=/opt/mouseion/tasks.json \
    MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl MOUSEION_WORK=/out/work
ENTRYPOINT ["sh", "-c", "mkdir -p /out/work/WareHouse /out/work/logs && exec python /opt/mouseion/mouseion_chatdev.py \"$@\"", "mouseion_chatdev"]
