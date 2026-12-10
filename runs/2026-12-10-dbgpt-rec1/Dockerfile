# syntax=docker/dockerfile:1
# Mouseion, DB-GPT 0.8.3 recording run 1: DB-GPT's webserver installed as its openai profile installs it
# (scripts/install/lib/profiles.sh: extras base, proxy_openai, rag, storage_chromadb, dbgpts; `uv sync --frozen
# --all-packages`, the release's uv.lock; --no-dev as DB-GPT's own docker/base/Dockerfile), its config written by
# `dbgpt setup --profile openai --yes`, the launcher (mouseion_dbgpt.py), and the BIRD world Vanna's run used.
#   docker build -t mouseion/dbgpt:0.8.3-rec1 .      (record-dbgpt.sh does this when the image is missing)
# Needs world/ next to this file: Vanna's world (runs/2026-12-10-vanna-rec1/make_tasks.py's output; the same tasks.json).
# python:3.11-slim, index digest of 2026-11-24 (R&D-Agent's run uses the same); DB-GPT's own image is on Python 3.11.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

RUN pip install --no-cache-dir uv==0.11.29

# DB-GPT v0.8.3 (github.com/eosphoros-ai/DB-GPT tag v0.8.3, commit 547882b84b15b32b2894f1bccc6bfb535b7b70c3,
# 2026-11-17; PyPI has only 0.8.2), the GitHub tag archive checked by its sha256.
ADD --checksum=sha256:98dc6cda3dfaf40e573f7c8e26b316b6e394b95208b811990752a48c424a17c4 \
    https://github.com/eosphoros-ai/DB-GPT/archive/refs/tags/v0.8.3.tar.gz /opt/dbgpt-v0.8.3.tar.gz
RUN useradd -m -u 1000 runner && tar xzf /opt/dbgpt-v0.8.3.tar.gz -C /opt && mv /opt/DB-GPT-0.8.3 /opt/DB-GPT \
 && rm /opt/dbgpt-v0.8.3.tar.gz && chown -R runner /opt/DB-GPT
USER runner
WORKDIR /opt/DB-GPT
RUN UV_PYTHON=/usr/local/bin/python3.11 UV_PYTHON_DOWNLOADS=never uv sync --frozen --all-packages --no-dev \
      --extra base --extra proxy_openai --extra rag --extra storage_chromadb --extra dbgpts \
 && rm -rf /home/runner/.cache/uv \
 && .venv/bin/python -c "import dbgpt, dbgpt_app, openai, tiktoken; print('dbgpt', dbgpt.__file__, 'openai', openai.__version__)"
# The profile config, as install.sh's step_generate_config writes it (the key a placeholder; the launcher sets the
# model, base URL and key of each trial).
RUN .venv/bin/dbgpt setup --profile openai --yes --api-key sk-placeholder && cat /home/runner/.dbgpt/configs/openai.toml

# tiktoken's cl100k_base, which DB-GPT's token counter loads for a model tiktoken doesn't know (GLM): a normal install
# downloads it on first use; the trial network has no route out, so it is put in tiktoken's cache at build time
# (file name: sha1 of the URL, tiktoken's own cache key), checked by the sha256 tiktoken expects.
ADD --chown=runner --checksum=sha256:223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7 \
    https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken \
    /opt/tiktoken/9b5ad71b2ce5302211f9c61530b329a4922fc6a4
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken

# The launcher and the world (Vanna's: the build fails when a database differs from the sha256 tasks.json names).
COPY mouseion_dbgpt.py tasks.json /opt/mouseion/
COPY world/ /tasks/
RUN cmp /tasks/tasks.json /opt/mouseion/tasks.json && .venv/bin/python -I -c "import hashlib, json; \
[hashlib.sha256(open(f'/tasks/{t[\"db_id\"]}/{t[\"db_id\"]}.sqlite', 'rb').read()).hexdigest() == t['db_sha256'] or exit(t['name']) \
 for t in json.load(open('/tasks/tasks.json'))]"
ENV PYTHONUNBUFFERED=1 LANG=C.UTF-8 TZ=UTC
# record-dbgpt.sh mounts the trial's folder at /out (database copy in /out/work, SSE streams, the world log).
ENTRYPOINT ["/opt/DB-GPT/.venv/bin/python", "/opt/mouseion/mouseion_dbgpt.py"]
