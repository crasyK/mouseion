# AIDE ML 0.2.2: the tree search (the pattern this entry is for)

Source: `aide/agent.py` (339 lines), `aide/journal.py`, `aide/run.py`, `aide/interpreter.py`, `aide/utils/` at tag
`v0.2.2`. The rebuild's ports: `harnesses/aide/0.2.2/tree.py` (stdlib) and `world.py` (needs AIDE's libraries),
checked against AIDE's own functions by `checks/world_check.py`.

## No conversation: one request per node, built from the tree

AIDE keeps a **journal** (a list of `Node`s, each with `plan`, `code`, `term_out`, `analysis`, `metric`, `is_buggy`,
`parent`, `children`, `step`). There is no message history. Every request is **one system message** made afresh
from the journal and the chosen node (`user_message=None`, so `opt_messages_to_list` gives
`[{"role": "system", "content": …}]`). The text is a dict of sections compiled by `compile_prompt_to_md`:

- a string becomes `strip() + "\n"`, a list becomes `- item` lines plus `"\n\n"`, a dict becomes `#`-headers one
  level deeper (`# Name\n` then the value at depth+1), the parts joined with `"\n"`;
- `wrap_code(code, lang="python")` is `` ```python\n{code}\n``` `` (`lang=""` for output).

One **step** (`Agent.step`, `agent.steps` of them, default 20; the run's 8) is:

1. at the first step only: `update_data_preview()` (`data_preview.generate(workspace)`, kept for the whole run);
2. `parent = search_policy()`;
3. the operator: `parent is None` → **draft**; `parent.is_buggy` → **debug**; else → **improve**;
4. `plan_and_code_query(prompt)`: 1–3 code requests (below), giving a new node (parent set, so the parent's
   `children` gains it);
5. the sandbox runs `node.code` (`Interpreter.run(code, reset_session=True)`);
6. `parse_exec_result`: the **review** request (forced function call), which sets `analysis`, `metric`, `is_buggy`;
7. `journal.append(node)`; then `run.py` saves `journal.json`, `best_solution.py` (calls `get_best_node()` twice) and
   the tree plot.

So a step sends 2–4 requests: 1–3 code requests, then one review.

## The four requests (`system-prompt-0.2.2-*.txt` are AIDE's own bytes from the `main` scenario)

| Operator | Sections, in order | Model / temperature |
|---|---|---|
| draft (`_draft`) | Introduction ("…come up with an excellent and creative plan…"); Task description; **Memory**; Instructions = {Response format, Solution sketch guideline (6 items, one about the memory), Implementation guideline (with `timeout`, k-fold, `./submission/submission.csv`, `./input`, `./working`), **Installed Packages** (shuffled list)}; Data Overview (when `agent.data_preview`) | `agent.code.model`, `agent.code.temp` |
| improve (`_improve`) | Introduction ("…improve upon an existing solution…"); Task description; **Memory**; Instructions = {Response format, Solution improvement sketch guideline, Implementation guideline}; "Previous solution" = {Code: the parent's code} | same |
| debug (`_debug`) | Introduction ("…Your previous solution had a bug…"); Task description; Previous (buggy) implementation (parent's code); Execution output (parent's `term_out`); Instructions = {Response format, Bugfix improvement sketch guideline, Implementation guideline}; Data Overview | same |
| review (`parse_exec_result`) | Introduction ("…evaluate the output of the code execution…"); Task description; Implementation (the new node's code); Execution output (its `term_out`) | `agent.feedback.model`, `agent.feedback.temp`; `tools: [submit_review]`, `tool_choice` naming it |

Values in the texts (the rebuild's host values):

| Value | From | Notes |
|---|---|---|
| Task description | `run.py`: `{"Task goal": goal, "Task evaluation": eval}` (keys left out when None) compiled; or the `desc_file` text | fixed for the run; `TASK` |
| Memory | `journal.generate_summary()`: for each **good** node in journal order, `Design: {plan}\nResults: {analysis}\nValidation Metric: {metric.value}\n`, joined by `\n-------------------------------\n` | unbounded, grows every good step; debug has none; `MEMORY` |
| Installed Packages | the 13 names (numpy, pandas, scikit-learn, statsmodels, xgboost, lightGBM, torch, torchvision, torch-geometric, bayesian-optimization, timm, …) `random.shuffle`d, each as `` `name` ``, joined `, ` | draft only; **one shuffle per draft request built** (the property is read each time); `PACKAGES` |
| Timeout | `humanize.naturaldelta(cfg.exec.timeout)` ("5 minutes" for 300 s, "an hour" for 3600 s) | `TIMEOUT` |
| Data Overview | the preview, below | `DATA_PREVIEW` |
| parent code / output | the chosen node's `code`, `term_out` | `PARENT_CODE`, `PARENT_OUTPUT` |
| node code / output | the node just executed | `NODE_CODE`, `NODE_OUTPUT` (review) |

Settings that change the texts' fixed parts (`k_fold_validation` 5, `expose_prediction` False, `data_preview` True)
are frozen into `node.yaml`; the runner refuses a world log with other values.

## The node choice (`Agent.search_policy`)

```
if len(journal.draft_nodes) < num_drafts (5):          -> draft
if random.random() < debug_prob (0.5):
    d = [n for n in journal.buggy_nodes if n.is_leaf and n.debug_depth <= max_debug_depth (3)]
    if d: -> random.choice(d)                           (debug)
if not journal.good_nodes:                              -> draft
-> journal.get_best_node()                              (improve; the best good node)
```

- `draft_nodes`: nodes with no parent; `buggy_nodes` / `good_nodes`: by `is_buggy`; `is_leaf`: no children;
  `debug_depth`: 0 unless the stage is debug, then the parent's + 1 (counts consecutive debug steps).
- `get_best_node(only_good=True)`: `max(good_nodes, key=lambda n: n.metric)`: the **first** maximum in journal
  order, compared with `MetricValue.__gt__`, which `assert`s that both nodes' `maximize` agree (a review that flips
  `lower_is_better` between two good nodes crashes the run with `AssertionError`, at the next `get_best_node`).
  `MetricValue` compares values with `>` (a tie keeps the earlier node; `WorstMetricValue` only for buggy nodes).
- With `num_drafts` 5 and 8 steps, the first five steps are drafts (unless a draft step crashes); steps 6–8 debug or
  improve. In a 20-step run the draws matter more.
- Note: `random.random()` is drawn **only when the draft quota is met**; `random.choice` only when the coin fell
  below `debug_prob` and a candidate exists.

## Randomness, and how the copy reproduces it

AIDE never seeds `random`. Draws from the global generator, in order within a step:

1. `coolname.generate_slug(3)` (the experiment name, before step 1; not in any request);
2. `search_policy`: `random.random()`, then perhaps `random.choice`;
3. the draft's `random.shuffle` of the package list (once per draft request; up to 3 per draft step);
4. backoff's full jitter (`random.uniform`) on a retried request.

Nothing else in a request is random (no timestamps, no ids, no workspace path: paths in tracebacks are replaced).
The copy can't replay the draws from the bytes alone (a shuffle is visible, a coin isn't), so the run's launcher
(`runs/2026-12-10-aide-rec1/mouseion_aide.py`) logs `random.getstate()` before every `Agent.step`. The copy restores
that state (`tree.rng_from`) into its own `random.Random` and makes the same draws in the same order, so its policy
and shuffles are AIDE's. The state includes any jitter draws of the previous step, so a retried request doesn't
desynchronise the next step. A one-byte change in a logged state is caught (`checks/first_check.py`).

## Code replies: `plan_and_code_query`

Up to `retries=3` requests **with the same text** (the draft text is rebuilt only once, so its shuffle is fixed for
the tries). Each reply's `message.content`:

- `extract_code`: every `` ```(python)?\n*(.*?)\n*``` `` block (re.DOTALL), else the fallback `` ```(.*?)``` ``-less
  form (an unclosed fence), each kept only if `compile()` accepts it **under the running Python** (3.10 in the run),
  each formatted with **black 24.3.0** (`format_str`, default mode; on a black error the block is kept as is), joined
  with `"\n\n"`, then formatted again;
- `extract_text_up_to_code`: the text before the first `` ``` `` (stripped), `""` without one;
- both non-empty → `(plan, code)`; else the next try. After 3 failures: `plan = ""`, `code` = the **whole reply
  text** (which then runs and fails in the sandbox).

A `None` content (a tool-call-only or empty reply) raises in `extract_code` (`TypeError`), killing the process.

## The review reply and the bug flag

`backend_openai.query` with `func_spec`: if `message.tool_calls` is non-empty, **the first call** is read; if its name
is `submit_review` the output is `json.loads(arguments)` (a `JSONDecodeError` kills the run), else (and with no calls)
the output is `message.content`. Then `parse_exec_result`:

- `response["metric"]`: a `KeyError` kills the run when a key is missing; a **string output** (text instead of a call)
  raises `TypeError` (string indices). Nothing checks the arguments against the schema.
- `if not isinstance(response["metric"], float): metric = None`: an **integer** metric (`1` or `0`), a string or null
  all count as no metric.
- `node.analysis = response["summary"]`;
  `node.is_buggy = response["is_bug"] or node.exc_type is not None or response["metric"] is None` (Python truth: a
  non-empty string `is_bug` is true);
- buggy → `WorstMetricValue()`; else `MetricValue(metric, maximize=not response["lower_is_better"])`.

So "bug" is the model's verdict OR an exception in the script OR no float metric. Only the summary and the metric
reach later requests (through the memory); the bug flag steers the policy.

## Where the world is cut (what replay takes as given)

The environment is the sandbox. The cut is **`Interpreter.run`'s return value** (an `ExecutionResult`: `term_out`
chunks, `exec_time`, `exc_type`, `exc_info`, `exc_stack`), as `mouseion_aide.py` logs it:

- inside the cut (taken from the log): the script's stdout/stderr as captured chunk by chunk; the traceback, already
  filtered by AIDE (`exc_stack` lines whose file contains `aide/` or `importlib` dropped, the workspace path replaced,
  `KeyboardInterrupt` turned into `TimeoutError`); `exec_time`;
- the last chunk, appended by `Interpreter.run` itself (`interpreter.py` lines 303–309), so logged with the others:
  `Execution time: {naturaldelta(exec_time)} seconds (time limit is {naturaldelta(timeout)}).` or, on a timeout,
  `TimeoutError: Execution exceeded the time limit of {naturaldelta(timeout)}`. The copy recomputes it from
  `exec_time` and the timeout (`tree.time_line`) and reports a problem where it differs from the logged one;
- outside the cut (the copy does it): `Node.term_out` = `trim_long_string("".join(chunks))`: over 5,100 characters, the first 2,500 + `\n ... [{n} characters truncated]
  ... \n` + the last 2,500; the review and debug texts' fences;
- the code that runs is the code the copy extracted; the copy checks it equals the logged code.

`naturaldelta` truncates (`int()`): 0.9 s → "a moment", 1–44 s → "N seconds" (hence "Execution time: 5 seconds
seconds"), 45–89 s → "a minute", and so on (checked on 2,021 values).

## The data preview

`data_preview.generate(workspace/input)`: a tree of the files (`file_tree`: up to 8 entries per directory, 4 when it holds over 30), then per file: CSV
(pandas `read_csv`: shape, per-column dtype, unique values or ranges, ≤ 15 columns in detail), JSON (genson schema),
`.txt`/`.md` (the text if under 30 lines). If the result is over 6,000 characters it is made again in the **simple** form
(column names only). It depends on pandas 2.1.4's formatting and the file order, so the copy rebuilds it only in
AIDE's own Python with the task's data (`world.py preview`), checking the files against the launcher's manifest;
otherwise it takes it from the first recorded request that shows it (`run.py --data`, `--aide-python`).

## What the copy needs from the world log (`mouseion-world.jsonl`)

Per run: the task description and AIDE's parsed config (first step); the input files' manifest; per step the
`random` state; per execution the code, the chunks, `exec_time`, `exc_type`, `exc_info`/`exc_stack`, the timeout;
an `end` entry (or none, when the process died). Everything else the copy computes: the policy, the operators, the
texts, the trims, the memory, extraction, the review's effect on the tree, when the run ends.
