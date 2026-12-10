# mini-swe-agent 2.4.6: tool results

One tool, `bash` (`models/utils/actions_toolcall.py` `BASH_TOOL`): `{"command": string}`, required. Only `command` is
read; other members are ignored (a `"timeout": 5` the model adds changes nothing).

## How a command runs (`environments/local.py`)

`LocalEnvironment.execute({"command", "tool_call_id"})`:

- `subprocess.Popen(command, shell=True, text=True, cwd=<config.cwd or os.getcwd()>, env=os.environ |
  config.env, encoding="utf-8", errors="replace", stdout=PIPE, stderr=STDOUT, start_new_session=True)`: a fresh
  `/bin/sh -c` per command (no state between commands, as the prompt says), stdout and stderr merged in arrival order.
- `config.env` from mini.yaml: `PAGER=cat`, `MANPAGER=cat`, `LESS=-R`, `PIP_PROGRESS_BAR=off`, `TQDM_DISABLE=1`.
- **Timeout 30 s** (`LocalEnvironmentConfig.timeout`; mini.yaml sets none, Harbor neither). On timeout the process
  group is killed (SIGKILL), the output so far is kept, and the result is `returncode -1`, `exception_info "An error
  occurred while executing the command: Command '<command>' timed out after 30 seconds"` (CPython's `TimeoutExpired`
  text, `<command>` in `repr`-like single quotes). The board's gaps of 20–30 s between calls are this cap.
- Any other exception (e.g. a `command` that isn't a string): `returncode -1`, `exception_info "An error occurred while
  executing the command: <exception text>"`, output `""`.
- Several calls in one reply run one after another; if one submits (below), the rest don't run.

## How the result is shown (`model.observation_template`, Jinja)

Under 10,000 characters of output (Python `len`, code points):

```text
{
  "returncode": 0,
  "output": "<output | tojson>"
}
```

with `, "exception_info": "<…>"` appended on the `output` line when there is one. At 10,000 or more:

```text
{
  "returncode": 0,
  "output_head": "<first 5,000 characters | tojson>",
  "output_tail": "<last 5,000 characters | tojson>",
  "elided_chars": <length − 10,000>,
  "warning": "Output too long."
}
```

Jinja's `tojson` is `htmlsafe_json_dumps`: JSON with `ensure_ascii`, so every non-ASCII character is `\uXXXX`
(surrogate pairs above U+FFFF), and `<`, `>`, `&`, `'` are `<`, `>`, `&`, `'`. The model sees e.g.
`"output": "file <a> & 'b' ü\n"`. The whole text is a valid JSON object (the rebuild's
submit check reads it back). The message is `{"content", "tool_call_id", "role": "tool"}`.

A call that never ran because an earlier one submitted gets `{"output": "", "returncode": -1, "exception_info":
"action was not executed"}` in the trajectory, but the run has ended, so it never reaches the model.

## The submit check (`_check_finished`)

After each command: if `output.lstrip().splitlines()[0].strip() == "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"` and
`returncode == 0`, the run ends (`Submitted`); the submission is the output's remaining lines. It looks at the output,
not the command: `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat x` submits too, and so would a file whose first
line is the marker.

## Errors the model sees instead of a result

None per call: a malformed call makes the whole reply a format error (`request-assembly.md` §4), answered with a user
message, not a tool result.
