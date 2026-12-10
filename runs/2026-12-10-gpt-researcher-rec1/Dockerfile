# syntax=docker/dockerfile:1
# Mouseion, GPT-Researcher 3.8.0 recording run 1: GPT-Researcher (PyPI gpt-researcher 0.17.0 = release v3.8.0) as its
# README's PIP usage starts it (gptr_run.py), at the dependency versions uv resolved on 2026-12-10 (constraints.txt),
# and the world beside it in the same container: BrowseComp-Plus's own BM25 search (046949032b03, its prebuilt Lucene
# index mounted at /index at run time) behind GPT-Researcher's custom-retriever contract (bcp_retriever_server.py).
#   docker build -t mouseion/gptr:3.8.0-rec1 .        (record-gptr.sh does this when the image is missing)
# Index digests of 2026-12-10 (registry-1.docker.io, ghcr.io); the uv and JDK images are Open Deep Research's.
FROM ghcr.io/astral-sh/uv:0.11.29@sha256:eb2843a1e56fd9e30c7276ce1a52cba86e64c7b385f5e3279a0e08e02dd058fc AS uv
FROM eclipse-temurin:21-jdk-jammy@sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf AS jdk
# Python 3.12.13: GPT-Researcher 0.17.0 needs >= 3.12; the static check's venv is 3.12.13.
FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

COPY --from=uv /uv /usr/local/bin/uv
# Java 21 for Pyserini 1.2.0 (Anserini through pyjnius); BrowseComp-Plus's README asks for JDK 21.
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*

# GPT-Researcher from PyPI at the pinned release, every dependency at constraints.txt's version (nothing else
# resolved: the install fails if constraints.txt lacks a package it needs at another version).
COPY constraints.txt /opt/mouseion/constraints.txt
RUN uv venv -q -p /usr/local/bin/python3.12 /opt/gptr-venv \
 && VIRTUAL_ENV=/opt/gptr-venv uv pip install -q -c /opt/mouseion/constraints.txt gpt-researcher==0.17.0 \
 && VIRTUAL_ENV=/opt/gptr-venv uv pip freeze | grep -v '^#' | sort > /opt/mouseion/installed.txt \
 && grep -v '^#' /opt/mouseion/constraints.txt | sort | diff - /opt/mouseion/installed.txt \
 && /opt/gptr-venv/bin/python -I -c "import importlib.metadata as m; print({p: m.version(p) for p in ('gpt-researcher', 'langchain-openai', 'openai', 'httpx2', 'langchain-text-splitters', 'json-repair')})"

# BrowseComp-Plus at the pinned commit; its searcher's imports at the versions of its own uv.lock (exported for Python
# 3.10, the lock's floor), torch from PyTorch's CPU index: Open Deep Research's recipe (runs/2026-12-10-open-deep-
# research-rec1/Dockerfile), unchanged.
ARG BCP_SHA=046949032b0328319cc9a02663a759ec601d9402
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
RUN git clone -q https://github.com/texttron/BrowseComp-Plus /opt/bcp \
 && git -C /opt/bcp checkout -q "$BCP_SHA" && test "$(git -C /opt/bcp rev-parse HEAD)" = "$BCP_SHA"
RUN cd /opt/bcp && uv export -q --frozen --no-hashes --no-emit-project --python 3.10 \
      | grep -E '^[A-Za-z0-9_.-]+==' > /opt/bcp-constraints.txt \
 && uv venv -q -p 3.10 /opt/bcp-venv \
 && VIRTUAL_ENV=/opt/bcp-venv uv pip install -q -c /opt/bcp-constraints.txt --index-strategy unsafe-best-match \
      --extra-index-url https://download.pytorch.org/whl/cpu \
      fastmcp pyserini faiss-cpu torch datasets transformers tqdm numpy python-dotenv pyngrok qwen-omni-utils peft torchvision av librosa audioread \
      "tevatron @ git+https://github.com/texttron/tevatron.git@67eb67604c0e7d1753fefe3b232ddfb84795f5ea" \
 && /opt/bcp-venv/bin/python -I -c "import importlib.metadata as m; print({p: m.version(p) for p in ('fastmcp', 'pyserini', 'transformers', 'torch')})"

# The snippet tokenizer BrowseComp-Plus's search loads (Qwen/Qwen3-0.6B), at a pinned revision.
ARG QWEN_REV=c1899de289a04d12100db370d81485cdf75e47ca
RUN /opt/bcp-venv/bin/python -I -c "import sys; from huggingface_hub import hf_hub_download as d; [d('Qwen/Qwen3-0.6B', f, revision=sys.argv[1], local_dir='/opt/qwen3tok') for f in ('config.json', 'generation_config.json', 'merges.txt', 'tokenizer_config.json', 'tokenizer.json', 'vocab.json')]" "$QWEN_REV" \
 && echo "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4  /opt/qwen3tok/tokenizer.json" | sha256sum -c -

# tiktoken's o200k_base (GPT-Researcher's cost estimate falls back to it when an answer has no usage), so the sandbox
# never needs a download.
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN /opt/gptr-venv/bin/python -I -c "import tiktoken; tiktoken.get_encoding('o200k_base')" && chmod -R a+rX /opt/tiktoken

# The launchers and the task list (no question text: the questions are mounted at /questions, record-gptr.sh).
COPY bcp_retriever_server.py gptr_run.py container-run.sh tasks.json /opt/mouseion/
RUN chmod +x /opt/mouseion/container-run.sh && useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 MOUSEION_QWEN3_TOKENIZER=/opt/qwen3tok
ENTRYPOINT ["/opt/mouseion/container-run.sh"]
