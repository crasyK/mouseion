"""Mouseion's Harbor wrapper for Trae Agent main e839e559 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `TraeAgent` adapter (`harbor/agents/installed/trae_agent.py`) as shipped, with `harbor_ext/
mouseion_base.py`'s shared behaviour and these changes (research/trae-agent-versions/harbor.md §2; the user's
decisions: plan-automation.md §4 decision 14, docs/overnight-2026-11-26.md item 34):

1. One recording id per trial (mixin): `__TRIAL__` in the base URL becomes the trial's folder name. The adapter writes
   the URL into `/logs/agent/trae_config.yaml` through a shell heredoc (`model_providers.openai.base_url`), so the
   mixin's `exec_as_agent` rewrites it there. Harbor sets no `OPENAI_BASE_URL` (which would override the file).
2. **Trae pinned at main e839e559ac61bdd0e057c375dd1dee391fee797d** (what Harbor installs today; Trae has no releases):
   the record script passes `--ak version=<that sha>`, which the adapter appends as `@<sha>` to its git URL. The
   wrapper refuses any other version.
3. **The dependencies pinned to the repo's own uv.lock** (the user's decision, item 34): Harbor's `uv tool install
   --python 3.12 "trae-agent[test,evaluation] @ git+…"` ignores the lock and today resolves pydantic 2.14, which breaks
   Trae's pinned `mcp==1.12.2` (`trae-cli --help` fails with an ImportError: the install fails). The install command
   first writes `CONSTRAINTS` (research/trae-agent-versions/drivers/constraints-uvlock.txt: `uv export --frozen` of
   the lock with both extras, 110 packages, openai 1.86.0, httpx 0.28.1, pydantic 2.11.5) to
   `/tmp/mouseion-trae-constraints.txt` and adds `-c /tmp/mouseion-trae-constraints.txt` to that `uv tool install`.
   The OpenAI SDK's version decides the body's top-level key order and the headers, so it must not drift. The static
   check installs the same way (from the archive of the same commit) and gets research's freeze-uvlock.txt exactly.
4. What was installed (mixin, `INSTALL_RECORD`): uv's version, `trae-cli --version`, the tool's path, its Python's
   version, the tool venv's full `uv pip freeze`, the constraint file's sha256 → `/logs/agent/install.txt`.
5. Trae's home in the container (mixin, `HOME_DIRS`): `$HOME/.trae-agent` (CKG databases; unused with Harbor's tool
   list) → `/logs/agent/home.tgz`. The trajectory (every request's messages and every response) and the patch are
   already in `/logs/agent/`.

Not changed, and why:
- **Route:** `-m openai/kit.glm-5.3-flash` without `--api-format`: Harbor writes provider `openai`, so Trae calls
  `client.responses.create` (the Responses API, not streamed), as Harbor starts it (the user's decision 14). The
  proxy translates Responses ↔ KIT's Chat Completions (proxy/README.md).
- **Effort:** none. Trae's model config has no reasoning setting (an unknown key is a TypeError at load) and its
  clients send no extra body; as fx (decision 11), Trae runs without effort and the proxy doesn't add one.
- **Sampling and limits as the adapter ships them:** temperature 0.7, top_p 0.95, max_tokens 16,384, top_k 20 (unused
  on this route), max_retries 10, parallel tool calls, max_steps 200, Lakeview off, the four tools.
- **uv's Python:** `--python 3.12` as shipped (3.12.13 in the static check); only the `X-Stainless-Runtime-Version`
  header depends on the patch release, not the body. Recorded in `install.txt`.
- **No wait after the run** (`POST_EXIT_WAIT`): Trae sends nothing after its last reply.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_trae_agent:MouseionTraeAgent -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR>
     --ak version=e839e559ac61bdd0e057c375dd1dee391fee797d ...
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from harbor.agents.installed.trae_agent import TraeAgent
from mouseion_base import MouseionAgent

COMMIT = "e839e559ac61bdd0e057c375dd1dee391fee797d"
CONSTRAINTS_PATH = "/tmp/mouseion-trae-constraints.txt"
INSTALL_MARK = 'uv tool install --python 3.12 "trae-agent[test,evaluation] @ '
# research/trae-agent-versions/drivers/constraints-uvlock.txt (the repo's uv.lock at e839e559, both extras)
CONSTRAINTS = """\
aiohappyeyeballs==2.6.1
aiohttp==3.12.13
aiosignal==1.4.0
altgraph==0.17.4
annotated-types==0.7.0
anthropic==0.54.0
anyio==4.9.0
asyncclick==8.1.8
attrs==25.3.0
cachetools==5.5.2
certifi==2025.4.26
cfgv==3.4.0
charset-normalizer==3.4.2
click==8.2.1
colorama==0.4.6
coverage==7.9.0
datasets==3.6.0
dill==0.3.8
distlib==0.3.9
distro==1.9.0
docker==7.1.0
filelock==3.18.0
frozenlist==1.7.0
fsspec==2025.3.0
google-auth==2.40.3
google-genai==1.24.0
h11==0.16.0
hf-xet==1.1.5
httpcore==1.0.9
httpx==0.28.1
httpx-sse==0.4.1
huggingface-hub==0.33.2
identify==2.6.12
idna==3.10
iniconfig==2.1.0
jiter==0.10.0
jsonpath-ng==1.7.0
jsonschema==4.25.0
jsonschema-specifications==2025.4.1
linkify-it-py==2.0.3
macholib==1.16.3
markdown-it-py==3.0.0
mcp==1.12.2
mdit-py-plugins==0.4.2
mdurl==0.1.2
multidict==6.6.3
multiprocess==0.70.16
nodeenv==1.9.1
numpy==2.3.1
ollama==0.5.1
openai==1.86.0
packaging==25.0
pandas==2.3.0
pefile==2023.2.7
pexpect==4.9.0
platformdirs==4.3.8
pluggy==1.6.0
ply==3.11
pre-commit==4.2.0
propcache==0.3.2
ptyprocess==0.7.0
pyarrow==20.0.0
pyasn1==0.6.1
pyasn1-modules==0.4.2
pydantic==2.11.5
pydantic-core==2.33.2
pydantic-settings==2.10.1
pygments==2.19.2
pyinstaller==6.15.0
pyinstaller-hooks-contrib==2025.8
pytest==8.4.0
pytest-asyncio==1.0.0
pytest-cov==6.2.0
pytest-mock==3.14.1
python-dateutil==2.9.0.post0
python-dotenv==1.1.0
python-multipart==0.0.20
pytz==2025.2
pywin32==310
pywin32-ctypes==0.2.3
pyyaml==6.0.2
referencing==0.36.2
requests==2.32.4
rich==14.0.0
rpds-py==0.26.0
rsa==4.9.1
ruff==0.12.4
setuptools==80.9.0
six==1.17.0
sniffio==1.3.1
socksio==1.0.0
sse-starlette==3.0.2
starlette==0.47.2
tenacity==8.5.0
textual==5.2.0
tqdm==4.67.1
tree-sitter==0.21.3
tree-sitter-languages==1.10.2
types-pyyaml==6.0.12.20250516
typing-extensions==4.14.0
typing-inspection==0.4.1
tzdata==2025.2
uc-micro-py==1.0.3
unidiff==0.7.5
urllib3==2.5.0
uvicorn==0.35.0
virtualenv==20.31.2
websockets==15.0.1
xxhash==3.5.0
yarl==1.20.1
"""
_PATH = 'export PATH="$HOME/.local/bin:$PATH"'
_TPY = "$(uv tool dir)/trae-agent/bin/python"


class MouseionTraeAgent(MouseionAgent, TraeAgent):
    HOME_DIRS = ("$HOME/.trae-agent",)
    INSTALL_RECORD = (f'{_PATH}; uv --version; trae-cli --version; uv tool list --show-paths; '
                      f'"{_TPY}" --version; uv pip freeze --python "{_TPY}"; sha256sum {CONSTRAINTS_PATH}')

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self._version != COMMIT:
            raise ValueError(f"Mouseion's Trae Agent entry is pinned at {COMMIT}: pass --ak version={COMMIT}")

    def edit_command(self, command: str) -> str:
        if INSTALL_MARK in command:
            command = command.replace(INSTALL_MARK, INSTALL_MARK.replace(
                "--python 3.12 ", f"--python 3.12 -c {CONSTRAINTS_PATH} "), 1)
            command = f"cat > {CONSTRAINTS_PATH} <<'MOUSEION_CONSTRAINTS_EOF'\n{CONSTRAINTS}MOUSEION_CONSTRAINTS_EOF\n{command}"
        return command


def _check_constraints() -> None:
    """The embedded set equals research's file when this folder sits in the Mouseion tree (not on the PC)."""
    here = Path(__file__).resolve().parent
    src = here.parents[1] / "research" / "trae-agent-versions" / "drivers" / "constraints-uvlock.txt"
    if src.exists() and src.read_text() != CONSTRAINTS:
        raise RuntimeError("CONSTRAINTS differs from research/trae-agent-versions/drivers/constraints-uvlock.txt")


_check_constraints()
