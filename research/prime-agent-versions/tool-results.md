# Prime Agent 0.10.5: tool results as the model reads them

There is one tool, `python_repl`; every result is what the Python kernel (CPython 3.11, `prime-agent-runtime`, IPython-
like cells) produced for the cell. Captured in runs `s1`, `s2`, `s3` unless marked [source: `pa-core/src/kernel/
manager/execution.rs`, `kernel/shared.rs`, `prime-agent-runtime/src/rlm/repl.py`, `bash.py`]. Result message:
`{"role":"tool","content":<text>,"tool_call_id":<id>}`.

## Against pi 1.5.2

Nothing carries over: pi's four tools have their own texts; here the texts are Python's. What does carry over is the
engine's side: `Tool x not found`, the validation wording, results in call order.

## Captured texts

| Call (`code`) | Result |
|---|---|
| `print('hi')\nx = 41` | `"hi\n"` |
| `x + 1` (state kept from the previous cell) | `"42"` (the last expression's `repr`, no newline) |
| `r = await bash('echo hi && ls')\nprint(r)` | `"BashResult(exit_code=0, output='hi\\na.txt\\nnotes.txt\\n', duration=0.0038995190407149494)\n"` — **a wall-clock duration in the text** |
| `open('out.txt','w').write('hello\\n')` | `"6"` |
| `1/0` | `"Traceback (most recent call last):\n\n  File \"<cell-4>\", line 1, in <module>\n    1/0\n     ~^~\n\nZeroDivisionError: division by zero\n"` — **the cell counter** (`<cell-4>`) counts the session's cells |
| `5` (argument `"code": 5`, coerced) | `"5"` |
| `print(1)` (from malformed JSON, repaired) | `"1\n"` |
| `print('x'*60000)` | the 60,001 chars, whole |
| `print('y'*120000)` | first 49,152 chars, `\n[... 54465 chars omitted ...]\n`, last 16,384 chars (65,567 total): the 65,536-char cap split ¾ head, ¼ tail |
| `import time; time.sleep(2); print('slept')` with `"timeout": 1` | `"slept\n"` (a 1 s timeout did not interrupt a 2 s sleep; why was not established; the description says default 60, max 180) |
| `{}` (no `code`) | `"Validation failed for tool \"python_repl\":\n  - root: Required property 'code' is missing\n\nReceived arguments:\n{}"` (pi's wording) |
| unknown tool `nosuchtool` | `"Tool nosuchtool not found"` |

## Caps and other rules [source]

- stdout, stderr and the result value are each capped at 65,536 Unicode scalars (`DEFAULT_MAX_OUTPUT_CHARS`); stdout
  and stderr keep head and tail with `[... N chars omitted ...]`; an over-long value is cut with `\n[... output
  truncated at 65536 chars ...]`. Background output: 64 KiB with its own notice.
- `bash()` inside the REPL: each call its own process; `await bash(cmd)` waits at most 1 s, then returns a snapshot
  (`running=True`, `exit_code=None`) and the command goes on; its completion arrives later as a `[bash-done]` user
  message (a harness message, `[<kind>…]` format) that wakes the agent — the run waits for live background commands
  before it exits (session-role layer of the prompt).
- Harness messages to the agent are user messages starting `[<kind>(: <qualifier>)( <address>)]\n` (digest,
  `bash-done`, subagent replies, notices).

## Host state in the texts

The texts depend on more than the call: durations (`BashResult(… duration=…)`), the cell counter, object reprs with
addresses, the kernel's state (variables persist), the order in which background commands finish, `[bash-done]`
timing. A rebuild's tool pack serves results from the recording; a live tool pack would be a real kernel.
