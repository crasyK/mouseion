# syntax=docker/dockerfile:1
# Mouseion, PR-Agent 0.51.0 recording run 1: PR-Agent's CLI with the local git provider (pr_agent.cli.run through
# mouseion_pra.py), its dependencies frozen at the survey pin's date, the 11 tasks' repositories as git bundles.
#   docker build -t mouseion/pr-agent:0.51.0-rec1 .      (record-pr-agent.sh does this when the image is missing)
# python:3.12-slim, index digest of 2026-12-10 (registry-1.docker.io); PR-Agent needs Python >= 3.12
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# git: GitPython (PR-Agent's local git provider) runs the git binary. Debian's current package; its output is
# recorded in the world log, so the replay doesn't depend on its version (image.txt keeps the image id).
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/* && git --version

# pr-agent 0.51.0 and every dependency, as `uv pip compile` (pr-agent==0.51.0, --python-version 3.12,
# --exclude-newer 2026-12-01) resolved them on 2026-12-10, every file hash-checked: litellm 1.110.1, openai 3.62.0,
# httpx 0.29.0, tiktoken 0.14.0, jinja2 3.1.6, dynaconf 3.3.5, gitpython 3.2.1. --no-deps: the lock is the whole set.
COPY requirements-lock-py312.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/requirements-lock-py312.txt \
 && pip check && python -c "import pr_agent, litellm, openai; print('pr-agent', pr_agent.__file__, 'openai', openai.__version__)"
# No tiktoken download: PR-Agent points tiktoken at LiteLLM's bundled encoding files (token_handler.py,
# _use_bundled_tiktoken_files), as in the static check, which saw no socket attempt.
COPY mouseion_pra.py trial.py tasks.json /opt/mouseion/
COPY world/ /opt/mouseion/world/
RUN useradd -m -u 1000 runner && mkdir -p /out /work && chown runner /out /work
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1 GIT_CONFIG_NOSYSTEM=1
ENTRYPOINT ["python", "-I", "/opt/mouseion/trial.py"]
