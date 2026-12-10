# syntax=docker/dockerfile:1
# Mouseion, STORM (knowledge-storm 1.1.1) recording run 1: STORM as its README's API example builds it
# (mouseion_storm.py), its dependencies as they resolved on STORM 1.1.1's release day (below), and the world:
# STORM's own FreshWiki set as a VectorRM corpus (BAAI/bge-m3 embeddings in an offline Qdrant store, built here with
# STORM's own QdrantVectorStoreManager) and the MiniLM encoder STORM's article stage loads.
#   docker build -t mouseion/storm:1.1.1-rec1 .      (record-storm.sh does this when the image is missing)
# python:3.11.15-slim-bookworm, index digest of 2026-12-09 (registry-1.docker.io), as Open Deep Research's run; STORM's
# README installs with Python 3.11.
FROM python:3.11.15-slim-bookworm@sha256:d29f48a31a8b408ed19272ca1e7b10ebae13b240a27e862d3d4217c528e2e0c3

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*

# knowledge-storm 1.1.1 and every dependency, as `uv pip compile` (knowledge-storm==1.1.1, torch==2.7.0+cpu,
# --python-version 3.11, --exclude-newer 2025-09-30: STORM 1.1.1's release day, PyTorch's CPU index) resolved them on
# 2026-12-10, every file hash-checked: dspy-ai 2.4.9 (STORM's pin), litellm 1.77.5, openai 1.109.1, httpx 0.28.1,
# sentence-transformers 5.1.1, transformers 4.56.2, qdrant-client 1.15.1, langchain-qdrant 0.2.1. Not today's
# resolution: with qdrant-client 1.20.0 VectorRM fails (langchain-qdrant's Qdrant calls QdrantClient.search, gone
# since 1.16). --no-deps: the lock is the whole set.
COPY requirements-lock-py311.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu \
      -r /opt/mouseion/requirements-lock-py311.txt \
 && pip check && python -c "import knowledge_storm, dspy, litellm, openai; print('storm', knowledge_storm.__file__, 'litellm', litellm.__version__ if hasattr(litellm, '__version__') else '', 'openai', openai.__version__)"

# The two local models, at the commits Hugging Face served on 2026-12-10 (fetched as `main`, so the offline cache
# resolves the names STORM uses; the build fails if `main` has moved). Weights only as sentence-transformers loads
# them (no ONNX, OpenVINO, TF or image files).
ENV HF_HOME=/opt/hf
RUN python -I -c "\
import os; from huggingface_hub import snapshot_download; \
common = ['onnx/*', 'openvino/*', 'imgs/*', '*.jpg', '*.webp', 'tf_model.h5']; \
pins = {'BAAI/bge-m3': ('5617a9f61b028005a4858fdac845db406aefb181', common + ['colbert_linear.pt', 'sparse_linear.pt']), \
        'sentence-transformers/paraphrase-MiniLM-L6-v2': ('c9a2bfebc254878aee8c3aca9e6844d5bbb102d1', common + ['pytorch_model.bin'])}; \
[print(m, snapshot_download(m, revision='main', ignore_patterns=skip)) for m, (_, skip) in pins.items()]; \
[open(f'/opt/hf/hub/models--{m.replace(\"/\", \"--\")}/refs/main').read().strip() == r or exit(f'{m} moved') for m, (r, _) in pins.items()]"

# The world: FreshWiki from STORM's repository at the pinned commit, its CSV and task list (make_corpus.py; the build
# fails when tasks.json differs from the committed one), the vector store (STORM's own code, about 15 minutes on CPU).
ARG STORM_SHA=7f6f5df264704c7568e052e2af75688ef79958ca
COPY make_corpus.py mouseion_storm.py tasks.json /opt/mouseion/
RUN git clone -q --branch NAACL-2024-code-backup https://github.com/stanford-oval/storm /tmp/storm \
 && git -C /tmp/storm checkout -q "$STORM_SHA" && test "$(git -C /tmp/storm rev-parse HEAD)" = "$STORM_SHA" \
 && python -I /opt/mouseion/make_corpus.py /tmp/storm/FreshWiki /opt/world >/dev/null \
 && cmp /opt/world/tasks.json /opt/mouseion/tasks.json \
 && cp /tmp/storm/FreshWiki/LICENSE /opt/world/FreshWiki-LICENSE && rm -rf /tmp/storm
RUN HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 STORM_WORK=/tmp/w MOUSEION_WORLD_LOG=/dev/null \
    python /opt/mouseion/mouseion_storm.py build-corpus --csv /opt/world/corpus.csv --vector-store /opt/world/vector_store

RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
# HF offline: no model download at run time. STORM sets LITELLM_LOCAL_MODEL_COST_MAP itself.
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 STORM_WORK=/home/runner/work \
    MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl
# Not `python -I`: the trial's PYTHONHASHSEED (record-storm.sh) must reach the interpreter.
ENTRYPOINT ["python", "/opt/mouseion/mouseion_storm.py", "run", "--vector-store", "/opt/world/vector_store", "--out", "/out"]
