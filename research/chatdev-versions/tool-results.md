# Tool results

## The tools

`tools-2.2.0.json`: the eleven as sent, in the order of the agents' `tooling` (`function` type, `uv_related:All`
expanded first, then the eight file tools as the workflow lists them). Their schemas come from the functions'
signatures and docstrings (`utils/function_catalog.py`). ChatDev checks no arguments: the model's arguments go to the
Python function as keywords (`func(**arguments)`, plus `_context` for the functions that take it), so the function's
own checks and Python's own `TypeError`s are the answer to bad arguments.

## What the model sees

`_execute_tool_batch`, per call in the reply's order:
- arguments: `json.loads` of the text when it is an object; `{}` for an empty text, a text that isn't JSON or isn't
  an object (the call still runs);
- a name the agent doesn't offer: `error: Tool '<name>' configuration not found.`;
- a result: `_stringify_tool_result` — a dict or list as `json.dumps(…, ensure_ascii=False)` (no indentation; the
  conversation's copy is indented but never sent), `str()` when json can't write it (`describe_available_files`
  returns `PosixPath`s, so its result is a Python repr), a string as is;
- an exception: `error: <str(exception)>` (e.g. `error: File not found: main.py`,
  `error: apply_text_edits() got an unexpected keyword argument 'edits'`).

Each goes back as a `function_call_output` item (`request-assembly.md`).

## The uv tools (functions/function_calling/uv_related.py)

`init_python_env` (`uv lock`; if it succeeded `uv venv [--python V]` and `uv init --bare --no-workspace`),
`install_python_packages` (`uv add [--upgrade] <packages>`, packages checked against a safe-character pattern, no
flags), `uv_run` (`uv run python -m <module>` or `uv run <script resolved under the workspace>`, plus `args`, `env`
overrides, `timeout_seconds`). Each command runs with `subprocess.run(capture_output, text, timeout)` (default 120 s,
`LIB_INSTALL_TIMEOUT`) in the workspace (`WareHouse/<name>_<time>/code_workspace`) and gives
`{command, stdout, stderr, returncode, step}` (`uv_run` adds `workspace_root`, `init_python_env` returns
`{workspace_root, steps}`). A time-out gives `returncode: null, timed_out, timeout, error: "uv command (<step>) timed
out after <t> seconds[. Last output: <240 characters>]"`; CPython keeps a timed-out command's output as bytes, so
that dict holds bytes and the model sees its `str()`.

## The loop limit

`_handle_tool_calls`: after 50 rounds of calls (`tool_loop_limit`, settable in a node's params; ChatDev_v1 doesn't),
a 51st reply with calls is the node's output as it is, its calls never run.
