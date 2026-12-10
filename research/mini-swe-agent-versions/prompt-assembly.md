# mini-swe-agent 2.4.6: how the prompt is built

All of mini-swe-agent's model-facing text is in its YAML config, rendered with Jinja. Under Harbor the config is the
packaged `minisweagent/config/mini.yaml` (`-c mini`) merged with Harbor's dotted overrides, none of which touch a
template (`harbor.md` §3). Rendering is always `jinja2.Template(t, undefined=StrictUndefined).render(**vars)`: Jinja's
defaults, so **a template's final newline is dropped** (`keep_trailing_newline=False`), no autoescaping, no
`trim_blocks`.

## 1. System message (`agent.system_template`)

```text
You are a helpful assistant that can interact with a computer.
```

One sentence, 62 bytes, no host values (`system-prompt-2.4.6.txt`). The YAML literal ends with a newline that Jinja
drops.

## 2. The first user message (`agent.instance_template`): the real prompt

`DefaultAgent.run(task)` renders it once, at the start, with `get_template_vars()`:
`recursive_merge(agent config, environment vars, model config, {n_model_calls, model_cost, elapsed_seconds},
{task})`, where the environment's vars are its config (`cwd`, `env`, `timeout`), `platform.uname()._asdict()`
(`system`, `node`, `release`, `version`, `machine`, `processor`) and **all of `os.environ`** (later keys win, so an
environment variable named `system` or `task`… would shadow the template's; uppercase names don't collide).

The template (2,834 bytes rendered with placeholders, `instance-message-2.4.6.txt`) uses:

| Variable | Where | Value under Harbor |
|---|---|---|
| `task` | first line: `Please solve this issue: {{task}}` | Harbor's instruction, verbatim (inserted as a value: braces in it are not re-rendered) |
| `system`, `release`, `version`, `machine` | `<system_information>\n{{system}} {{release}} {{version}} {{machine}}\n</system_information>` | the container's uname: Linux, the host kernel's release and build string (on the gaming PC's WSL2, e.g. `6.6.87.2-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC …`), `x86_64` |
| `system == "Darwin"` | under "### Edit files with sed:" | a macOS note; never on Linux |

**A Jinja quirk the model sees:** `### Edit files with sed:\n\n{%- if system == "Darwin" -%}…{%- endif -%}\n\n```bash`
strips the whitespace on both sides, so on Linux the heading runs into the fence: `### Edit files with sed:```bash`
(seen on the board too).

The message tells the model the workflow, that every response needs a `bash` tool call, that each command runs in a
new subshell, and to finish with `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` alone ("After this command, you cannot
continue working on this task").

Host values in the rebuild: replay reads uname from the recorded message's `<system_information>` line and the task
from between the template's rendered prefix and suffix; live takes `platform.uname()`.

## 3. Texts that come later

- **Tool results** (`model.observation_template`): `tool-results.md`.
- **Format errors** (`model.format_error_template`): a user message when a reply has no valid bash call
  (`request-assembly.md` §4):

  ```text
  Tool call error:

  <error>
  {{error}}
  </error>

  Here is general guidance on how to submit correct toolcalls:
  … (the bash call's shape, the submit command)
  ```

  or, when the reply was cut off (`finish_reason` `length`, or `tool_calls` without calls), one sentence: "Your
  previous response reached the output token limit (finish_reason=length) before you produced a tool call, so it was
  cut off. Respond more concisely and finish with exactly one bash tool call. If you need to think more, do so
  briefly."

Nothing else: no date, no working directory, no project files, no skills, no memory.
