# AIDE ML 0.2.2: what comes back from the environment

AIDE has no tools in the coding-agent sense. The one function, `submit_review`, is a structured-output device:
its call is the answer, and nothing is sent back for it. The environment's result is the **script's run**, which
reaches the model as text inside the next request that shows that node (its review, a debug of it, and, through
`analysis` and `metric`, the memory section).

## Interpreter.run (aide/interpreter.py)

- A child process (`multiprocessing.Process`, Linux's default `fork`) per run (`reset_session=True`), working directory = the workspace
  (`input/`, `working/`, `submission/`). The script is written to `runfile.py` and run with `exec(compile(code,
  "runfile.py", "exec"), globals)`; stdout and stderr go to a queue as chunks (one per `write`).
- On an exception: `exc_type` = the class name, `exc_info` = the exception's arguments/attributes as JSON-able
  values, `exc_stack` = `traceback.extract_tb` frames; the traceback text is printed to the output with every line
  that names a file containing `aide/` or `importlib` dropped and the workspace path removed (so the container's
  user and directories must not contain `aide/`: the image's user is `runner`, its directories `/out/...`).
- Timeout (`exec.timeout`, default 3600 s, the run's 300 s): the child gets `KeyboardInterrupt` (SIGINT); if it
  doesn't stop, it is killed; `exc_type = "TimeoutError"`.
- Then one more chunk: `Execution time: {naturaldelta(exec_time)} seconds (time limit is {naturaldelta(timeout)}).`
  or `TimeoutError: Execution exceeded the time limit of {naturaldelta(timeout)}`.
- No cap on what the script prints (the queue holds it all).

## Into the text

`Node.absorb_exec_result`: `_term_out` = the chunks; `term_out` = `trim_long_string("".join(_term_out))` (5,100 /
2,500: `tree-search.md`); `exec_time`, `exc_type`, `exc_info`, `exc_stack` kept (`exc_type` feeds the bug flag).
The text is put in a plain fence (`wrap_code(term_out, lang="")`) under "Execution output".

## In the rebuild

The world log holds the run as `Interpreter.run` returned it; `run.py` rebuilds the time line, the join, the trim and
the fence. The runner never executes model-written code: in `live` the sandbox is a stub that answers "Mouseion's
runner does not execute model-written code." (gap 5).
