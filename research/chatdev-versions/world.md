# The world

## What it is

ChatDev's own software-making flow on small local tasks (`runs/2026-12-10-chatdev-rec1/tasks.json`): a smoke
(Fibonacci printer) and ten tiny command-line programs in the style of ChatDev's examples ("Please help me design and
develop …"). The agents write files into the run's workspace (`WareHouse/<task>_<time>/code_workspace`) and run them
with uv. No Harbor and no grader: what ChatDev made is kept (the trial's `work/`), not scored.

## Where it is cut (the launcher, `mouseion_chatdev.py`)

The launcher runs ChatDev's own `run.py` (stdin: the task) on ChatDev_v1.yaml with the model written in, and logs
JSON lines to `/out/mouseion-world.jsonl`:
- `start`: task, prompt, model, the run's directory and workspace (resolved), date;
- `node`: every node's start and end (`GraphExecutor._execute_node`), with the thread: the order of a layer's
  threads, which the copy follows;
- `tool`: every function tool call (`ToolManager._execute_function_tool`): node, name, arguments, and the return value
  (`result` when JSON holds it exactly, else `result_type` and `result_str`) or the exception (`error_type`, `error`);
- `uv`: inside the uv tools, every `subprocess.run` raw (the module's `subprocess` swapped for a logging one):
  command, directory, time limit, environment overrides, stdout, stderr, return code, or the time-out (output as
  bytes in base64, as CPython keeps it);
- `end`: the exit or the error.

The copy ports the uv tools above the `uv` lines (their checks, commands and result dicts) and takes the file tools'
results from the `tool` lines (gap 3).

## The sandbox

Model-written code runs only on the gaming PC, in the trial's container (`runs/2026-12-10-chatdev-rec1/sandbox.sh`,
decision 34's pattern): an internal Docker network with no route out, a placeholder `API_KEY`, `BASE_URL` pointing at
the key forwarder (the only neighbour, which adds the proxy key and forwards to the recording proxy only), uv offline
(`UV_OFFLINE=1`, `UV_PYTHON_DOWNLOADS=never`: a package that isn't in the image can't be added, and uv says so at
once). `check-sandbox.sh` proves it before the first trial; each trial's folder is searched for the key afterwards.
