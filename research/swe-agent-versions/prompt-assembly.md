# SWE-agent: how the prompt is built

All model-facing text comes from the YAML config, rendered with `jinja2.Template(t).render(**format_dict)` (Jinja's
defaults: the template's own final newline dropped, no autoescape, **undefined variables render as empty strings**,
not errors). Under Harbor the config is `config/default.yaml` ("Formerly called: anthropic_filemap.yaml"), copied and
patched by Harbor (`harbor.md` §2; the patch touches only `agent.model`). `yaml.safe_dump` re-quotes the templates but
they load back identical (checked: the rendered messages equal those from the unpatched file).

## 1. System message (`agent.templates.system_template`)

```text
You are a helpful assistant that can interact with a computer to solve tasks.
```

77 bytes, no host values (`system-prompt-main-3ea751c.txt`; v1.1.0 the same). It goes as a plain string
`{"role":"system","content":…}` and is never marked by the cache-control processor (its roles are user and tool).

## 2. Demonstrations

None: default.yaml lists no `demonstrations` (the older SWE-agent configs put a whole demo trajectory here).

## 3. The first user message (`instance_template`): the real prompt

Rendered once in `setup` from `_get_format_dict(**state)`: the tools' `env_variables` (PAGER, …), `command_docs`
(unused by this template), `problem_statement`, `repo` (`/app`), the problem statement's extra fields (none), and the
**state**: `tools.get_state(env)` runs each bundle's state command (`_state_anthropic` from `edit_anthropic`), which
writes `{"working_dir": os.getcwd()}` into `/root/state.json`, read back by SWE-agent.

`instance-message-main-3ea751c.txt` (1,256 bytes with an empty task):

| Variable | Where | Value under Harbor |
|---|---|---|
| `working_dir` | three times: `<uploaded_files>\n{{working_dir}}\n</uploaded_files>`, "in the directory {{working_dir}}", "in the {{working_dir}} directory" | the task's working directory as Python's `os.getcwd()` sees it in the container: `/app` (or `/testbed`). If the state command fails (no `python3` on the shell's `PATH`), it renders as **empty** |
| `problem_statement` | `<pr_description>\n{{problem_statement}}\n</pr_description>` | the file Harbor wrote: the instruction **plus the heredoc's newline**, so the model sees a blank line before `</pr_description>` |

The text is SWE-bench's: "I've uploaded a python code repository … Consider the following PR description", "I've
already taken care of all changes to any of the test files … you DON'T have to modify the testing logic", "make the
minimal changes to non-tests files", five steps (find code, reproduce with `python <filename.py>`, edit, rerun, edge
cases), "Your thinking should be thorough and so it's fine if it's very long." Nothing in it is adapted to
Terminal-Bench; braces in the task are inserted as a value, not re-rendered.

## 4. Later user-side texts

- `next_step_template`: `OBSERVATION:\n{{observation}}`; `next_step_no_output_template`: `Your command ran successfully
  and did not produce any output.`; the truncated template is the code default (`Observation: …<response clipped>…`,
  note the different capitalisation); `tool-results.md`.
- The re-ask texts (`request-assembly.md` §4): the function-calling parser's `error_message` (Jinja on `error_code`),
  `filter.blocklist_error_template`, `shell_check_error_template`.
- The submit review message comes from the registry (`SUBMIT_REVIEW_MESSAGES`), printed by the `submit` tool itself
  with `{{diff}}` replaced: it is a tool result, not a template SWE-agent renders.

## 5. Host values, summed up

`${WORKING_DIR}` (container path), `${TASK}` (+ `\n`). No date, OS, model name, git state or file listing. Fixed by
config, not by the host: tool docstrings, error texts, the review message.
