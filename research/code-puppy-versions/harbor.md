# Harbor 0.27.0: how it installs and runs Code Puppy

Source: `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/code_puppy.py`. §1–2 were captured by building
the adapter with Harbor's `AgentFactory` (`-m openai/kit.glm-5.3-flash --base-url
http://192.0.2.1:8788/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
--ak version=0.0.971 --ak reasoning_effort=high`) and running `install` and `run` against a fake environment that
records each `exec` (`drivers/harbor_cmd.py`, Harbor 0.27.0 venv, `python -I`, in the jail).

## 1. Install

As root: `ensure_system_dependencies(curl, ca_certificates, coreutils, ripgrep)` (checks `curl`, `stdbuf`, `rg`;
installs with apt-get/dnf/yum/apk). Then as the agent user:

```bash
set -euo pipefail; curl -LsSf https://astral.sh/uv/install.sh | sh && export PATH="$HOME/.local/bin:$PATH" &&
uv tool install --python 3.13 code-puppy==0.0.971 && code-puppy --version
```

The latest uv, the latest CPython 3.13 uv offers, and **whatever versions of the ~120 unpinned dependencies PyPI has
that day** (`README.md`). Version command: `export PATH=…; code-puppy --version` (last line).

## 2. Run (two commands, env `CODE_PUPPY_API_KEY=<key>`)

```bash
mkdir -p $HOME/.code_puppy && printf '%s' <b64> | base64 -d > $HOME/.code_puppy/extra_models.json &&
printf '%s' <b64> | base64 -d > $HOME/.code_puppy/puppy.cfg && chmod 600 $HOME/.code_puppy/*.json $HOME/.code_puppy/puppy.cfg

export PATH="$HOME/.local/bin:$PATH"; set -o pipefail; code-puppy --yolo true --disable-ask-user-question \
  --usage-file /logs/agent/code-puppy-usage.json --model openai/kit.glm-5.3-flash --prompt '<instruction>' \
  2>&1 </dev/null | stdbuf -oL tee /logs/agent/code-puppy.txt; cp_status=$?; if [ ! -s /logs/agent/code-puppy-usage.json ];
  then echo 'code-puppy produced no result: …' >&2; exit 1; fi; exit $cp_status
```

`extra_models.json` (provider `openai` with a user-supplied base URL and `--api-format openai_chat_completions` →
type `custom_openai`; the key is referenced, never written):

```json
{
  "openai/kit.glm-5.3-flash": {
    "type": "custom_openai",
    "name": "kit.glm-5.3-flash",
    "custom_endpoint": {
      "url": "http://192.0.2.1:8788/r/__TRIAL__/v1",
      "api_key": "$CODE_PUPPY_API_KEY"
    }
  }
}
```

`puppy.cfg`:

```ini
[puppy]
puppy_name = Puppy
owner_name = User
auto_save_session = false
model_settings_openai_kit_glm_5_3_flash_reasoning_effort = high
```

The instruction goes through `_neutralize_instruction` (`Task request:\n` before a leading `!` or `/`), then
`shlex.quote`. Harbor reads `/logs/agent/code-puppy-usage.json` (input, output, cache-read tokens, cost) afterwards.
Without `--api-format`, provider `openai` with a base URL still becomes `custom_openai` (the canonical provider is
not a native one once a URL is given); `--api-format openai_responses` would give `custom_openai_responses`.

## 3. What reaches the wire from these settings

| Setting | Effect |
|---|---|
| `--model openai/kit.glm-5.3-flash` | the alias; `name` `kit.glm-5.3-flash` is the body's `model`; the alias's `glm-5.3` switches on Zhipu's `thinking` and `reasoning_effort` (`request-assembly.md` §2) |
| `reasoning_effort = high` | **dropped** for this model (not a supported setting for the alias); the wire carries `reasoning_effort: "max"` |
| no `context_length` | window assumed 128,000 → `max_completion_tokens` 19,200, compaction at 108,800 tokens |
| `--yolo true` | no approval prompts; `parallel_tool_calls` not sent |
| `--disable-ask-user-question` | `ask_user_question` left out of the tools (17 remain) |
| `</dev/null` | stdin not a TTY: destructive-command guard hard-blocks instead of asking (`tool-results.md` §2) |
| `auto_save_session = false` | no effect on headless saving (`memory.md`) |

## 4. What our wrapper must change, and why

`mouseion_code_puppy.py` (phase 3), subclassing `MouseionAgent` and `CodePuppy`:

1. **Trial id in the base URL.** The URL travels inside the base64 of `extra_models.json`, so the mixin's
   `__TRIAL__` substitution on commands never sees it. Override `_build_model_definition` to pass the URL through
   `self.trial_url()` before Harbor encodes the file.
2. **Effort (decision 11):** override `_render_puppy_cfg` to add
   `model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high` (key built with Code Puppy's own sanitizer:
   `.`, `-`, `/` → `_`, lower case). Checked offline (`toolshigh`): the wire then carries `"reasoning_effort":"high"`
   and nothing else changes (body 1 byte longer than with `max`). Harbor's own line stays as shipped (harmless).
3. **Dependencies frozen (decision 11):** override `install` to write a constraints file (the 123 pins of
   `uv-tool-freeze-0.0.971.txt`, or the user's choice, "For the user" 1) and run
   `uv tool install --python 3.13.14 --constraints <file> code-puppy==0.0.971`; pin uv as well
   (`https://astral.sh/uv/0.11.29/install.sh`), since uv chooses the CPython build and the patch level is in the
   `x-stainless-runtime-version` header.
4. `HOME_DIRS = ("$HOME/.code_puppy",)` (absolute in the container: the agent user's home; the autosaved session and
   the spilled results), `INSTALL_RECORD = "export PATH=$HOME/.local/bin:$PATH; code-puppy --version; uv tool list
   --show-version-specifiers; uv pip freeze --python $(uv tool dir)/code-puppy/bin/python"`.
5. `POST_EXIT_WAIT`: none needed (no request after the last reply in headless mode). Keep `RUN_MARK = "code-puppy
   --yolo"` unset unless background sub-agents show up in the recordings.
6. Nothing else: no telemetry setting exists (none is sent); the PyPI version check stays as shipped ("For the user"
   3); the proxy never edits requests.

Harbor's adapter can be pointed at the proxy as is (base URL and key by environment); only the trial id and the
effort need the wrapper.
