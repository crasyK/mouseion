# syntax=docker/dockerfile:1
# Mouseion, DeerFlow 2.2.0 recording run 1: DeerFlow (github.com/bytedance/deer-flow, tag v2.2.0 = 58fc5bd5b8e6) as its
# README's embedded Python client runs it (deerflow_run.py), every dependency at its own backend/uv.lock (`uv sync
# --frozen --no-dev`), and the world beside it in the same container: BrowseComp-Plus's own BM25 search (046949032b03,
# its prebuilt Lucene index mounted at /index at run time) behind SearXNG's JSON API (bcp_searxng_server.py).
#   docker build -t mouseion/deerflow:2.2.0-rec1 .        (record-deerflow.sh does this)
# Base images: GPT-Researcher's run (runs/2026-12-10-gpt-researcher-rec1/Dockerfile), the same digests.
FROM ghcr.io/astral-sh/uv:0.11.29@sha256:eb2843a1e56fd9e30c7276ce1a52cba86e64c7b385f5e3279a0e08e02dd058fc AS uv
FROM eclipse-temurin:21-jdk-jammy@sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf AS jdk
# Python 3.12.13: DeerFlow 2.2.0 needs >= 3.12; the static check's venv is 3.12.13.
FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

COPY --from=uv /uv /usr/local/bin/uv
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*

# BrowseComp-Plus at the pinned commit with its searcher's imports (Open Deep Research's recipe, unchanged).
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
ARG QWEN_REV=c1899de289a04d12100db370d81485cdf75e47ca
RUN /opt/bcp-venv/bin/python -I -c "import sys; from huggingface_hub import hf_hub_download as d; [d('Qwen/Qwen3-0.6B', f, revision=sys.argv[1], local_dir='/opt/qwen3tok') for f in ('config.json', 'generation_config.json', 'merges.txt', 'tokenizer_config.json', 'tokenizer.json', 'vocab.json')]" "$QWEN_REV" \
 && echo "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4  /opt/qwen3tok/tokenizer.json" | sha256sum -c -

# DeerFlow at the release tag, its backend's locked dependencies (no dev group), CPython 3.12.13.
ARG DF_TAG=v2.2.0
ARG DF_SHA=58fc5bd5b8e6ea46538e9481ba06ca2a46e14e2a
RUN git clone -q --branch "$DF_TAG" --depth 1 https://github.com/bytedance/deer-flow /opt/deer-flow \
 && test "$(git -C /opt/deer-flow rev-parse HEAD)" = "$DF_SHA"
RUN cd /opt/deer-flow/backend && UV_PYTHON=/usr/local/bin/python3.12 uv sync -q --frozen --no-dev \
 && /opt/deer-flow/backend/.venv/bin/python -I -c "import importlib.metadata as m; print({p: m.version(p) for p in ('deerflow-harness', 'langchain', 'langchain-openai', 'langchain-deepseek', 'openai', 'langgraph')})"

# tiktoken's encodings, so the sandbox never needs a download.
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN /opt/deer-flow/backend/.venv/bin/python -I -c "import tiktoken; [tiktoken.get_encoding(e) for e in ('cl100k_base', 'o200k_base')]" && chmod -R a+rX /opt/tiktoken

# The launchers and the task list (no question text: the questions are mounted at /questions, record-deerflow.sh).
COPY bcp_searxng_server.py deerflow_run.py container-run.sh tasks.json /opt/mouseion/
RUN chmod +x /opt/mouseion/container-run.sh && useradd -m -u 1000 runner && mkdir -p /out && chown runner /out \
 && chmod -R a+rX /opt/deer-flow
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 MOUSEION_QWEN3_TOKENIZER=/opt/qwen3tok \
    DEER_FLOW_SRC=/opt/deer-flow DEER_FLOW_HOME=/home/runner/.deer-flow
ENTRYPOINT ["/opt/mouseion/container-run.sh"]
