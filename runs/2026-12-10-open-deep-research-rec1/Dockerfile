# syntax=docker/dockerfile:1
# Mouseion, Open Deep Research 1b7d2e80db9f recording run 1: ODR as its own evaluation script starts it (odr_run.py),
# its frozen uv.lock, and the world beside it in the same container: BrowseComp-Plus's own MCP search server
# (046949032b03, BM25 over its prebuilt Lucene index, mounted at /index at run time) behind bcp_mcp_server.py's tap.
#   docker build -t mouseion/odr:1b7d2e8-rec1 .        (record-odr.sh does this when the image is missing)
# Index digests of 2026-12-09 (registry-1.docker.io, ghcr.io).
FROM ghcr.io/astral-sh/uv:0.11.29@sha256:eb2843a1e56fd9e30c7276ce1a52cba86e64c7b385f5e3279a0e08e02dd058fc AS uv
FROM eclipse-temurin:21-jdk-jammy@sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf AS jdk
# Python 3.11.15: langgraph.json's 3.11, the patch level of the static check's venv (the SDK sends it as
# x-stainless-runtime-version).
FROM python:3.11.15-slim-bookworm@sha256:d29f48a31a8b408ed19272ca1e7b10ebae13b240a27e862d3d4217c528e2e0c3

COPY --from=uv /uv /usr/local/bin/uv
# Java 21 for Pyserini 1.2.0 (Anserini through pyjnius); BrowseComp-Plus's README asks for JDK 21.
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*

# Open Deep Research at the pinned commit, its own lock (uv sync --frozen: nothing resolved here).
ARG ODR_SHA=1b7d2e80db9faa586165c60e09096dbbfd483a64
RUN git clone -q https://github.com/langchain-ai/open_deep_research /opt/odr \
 && git -C /opt/odr checkout -q "$ODR_SHA" && test "$(git -C /opt/odr rev-parse HEAD)" = "$ODR_SHA"
RUN cd /opt/odr && UV_PYTHON_DOWNLOADS=never uv sync -q --frozen --python /usr/local/bin/python3.11 \
 && /opt/odr/.venv/bin/python -I -c "import importlib.metadata as m; print({p: m.version(p) for p in ('open_deep_research', 'langgraph', 'langchain-openai', 'openai', 'httpx', 'langchain-mcp-adapters', 'mcp')})"

# BrowseComp-Plus at the pinned commit; its server's imports at the versions of its own uv.lock (exported for Python
# 3.10, the lock's floor), torch from PyTorch's CPU index (the same 2.7.0, no CUDA wheels), tevatron at the lock's
# git revision. Only what searcher/mcp_server.py imports, not the lock's agents (vllm, deepspeed, qwen-agent).
# (qwen-omni-utils, its torchvision, av, librosa, audioread, and peft: tevatron's encoder modules import them at module
# level, and mcp_server.py imports those; versions from the lock as the rest.)
ARG BCP_SHA=046949032b0328319cc9a02663a759ec601d9402
# uv's own Python 3.10 goes to /opt (default: /root/.local/share/uv, unreadable for the container's user `runner`).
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
 && /opt/bcp-venv/bin/python -I -c "import importlib.metadata as m; print({p: m.version(p) for p in ('fastmcp', 'mcp', 'pyserini', 'transformers', 'torch')})"

# The snippet tokenizer BrowseComp-Plus's server loads (Qwen/Qwen3-0.6B), its files at a pinned revision, so the
# container needs no Hugging Face access at run time.
ARG QWEN_REV=c1899de289a04d12100db370d81485cdf75e47ca
RUN /opt/bcp-venv/bin/python -I -c "import sys; from huggingface_hub import hf_hub_download as d; [d('Qwen/Qwen3-0.6B', f, revision=sys.argv[1], local_dir='/opt/qwen3tok') for f in ('config.json', 'generation_config.json', 'merges.txt', 'tokenizer_config.json', 'tokenizer.json', 'vocab.json')]" "$QWEN_REV" \
 && echo "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4  /opt/qwen3tok/tokenizer.json" | sha256sum -c -

# The launchers and the task list (no question text: the questions are mounted at /questions, record-odr.sh).
COPY bcp_mcp_server.py odr_run.py container-run.sh tasks.json /opt/mouseion/
RUN chmod +x /opt/mouseion/container-run.sh && useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 MOUSEION_QWEN3_TOKENIZER=/opt/qwen3tok
ENTRYPOINT ["/opt/mouseion/container-run.sh"]
