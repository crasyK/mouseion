# browser-use 1.0.12: the raw-output cut (decision 32)

Decision 32: a replay reads the world's *raw* answers and rebuilds the model text from them with the harness's own
formatting, so the copy owns every byte the harness adds. For browser-use the question is where "raw" is: the page
reaches the model through three layers.

```
Chromium ──CDP──▶ browser-harness daemon ──IPC (Unix socket, JSON)──▶ REPL worker: helpers + the model's code
   ──cell file + exception──▶ worker: clip, traceback filter ──▶ parent Repl.call: timeout, reattach, redaction
   ──▶ loop.python: "Error:", the no-vision note, the list ──▶ Pydantic AI: tool message JSON
```

## Level A (this pass): the cell's raw output

The cut sits at the worker's raw products: the cell's whole captured output (the file the pump wrote), the raw
traceback lines before the `INSTALLED` filter, the worker's one-line errors, the `eval` value, the images, timeout and
worker exit, the reattach outcome. Everything after that is browser-use's formatting and is rebuilt by the copy
(`tools.clip`, `tools.error_of`, `tools.python_text`, the delivery checks): 12,000-character clip and its pointer, the
filter with the image's install prefixes (from the world header), `"\nError: "`, the restart texts, the no-vision
note, `"(no output)"`, the JSON list. The run wrapper logs it (`runs/2026-12-10-browser-use-rec1/run_task.py`,
`world.jsonl`; checked offline: the eight scenarios replay identically from the tap's log).

What the model's code does with the page (which helpers, which JS) is the model's, not the harness's: in mode
`default` **browser-use has no page serializer**. The system prompt lists the helpers; the model writes its own
`page_info()`, `js(…)`, `cdp('Accessibility.getFullAXTree')` and prints what it wants. So Level A is the whole
harness-owned cut for the recorded mode.

## Level B (logged now, replayed later if wanted): the IPC answers

Below the cell: every request the worker sends to the browser-harness daemon and its answer
(`browser_harness.helpers._send`; the worker tap `worker_site/sitecustomize.py` → `tap/ipc.jsonl`, each with the cell
number; strings over 4 KiB, i.e. screenshots, as sha256 + length). Replaying at this level means re-running the
model's code against recorded page answers, which executes model-written code: never on the homeserver (Mouseion's
rule), only in a sandbox like the recording container. It would prove the cell output generation (helpers'
formatting, `print` of dicts) and give a check that the recorded world is self-consistent; it is not needed for
token identity. Proposal: keep logging it in every recording (cheap), decide on a replay later (the user's call).

## The serializer: `ultrafast` mode's page state (`ax.py`, not in the recorded mode)

With `Agent(mode='ultrafast')` (the default for Browser Use gateway aliases) the worker gets `bu` helpers
(`AxHelpers`): `bu.state()` prints the page as one list in page order, and after a cell whose `bu` actions reached
the page the worker prints `bu.state()` itself. This is a harness-owned serializer. Its CDP calls, in order, for one
`state()`:

1. **settle** (`settle(cap_ms=3000, since=…)`): `_track_network()` (a `drain_events` pump, then the `session` meta
   request: the attached session's id; the daemon has Network enabled on it), then a loop: `Runtime.evaluate(PROBE_JS)` (ready state, DOM idleness, URL, title, file inputs),
   `drain_events` (the meta IPC that returns buffered CDP events: `Network.requestWillBeSent`, `loadingFinished`,
   …), sleeps; ends on quiet, error or cap. **Clock-driven**: how many probes run depends on timing.
2. in parallel (a thread pool):
   - `Accessibility.getFullAXTree` (main frame), `Page.getFrameTree`, then `Accessibility.getFullAXTree(frameId=…)`
     for each child frame (failures → empty); retried up to 20 times on context loss;
   - `Runtime.evaluate` of the info function (only without a probe result) and of `VISIBLE_JS` (the visible text);
   - for file inputs (only when the probe says there are any): `DOM.getDocument(depth=0)`,
     `DOM.querySelectorAll('input[type=file]')`, `DOM.describeNode` per node.
3. the **formatter** in Python (`state()` from line 512, `_change`, the helpers `norm`, `fold`, `clip`, `quote`,
   `well_formed`, `val`, `prop`): walks the AX nodes, numbers interactive ones by `backendDOMNodeId`, adds the
   visible text, diffs against the previous state, fits everything into `max` characters.

Actions (`bu.click(id)`, `bu.type(id, …)`) add `DOM.scrollIntoViewIfNeeded`, the node's point from page JS (`DOM.resolveNode`, `Runtime.callFunctionOn`,
`Runtime.releaseObject`), `DOM.getNodeForLocation` and `Accessibility.getPartialAXTree` (is the point covered?), `Input.dispatchMouseEvent`, `Input.dispatchKeyEvent`, `Input.insertText`, `DOM.focus`.

**Port size:** the formatter and its helpers are about 330 of `ax.py`'s 869 lines (the settle loop, the CDP plumbing
and the event watcher stay world: their answers are logged at Level B). About a day for a Python port proven against
`ax.py` on logged AX trees, as the other entries' world checks (`world_check.py`). **Split proposal:** this pass
records mode `default` with Level A (no serializer needed); an `ultrafast` entry, if the user wants one, is a second
pass: the port of the formatter fed by Level B's logged answers (`Accessibility.getFullAXTree`, `Page.getFrameTree`,
the two `Runtime.evaluate` results, the file-input nodes), with the settle loop's probes read from the log.
