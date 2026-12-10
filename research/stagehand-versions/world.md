# Stagehand 4.5.0: the raw-output cut (decision 32)

**Where Stagehand's own code begins:** at the browser's CDP answers inside the extension's service worker
(`chrome.debugger.sendCommand`: `Accessibility.getFullAXTree`, `DOM.getDocument`, `DOM.describeNode`, `Runtime.*`), from
which `captureHybridSnapshot` (`understudy/a11y/snapshot/`, ~1,600 lines) builds the tree text, the xpath map and the
url map, and through which `performUnderstudyMethod` acts.

**What the run logs** (`runs/2026-12-10-stagehand-rec1/driver/run_task.mjs`, `world.jsonl`), level A:
- per model call, before the request: the hybrid snapshot as Stagehand's public `page.snapshot()` returns it (the
  same `captureHybridSnapshot`, default options: shadow roots pierced, iframes included, the options act, observe and
  extract use without a locator), taken inside the callback, so on the same page state as the extension's own
  snapshot; the page URL; the params the extension handed over;
- after it: the result returned to the extension (or the error);
- per script step: what Stagehand returned (act's success and actions, observe's actions, extract's data);
- the MiniWoB reward (`rewards.jsonl`, the page server).

**What the copy reads:** the tree (for the prompt), the xpath map (does the act's element resolve, so does step two
happen), the second tree of a two-step act (for the diff). On all 31 calls the logged tree is the tree in the
request (`tree-in-prompt`, checked for every call that shows a whole tree; step two shows the diff, which the copy
computes from the two logged trees and which then matched byte for byte).

**Not logged (level B):** the CDP answers themselves. They live in the service worker; logging them needs either a
patched copy of `service-worker.js` (a wrapper around `chrome.debugger.sendCommand` posting to the page server) or
running the snapshot code in the copy against replayed answers. Not done in this run ("For the user" in the run
README); the copy takes Stagehand's snapshot output as the world, as browser-use's replay takes the REPL's output.
