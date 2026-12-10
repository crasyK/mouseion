# Prime Agent 0.10.5 under Harbor 0.27.0: our own wrapper

Harbor 0.27.0 has **no Prime Agent adapter**. Prime Agent keeps pi's `models.json` and pi's CLI shape (`-p`, `--mode
json`, `--provider`, `--model`, `--thinking`, `--session-dir`), so the base is Harbor's **`Pi`** adapter (`pi.py`, see
`../omp-versions/harbor.md` for what it does), with the install replaced. Design for `runs/<date>-prime-agent-rec1/
mouseion_prime_agent.py` (phase 3, not written).

Shape: `class MouseionPrimeAgent(MouseionAgent, Pi)`.

| # | Change against Harbor's `Pi` | Why |
|---|---|---|
| 1 | **Install** the release archive: download `prime-agent-0.10.5-linux-x64.tar.gz` from the GitHub release, check sha256 `b9f653f4…94f3b3`, unpack to `/opt/prime-agent`, link `prime-agent`; needs glibc (a musl image would need another build) | Prime Agent is a Rust binary, not an npm package; the installer script `app.primeintellect.ai/prime-agent/install.sh` fetches the same archive |
| 2 | **Pre-provision the kernel at install**: install `uv`, then do the bootstrap's steps (there is no bootstrap-only command; a `-p` run would call the model): `uv python install 3.11`, `uv venv ~/.prime/agent/kernel-venv --python 3.11 --managed-python --seed`, `uv pip install` of `/opt/prime-agent/prime-agent-runtime dill requests httpx pyyaml tomli python-dotenv pandas numpy scipy beautifulsoup4 lxml pydantic tyro` and the 9 skill packages (editable), then let Prime Agent's own bootstrap check (`kernel_ready`: a `.bootstrap-version` marker with the runtime identity) finish it on first start, with the uv cache warm | otherwise every trial spends ~30 s and ~300 MB of downloads on its first start, inside the agent's time budget and before the first request; the first request's bytes do not depend on it (`p1` vs `p2`) |
| 3 | Config `~/.prime/agent/models.json` (pi's schema): provider `kit`, `api: openai-completions`, `baseUrl` (with `__TRIAL__`), `apiKey: "MOUSEION_PROXY_KEY"`, model `kit.glm-5.3-flash` with `reasoning: true`, `contextWindow: 200000`, `maxTokens: 16384` | same values as pi's recordings; the provider id is not in the prompt (the model id decides `model_prompts.toml` rules) |
| 4 | `compat.supportsDeveloperRole`: **not set** (as shipped, `developer`) unless the user decides otherwise (`README.md` §For the user) | pi's wrapper sets false; this one is the user's call |
| 5 | Command: `prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high --session-dir /logs/agent/prime-agent/sessions "$TASK" </dev/null` | the session dir also enters the prompt (conversation-log line) |
| 6 | Env: `DO_NOT_TRACK=1` (telemetry off; bytes unchanged), `UV_OFFLINE=1` only if the kernel is fully pre-provisioned | no analytics from a recording run |
| 7 | `HOME_DIRS = ("~/.prime/agent", "/logs/agent/prime-agent")`, `INSTALL_RECORD = "prime-agent --version; sha256sum /opt/prime-agent/prime-agent; ~/.prime/agent/kernel-venv/bin/python -m pip list"` | sessions, harness state, kernel packages (they enter tool results) |
| 8 | No `POST_EXIT_WAIT` | the post-run summary/review/refine requests run inside the process before it exits |
| 9 | ATIF: skip or best effort | Prime's session JSONL is pi-lineage but its own (`version: 3`, custom entries) |

Effort and endpoint are both settable: `--thinking high` → `reasoning_effort: "high"`; `baseUrl` in `models.json`.

Not used: `--offline` (would it change bytes? the body did not change with `PI_OFFLINE=1`, run `p3`, but it also
stops catalog refreshes we don't need; harmless either way), `--no-skills` (changes the prompt), `--no-context-files`.
