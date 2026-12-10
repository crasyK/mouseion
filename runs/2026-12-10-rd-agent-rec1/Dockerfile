# syntax=docker/dockerfile:1
# Mouseion, R&D-Agent 1.0.0 recording run 1: `rdagent data_science --competition <task>` (Microsoft's README: a
# Python 3.10/3.11 environment, `pip install rdagent`), its dependencies frozen at the release date, the code
# environment R&D-Agent runs the model's scripts in, and the 11 tasks made at build.
#   docker build -t mouseion/rd-agent:1.0.0-rec1 .        (record-rd-agent.sh does this when the image is missing)
# python:3.11-slim, index digest of 2026-12-10 (registry-1.docker.io)
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

# strace: R&D-Agent's pipeline check runs `strace -e trace=file -f -o trace.log python -m coverage run main.py`
# (its own DS image installs it too: rdagent/scenarios/kaggle/docker/DS_docker/Dockerfile).
RUN apt-get update && apt-get install -y --no-install-recommends strace && rm -rf /var/lib/apt/lists/* \
 && strace -V | head -1

# rdagent 1.0.0 and every dependency, as `uv pip compile` (rdagent==1.0.0, the sdist's constraints/3.11.txt,
# --exclude-newer 2026-09-24, the day after the release) resolved them on 2026-12-10, every file hash-checked.
COPY requirements-lock-py311.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/requirements-lock-py311.txt \
 && python -c "import rdagent, litellm, openai; from importlib.metadata import version as v; print('rdagent', v('rdagent'), 'litellm', v('litellm'), 'openai', openai.__version__)"

# The code environment. R&D-Agent runs the model's main.py in a conda env named `kaggle`
# (DS_CODER_COSTEER_ENV_TYPE=conda: CondaConf(conda_env_name="kaggle")) whose PATH it learns from
# `conda run -n kaggle --no-capture-output env`. Here that env is a venv with the usual tabular stack (pandas,
# numpy, scipy, scikit-learn, lightgbm, coverage; kenv-lock-py311.txt, same date) and `conda` is a three-line
# stand-in that answers only that one question (README "For the user": no conda, no Kaggle GPU image).
COPY kenv-lock-py311.txt /opt/mouseion/
RUN python -m venv /opt/kaggle-env \
 && /opt/kaggle-env/bin/pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/kenv-lock-py311.txt \
 && /opt/kaggle-env/bin/python -m coverage --version | head -1 \
 && printf '#!/bin/sh\n# stand-in: `conda run -n kaggle --no-capture-output env` prints the code env PATH (nothing else)\ncase "$*" in\n  "run -n kaggle --no-capture-output env") echo "PATH=/opt/kaggle-env/bin:/usr/local/bin:/usr/bin:/bin" ;;\n  *) echo "conda stand-in: only run -n kaggle --no-capture-output env" >&2; exit 1 ;;\nesac\n' > /usr/local/bin/conda \
 && chmod 755 /usr/local/bin/conda && conda run -n kaggle --no-capture-output env

# The launcher (rdagent's CLI plus the world log) and the tasks (scikit-learn's bundled data; no download). The
# build fails when the tasks' bytes differ from the committed tasks.json. The held-out answers are dropped: nothing
# grades them in this run and the model's code must not find them.
COPY mouseion_rd-agent.py make_tasks.py tasks.json /opt/mouseion/
RUN /opt/kaggle-env/bin/python -I /opt/mouseion/make_tasks.py /tasks \
 && cmp /tasks/tasks.json /opt/mouseion/tasks.json && rm -rf /tasks/answers

# A non-root user; R&D-Agent's working directory (git_ignore_folder/, log/, pickle_cache/) is /out
# (record-rd-agent.sh mounts the trial's folder there).
RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /out
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["python", "/opt/mouseion/mouseion_rd-agent.py"]
