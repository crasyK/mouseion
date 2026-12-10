# AIDE ML 0.2.2: the run wrapper (in place of harbor.md)

AIDE isn't a terminal agent and Harbor has no adapter for it; the pilot's decision (`docs/specialized-pilot.md`)
is a Docker wrapper of our own on the gaming PC. Files: `runs/2026-12-10-aide-rec1/`.

## The image (`Dockerfile`)

- `python:3.10-slim`, pinned by digest (AIDE's own Dockerfile uses `python:3.10-slim`).
- `pip install --no-deps --require-hashes -r requirements-lock-py310.txt` (237 packages as uv resolved AIDE's
  `requirements.txt` on 2025-11-06, PyTorch's CPU wheels), then `pip check` in its own step (its output is in the build log; it doesn't fail the build, for the reason below). AIDE's own Dockerfile
  installs `requirements.txt` unpinned (today's versions); pinning to the release date keeps the SDK, black and
  pandas the ones 0.2.2 shipped with (openai 2.7.1, black 24.3.0, pandas 2.1.4). One known mismatch: torchtext 0.18.0
  declares torch 2.3 while the lock has torch 2.9.0+cpu (AIDE never imports torchtext; a script that does would fail,
  as it would in AIDE's own image today).
- `make_tasks.py` builds `/tasks/<task>/{data,answers}` and the image refuses to build unless `/tasks/tasks.json`
  equals the committed `tasks.json` (sha256 of every file).
- user `runner` (uid 1000), working directory `/home/runner`; no path contains `aide/` (AIDE's traceback filter
  drops such lines).
- entry point `python /opt/mouseion/mouseion_aide.py` (a script path, so the working directory isn't on `sys.path`).

## The launcher (`mouseion_aide.py`)

Equal to the `aide` console script (`aide.run:run`, overrides from `sys.argv`) plus three **observers** that write
the world log (`$MOUSEION_WORLD_LOG`): `Agent.step` (before: the journal size and `random.getstate()`; the first also
the task and the parsed config), `Agent.update_data_preview` (before: the input files' manifest) and
`Interpreter.run` (after: what it returned). They wrap AIDE's functions without changing arguments, results or order
and touch no request. This is the AIDE analogue of the `MouseionAgent` wrappers' install record: the raw world the
copy needs, since a code-executing harness's tool results aren't all in the model's requests (a trimmed output is
lost; the random state isn't visible at all).

## The command (`record-aide.sh`)

```
docker run --rm --cpus 4 --memory 8g -e OPENAI_API_KEY -e OPENAI_BASE_URL=http://192.0.2.1:8788/r/<id>/v1 \
  -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl -v <out>:/out mouseion/aide:0.2.2-rec1 \
  data_dir=/tasks/<task>/data goal=<goal> eval=<eval> agent.code.model=kit.glm-5.3-flash \
  agent.feedback.model=kit.glm-5.3-flash agent.steps=8 exec.timeout=300 generate_report=False \
  log_dir=/out/logs workspace_dir=/out/workspaces
```

What differs from AIDE's defaults, and why:

| Setting | Default | Run | Why |
|---|---|---|---|
| `agent.code.model`, `agent.feedback.model` | `o4-mini`, `gpt-4.1-mini` | `kit.glm-5.3-flash` | the lab's model; a non-OpenAI name is what sends AIDE to `OPENAI_BASE_URL` (an OpenAI name goes to api.openai.com) |
| `agent.steps` | 20 | 8 | about 30 minutes per task; still 5 drafts plus 3 debug/improve steps |
| `exec.timeout` | 3600 | 300 | a runaway script can't take the trial's time; also changes the text ("within 5 minutes") |
| `generate_report` | True | False | the report goes to api.openai.com with the key (`side-calls.md`) |
| `log_dir`, `workspace_dir` | `logs`, `workspaces` | under `/out` | kept after the container ends |

The key: `MOUSEION_PROXY_KEY` (else the PC's key file) exported as `OPENAI_API_KEY` and passed to the container by
name, never on a command line. Each trial's container is killed after 45 minutes (`TRIAL_TIMEOUT`).
