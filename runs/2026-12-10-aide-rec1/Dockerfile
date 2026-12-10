# syntax=docker/dockerfile:1
# Mouseion, AIDE ML 0.2.2 recording run 1: AIDE as `aide` runs it (AIDE's own Dockerfile: python:3.10-slim, its
# requirements, a non-root user), its dependencies frozen at the release date, the 11 tasks made at build.
#   docker build -t mouseion/aide:0.2.2-rec1 .        (record-aide.sh does this when the image is missing)
# python:3.10-slim, index digest of 2026-12-09 (registry-1.docker.io)
FROM python:3.10-slim@sha256:6ff506466f8b1e981719b468cc0023b8ef000b983cdec0eafe119d01f379e31d

# aideml 0.2.2 and every dependency of its install_requires (AIDE's requirements.txt: torch, transformers, ...), as
# `uv pip compile aideml==0.2.2 --python-version 3.10 --exclude-newer 2025-11-06` resolved them on 2026-12-09 with
# PyPI and PyTorch's CPU index (no CUDA wheels), every file hash-checked. --no-deps: the lock is the whole set.
COPY requirements-lock-py310.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes \
      --index-url https://pypi.org/simple --extra-index-url https://download.pytorch.org/whl/cpu \
      -r /opt/mouseion/requirements-lock-py310.txt
# (torchtext 0.18 declares torch 2.3; the lock has 2.9 as uv resolved it. AIDE never imports torchtext: report only.)
RUN pip check; python -c "import aide, openai, black, pandas; print('aide', aide.__file__, 'openai', openai.__version__)"

# The launcher (aide.run.run plus the world log) and the tasks (AIDE's examples, scikit-learn's bundled data; no
# download). The build fails when the tasks' bytes differ from the committed tasks.json.
COPY mouseion_aide.py make_tasks.py tasks.json /opt/mouseion/
RUN python -I /opt/mouseion/make_tasks.py \
      "$(python -c 'import aide, os; print(os.path.join(os.path.dirname(aide.__file__), "example_tasks"))')" /tasks \
 && cmp /tasks/tasks.json /opt/mouseion/tasks.json

# A user whose name and home don't contain "aide/": AIDE's traceback filter drops every frame line holding "aide/"
# (interpreter.exception_summary), so a workspace under such a path would lose the script's own frames.
# The launcher runs as a script (sys.path[0] is /opt/mouseion, as the `aide` console script's is its bin directory),
# from an empty home; logs and workspaces go to /out (record-aide.sh mounts the trial's folder there).
RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/opt/mouseion/mouseion_aide.py"]
