# syntax=docker/dockerfile:1
# Mouseion, Vanna 2.0.2 recording run 1: the quickstart notebook's agent (mouseion_vanna.py), its dependencies frozen
# at the release date, the 12 tasks' BIRD dev databases.
#   docker build -t mouseion/vanna:2.0.2-rec1 .      (record-vanna.sh does this when the image is missing)
# Needs world/ next to this file: make_tasks.py's output (tasks.json and the five databases; README "How to run").
# python:3.12-slim, index digest of 2026-12-10 (registry-1.docker.io), as PR-Agent's run
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# vanna[openai] 2.0.2 and every dependency, as `uv pip compile` (vanna[openai]==2.0.2, --python-version 3.12,
# --exclude-newer 2026-02-03) resolved them on 2026-12-10, every file hash-checked: openai 2.16.0, httpx 0.28.1,
# pandas 3.0.0, numpy 2.4.2, pydantic 2.12.5, plotly 6.5.2. --no-deps: the lock is the whole set.
COPY requirements-lock-py312.txt /opt/mouseion/
RUN pip install --no-cache-dir --no-deps --require-hashes -r /opt/mouseion/requirements-lock-py312.txt \
 && pip check && python -c "import vanna, openai, pandas; print('vanna', vanna.__file__, 'openai', openai.__version__, 'pandas', pandas.__version__)"

# The launcher and the world. The build fails when the tasks differ from the committed tasks.json or a database
# from the sha256 it names.
COPY mouseion_vanna.py tasks.json /opt/mouseion/
COPY world/ /tasks/
RUN cmp /tasks/tasks.json /opt/mouseion/tasks.json && python -I -c "import hashlib, json; \
[hashlib.sha256(open(f'/tasks/{t[\"db_id\"]}/{t[\"db_id\"]}.sqlite', 'rb').read()).hexdigest() == t['db_sha256'] or exit(t['name']) \
 for t in json.load(open('/tasks/tasks.json'))]"
# The trial runs from an empty working directory (the database copy, Vanna's per-user CSV folder, the world log);
# record-vanna.sh mounts the trial's folder at /out and the launcher works in /out/work.
RUN useradd -m -u 1000 runner && mkdir -p /out && chown runner /out
USER runner
WORKDIR /home/runner
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["sh", "-c", "mkdir -p /out/work && cd /out/work && exec python /opt/mouseion/mouseion_vanna.py \"$@\"", "mouseion_vanna"]
