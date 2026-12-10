# browser-use 1.0.12: tool results

Three tools (`tools-1.0.12.json`). Pydantic AI runs a reply's calls in emission order; the result of each goes back as
one `tool` message (`request-assembly.md`). The texts below are browser-use's (`agent/loop.py`, `repl/session.py`,
`repl/worker.py`) and Pydantic AI 2.66.0's (`_tool_execution.py`), quoted from source.

## `python(code)`: one REPL cell, action as code

The model's code runs in a persistent worker process (`python -P -m browser_use.repl.worker`, cwd the workspace, an
allowlisted environment without anything named like a credential), compiled with top-level await, the last
expression printed. browser-harness's helpers are pre-imported; they talk to the browser-harness daemon, which holds
the CDP connection. Nothing of the page reaches the model unless the cell prints it (in mode `default`): **the model
writes its own page reads** (`page_info()`, `js(...)`, `cdp('Accessibility.getFullAXTree')`, …).

The worker, per cell:
1. Stdout and stderr (subprocesses included) go through a redacting pump into `.browser-use/cells/NNNN.txt`.
2. An exception: `_error(e)` = `traceback.format_exception(e)` with the first line kept and every later line that
   starts with an installed path (`'File "' + stdlib/platstdlib/purelib/platlib`, and browser_use's own directory)
   dropped, joined and stripped. `BrowserConnectionLost`: one line `Name: message`. `SystemExit`,
   `KeyboardInterrupt`: `"<Name> ignored; the REPL keeps running."`.
3. The file read back, at most 12,001 characters, then `clip`: over 12,000 → the first 12,000 +
   `"\n[Truncated. Full captured output: <path>]"`.

The parent (`Repl._call`, `Repl.call`): a timeout (`min(cell_timeout_s 120 + grace, time left)`) or a dead worker
gives the cell file's head (clipped) and `"<Cell timed out after Ns | REPL worker exited>. The REPL restarted: Python
variables are lost; files, checkpoints and browser state survive. Actions may already have happened; inspect before
retrying."`; a lost browser connection adds a reattach note (`"\n[The browser was stopped and a new one started: …]"`,
`"\n[browser-use started the daemon again on the same browser: retry; check the page state first.]"` or
`"\n[<error>. Finish with what you have.]"`, after which the next turn is delivery-only); with domain restrictions,
`after_cell` notices go first; everything redacted with the run's secrets.

`loop.python` makes the return: `text = output`; with an error `f"{text}\nError: {error}".strip()`; screenshots the
cell took with `use_vision=False` → `f"{text}\n(screenshot not shown: use_vision=False; read the page as text)"`
stripped; else `[text or "(no output)"]`. A list return, so the tool message is the JSON list
`["…"]` (`pydantic_core.to_json`, raw UTF-8). With vision on, images would follow as `BinaryContent` (not recorded).

On the delivery-only turn `python` isn't run: `"Not run: this is the delivery-only turn. Call finish or
finish_from_repl now with what you have."` (a plain string). With the time budget spent before a cell: `"Not run: the
time budget is spent. The next turn is delivery-only: finish or finish_from_repl with what you have."`.

## `finish_from_repl(expression, success?)` and `finish(result, success?)`: the output tools

`finish_from_repl` evaluates `expression` in the REPL (`eval`, the cell's own error text on failure: `"Expression
failed: <last 2000 characters of the error>"` as a retry), turns a JSON-literal string back into text
(`_unquoted`), validates it against the output type (str here). `finish` takes the result inline. Both then:

- **split delivery**: another call after this one in the same reply, or an earlier output call → `"Not delivered:
  <names> came in the same response as this <tool>, so it was not the final answer. Deliver once, …"` (a retry);
- **check_delivery** once per run: a placeholder (`'...'`, `''`, nothing alphanumeric) → `"The result '…' is a
  placeholder, not the answer."`; markdown links or backticked file names that don't exist in the workspace or
  `downloads/` → `"These linked files do not exist in the workspace: …."`; both + `" Deliver the actual result:
  finish_from_repl with the existing records, or finish with the full answer inline. Do not repeat browser
  actions."` (a `ModelRetry`). Not on the run's last request.
- accepted: `"Final result processed."`.

## Pydantic AI's end strategy ('graceful')

In one reply, after an output tool wins, later output tools get `"Output tool not used - a final result was already
processed."` and later function tools `"Tool not executed - a final result was already processed."`. If a function
tool asked for a retry earlier in the same reply, a valid output call is not taken: `"Output not used as the final
result - addressing tool retries from this round first."`.

Errors as the model sees them: a `ModelRetry` → `{"error": "<message>"}`; argument validation → `{"error": [<the
pydantic error list: type, loc, msg, input>]}`; an unknown tool → `"Unknown tool name: 'x'. Available tools:
'finish', 'finish_from_repl', 'python'"`; arguments that are not JSON → the serde message (Pydantic's `json_invalid`).
Each tool allows `TOOL_RETRIES` retries; past that the run ends with an error.

## A text reply

`<tool_call>` markup written as text isn't run: Pydantic AI's retry prompt carries `"Your previous response failed
the application's validation (this is automated feedback, not a message from the user):\n<retry_feedback>\n<note>\n</retry_feedback>"`
with the note `"That reply wrote a tool call as text; it was not run. " + DELIVERY_REPAIR + "\n\nYour reply, not
delivered yet:\n" + text`; the run turns finalizing. A placeholder text gets `DELIVERY_REPAIR` once. Other text ends
the run, delivered as the result.
