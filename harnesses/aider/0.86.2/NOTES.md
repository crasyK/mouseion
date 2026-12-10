# Aider 0.86.2

> **Licence and attribution.** This entry is derived from Aider 0.86.2 (Apache-2.0; © the Aider authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [Aider-AI/aider](https://github.com/Aider-AI/aider), tag `v0.86.2`, commit
`253f0368b873ba30d8ee26e463718f0c03614ddf`; PyPI wheel `aider_chat-0.86.2-py3-none-any.whl`, sha256
`64f6a0c66c9f4633ad9f479bca3e64ebcba02b9da03c6b604b74a44736b2416e` (the identity: Harbor installs from PyPI). Aider
pins every dependency exactly, so the wire's writers are fixed with it: **litellm 1.81.10, openai 2.20.0, httpx
0.28.1** (tiktoken 0.12.0, tree-sitter 0.25.2, grep-ast 0.9.0), Python 3.12. Apache-2.0, Copyright Paul Gauthier: the
texts in `harness.yaml`, `commit.yaml`, `summary.yaml` and the logic ported into `tools.py`, `wire.py` and `run.py`
keep that notice (Apache-2.0 §4: changes are the placeholders named in `checks/build_yaml.py` and the move from disk
to an in-memory copy of the files). Research: `../../../research/aider-versions/`.

**Scope:** what Harbor 0.27.0 runs, `aider --yes --chat-history-file=… --reasoning-effort high --model-settings-file=…
--model=openai/kit.glm-5.3-flash --message=<task>` in a git-snapshotted `/app`, with the recording wrapper's
`--no-analytics --no-check-model-accepts-settings` (the user's decisions: overnight doc item 17, plan-automation §4
decision 11). An unknown model, so the **`whole` edit format** (WholeFileCoder): no tools.

**Fausth:** engine 0.7.2's Python package (`../fausth/engines/py`, editable in Mouseion's venv); the files declare
`spec: harness/0.7.2`.

| File | What |
|---|---|
| `harness.yaml` | the system prompt; the `message` hook (user_prompt: file mentions and URLs in the task), the `chunks` hook (pre_request: Aider's whole rendering of every request, with all of its scripted texts in `with`), the `reply` hook (stop: Aider's handling of a reply, its texts, the reflection limit, and the two side harnesses); written by `checks/build_yaml.py` from Aider's prompt sources |
| `commit.yaml`, `summary.yaml` | the commit-message and chat-history-summary requests, launched by the `reply` hook's binding (§13.1) |
| `wire.py` | the bodies as litellm 1.81.10 writes them; Aider's stream parser and reply clean-up |
| `tools.py` | Aider's reply logic, ported: the whole-file listing parser, fence choice, file mentions, the URL pattern, the commit and summary texts |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run); `Chat` is Aider's chat state and the three hooks' bindings |
| `checks/` | `static_check.sh` (Aider's own code offline through the recorder), `capture.py`, `aider_jailed.py`, `kit_stub.py`, `scenarios/`, `build_yaml.py` |

```bash
cd mouseion
.venv/bin/python harnesses/aider/0.86.2/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/aider/0.86.2/run.py live --task "..." --base-url <url> --model openai/<id> [--effort high] --no-tools
# the static check (downloads the wheel's pinned dependencies into the scratch venv with uv; gcc for netjail):
harnesses/aider/0.86.2/checks/static_check.sh <aider_chat-0.86.2-py3-none-any.whl> <scratch dir>
```

## Status (2026-11-30)

- **Static check: ALL OK** (`checks/static_check.sh` on the published wheel, sha256 as above, unpatched; re-run
  after the last change):
  - the three harness files equal what `build_yaml.py` writes from Aider's `wholefile_prompts.py`, `base_prompts.py`
    and `prompts.py` (texts read with `ast`; the inline texts checked to occur in `base_coder.py`, `commands.py`,
    `repo.py`);
  - 17 scenarios of Aider's own `main()` with Harbor's argv, through a test instance of `proxy/recorder.py` in front
    of a scripted model, all replay **token-, byte- and wire-identical**: an empty repo (regex-log), the repo map +
    a file named in the task + a commit + a lint reflection + a file-mention reflection + a second commit (`first`),
    the chat-history summary on both sides of its race (`summary`, `summary-late`), with a split (`summary-split`)
    and answered after Aider's run ended (`summary-exit`: sent twice), a binary file named in a reply (`binary`),
    a malformed listing with two files in the chat, 500/503 retries (Aider's and the SDK's) and an empty commit answer
    (a second commit request), a 400 Aider gives up on, a reasoning-only reply (kept with Aider's open tag, sent back
    in the next request), reasoning under `reasoning` (never reaches Aider), a tool-call-only reply, `length`, the
    language line (`LANG=en_US.UTF-8`) with non-ASCII text, the ```` ```` ```` fence, a URL (Playwright install and
    scrape refused, the empty page header);
  - every network attempt in those runs is a refused DNS lookup of `pypi.org` (version check), `raw.githubusercontent.com`
    (LiteLLM's and Aider's price maps) or the task's URL host;
  - the container-locale system prompt equals `research/aider-versions/system-prompt-0.86.2.txt`;
  - a one-byte change in a recorded request and a recording cut before its last request are both caught.
- **Recording run 1 (2026-11-30, `runs/2026-11-27-aider-rec1/`): all 11 recordings (smoke + 10 tasks) replay
  token-, byte- and wire-identical** (`tools/verify.py --run aider`: 11 of 11). KIT's stream for Aider is as assumed
  (`reasoning_content` before content). The run showed two behaviours the scenarios had not, both now ported and
  covered by scenarios: the summary sent twice when its answer arrives after Aider's run ended (`summary-exit`, gap 6)
  and a file named in a reply that can't be read as text, dropped from the chat (`binary`, gap 4).

## How it maps to Fausth

- **No tools.** The model answers in text; Aider parses whole-file listings out of the reply after it arrives. A reply
  without calls reaches the `stop` hook `reply`, whose binding does what `Coder.send_message` does after a reply and
  answers `continue` with `wrap: false` (a reflection: a plain user message) or `allow` (the turn, and the
  `--message` run, ends). `limits.max_continues: 3` and the handler both hold Aider's 3 reflections.
- **Every request rendered anew.** Aider's messages are not a transcript: each request is the system message, a
  one-shot example (user, assistant listing, "I switched to a new code base…", "Ok."), the repo map and its canned
  reply, the finished history (with "I committed the changes with git hash … & commit msg: …" / "Ok." after each
  commit, or a summary), the files in the chat as they are on disk now and their canned reply, and the current turn
  with the reminder appended to its last user message. The `pre_request` hook `chunks` answers `replace_context`
  with `system` and a `messages` list (0.7.2) on every request: messages the engine's context already holds (the
  task, the replies, the reflections) are kept by index, the rest are new. All the scripted texts are in its `with`.
- **Host values:** `FINAL_REMINDERS` (the language line), `FENCE_OPEN`/`FENCE_CLOSE` (the fence, chosen anew for
  every request from the files' contents), filled in the hooks' `with` when they fire (0.7.2); the commit harness's
  `COMMIT_LANGUAGE` is filled at launch. Everything else the machine knows reaches the hooks through the bindings
  (below, gaps 3–6).
- **Side requests:** the commit message after every applied edit and the summary from Aider's summarizer thread are
  runs of `commit.yaml` and `summary.yaml` launched by the `reply` binding (§13.1, `harness_binding`), each one
  request, not streamed.
- **Reasoning:** logged on the assistant entry, never sent back (Aider cuts it out of the kept text). The entry's
  `text` is Aider's kept text (reasoning removed, stripped), which is what later requests show.
- **Argument text, call ids, engine texts:** not used (no tools).
- **Limits:** none in Aider; `max_continues: 3`, the rest default.

## Gaps: where Fausth and Aider part

| # | Gap | Where it stays | Status |
|---|---|---|---|
| 1 | **No tools; the reply's text is the action.** Edits are whole-file listings parsed after the reply (filename heuristics, the fence, `` `name` `` mentions, the single chat file as a default). | host (`tools.get_edits`, `Chat.apply_updates`), the `stop` hook `reply` | covered (15 scenarios) |
| 2 | **Every request rendered anew, with scripted assistant messages** (example conversation, canned replies, "Ok." after each commit note), the reminder appended to the last user message of that request only. | the file (`chunks`: `replace_context` `messages` + `system` on every request) | covered by 0.7.2; the log holds each request's list (SPEC-DIFF A1) |
| 3 | **The repo map** (tree-sitter tags of the tracked files, PageRank over the mentions, sized with tiktoken to 1,024 tokens, recomputed per request). | host value: replay takes it from the request it renders; live sends none | covered in replay only (SPEC-DIFF A3) |
| 4 | **The files in the chat**: their contents re-read every request, their order a Python `set`'s (it varies with the hash seed between runs); a file that can't be read as text (binary, missing) is dropped from the chat when the files are read (`get_abs_fnames_content`). | host: the copy keeps the files and applies the edits itself; contents of a file entering the chat, whether it can be read, and the order come from the recording | covered (edits checked: the next request shows the copy's own contents; `binary`) |
| 5 | **What the machine answers after a reply**: the repo files a reply names (the tracked files), whether a path is gitignored, the `git diff` and hash of a commit, the lint report (`compile`, flake8, tree-sitter), a URL's scraped page. | host values from the recording (`Replay`): the next request shows the reflection, the commit request the diff, a later request the hash; live: `git` in `--root`, no lint, no scraper | covered in replay; the copy builds every text around them |
| 6 | **The summarizer thread's race** (compaction.md §3): the worker copies the history before or after the commit note is appended; only "after" keeps the summary. Its start (over 1,024 tokens), its split point and whether it recurses are token counts (litellm's tiktoken). A second race when the summary ends the run: an answer arriving after Aider's main thread ended meets the interpreter's shutdown (litellm's `executor.submit` raises), so `summarize_all` asks its second model, the same one: an identical request, failing the same way. | host values from the recording: a summary request follows or not; which copy and which split its text shows; whether an identical summary request follows; live: a 4-characters-per-token stand-in, and "after the shutdown" | covered in replay (both sides of the race, a split, the answer after the exit checked) (SPEC-DIFF A4) |
| 7 | **Side requests triggered by the host's own action** (the commit after an edit; the summary after the move into the history), the conversation flattened into one text. | launched runs (§13.1) from the `reply` binding | covered (SPEC-DIFF A2) |
| 8 | **Reply clean-up on the wire:** reasoning folded into the text inside a private tag and cut out, the rest stripped; a reasoning-only reply keeps the open tag and its reasoning as text (sent back later); `reasoning` deltas never reach Aider (litellm 1.81.10); tool-call deltas ignored; `length` stops the stream at once and ends the turn without edits. | host (`wire.parse_stream`) | covered |
| 9 | **An endpoint error Aider gives up on** (not retryable, e.g. 400) ends the turn; the engine gets an empty reply (Fausth's `failure` would end the run as `infra_failure`). | host (`GaveUp`) | covered for tokens; the log shows an empty reply (SPEC-DIFF A5) |
| 10 | **Retries:** the OpenAI SDK's 2 inside Aider's own loop (0.25 s doubling to 32 s), identical bodies; side requests the same; an empty commit answer asks "the weak model, then the main one" (the same here): a second identical request. | host (`Replay.exchange`; `Chat.auto_commit`, `summarize_all`) | covered |
| 11 | **Wire details:** `{"messages","model","stream":true,"temperature":0,"reasoning_effort"}` (side requests without `stream`), compact JSON, UTF-8 as is, no tools. | host (`wire.body`) | covered; the order holds for litellm 1.81.10 (pinned by Aider) |
| 12 | **Not covered:** an edit to an absolute path (replay assumes the root `/app`, Harbor's); a file-mention reflection at the reflection limit (no later request shows it, so the copy would apply the reply's edits); a dirty commit (a chat file with uncommitted changes before an edit); a summary whose head is cut at 3,584 tokens; images. | — | a recording with one of these shows NOT IDENTICAL or AS FAR AS RECORDED at that request |

## For the user

1. **How much the replay takes from the recording.** Aider's requests carry machine output the runner doesn't
   compute: the repo map, file contents, git diffs and hashes, lint reports, scraped pages, the summarizer's race.
   The verdict therefore checks Aider's rendering and reply handling (prompt, history, edits, notes, reflections,
   commit and summary requests) around those values, not tree-sitter or git. Options: (a) as now (recommended);
   (b) port the repo map (tree-sitter 0.25.2, grep-ast, networkx, tiktoken in Mouseion's venv) so the replay
   computes it from the task folder, which would need the folder's files in the recording. I took (a).
2. **Run-to-run variation is expected:** the chat files' order (a Python set of paths) and which side of the summary
   race a commit lands on differ between runs of the same task; the replay reads both from the recording, so
   neither shows as a difference.
3. **LiteLLM 1.81.10 and what it does to the bytes** (decision 17 asked for it): the key order above (not
   mini-swe-agent's 1.111.0 order), `extra_body`'s `reasoning_effort` last, no `stream_options`; it hands Aider
   `reasoning_content` only (KIT's `reasoning`, if it ever sent that, would be lost, as the `reasoning-key` scenario
   shows). Its cost-map fetch at import (and Aider's own price-map fetch) succeed in a container with internet; a
   newer map that listed `kit.glm-5.3-flash` would give Aider a context window and change the repo-map budget, the
   summary threshold and the reminder rule. The wrapper's `install.txt` records the resolution; `home.tgz` keeps the
   cached price map.
4. **Live mode** renders no repo map, lints nothing and scrapes nothing (gaps 3, 5); it is never run.

## Fausth 0.7.2

Built on 0.7.2 from the start: `replace_context` `messages` with assistant items and `system` (gap 2), `${NAME}` in
hooks' `with` filled when they fire (the fence), `continue` with `wrap: false` (reflections).

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`;
its differences are the library's lines now, not Aider's own character-offset form), the verdict lines and report,
harness loading (`commit.yaml` and `summary.yaml` by `$include`, the runner's resolver gone) and hook decisions from
`lib/py/mouseion_lib/`; Aider's re-send rule (again only when the next recorded body is the same, else it gives up)
stays its own. Each request Aider sent again (main, commit and summary) is an `attempt` entry. Not moved: A1/A6
(`transient`): the `chunks` hook renders the whole request every time (`replace_context`), so nothing outlives a
request that `transient` would take out; the form would change the log, not a token. Runner 1,436 → 1,343 lines
(`run.py`, `wire.py`, `tools.py`). Static check ALL OK; verify 11 of 11.

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`, `cli.model_id`), the host's
fixed part (`host.Host`, for the replay, the live run and the launched commit and summary runs), the replay's end
(`replay.finish`) and the live post (`live.post`, Aider's doubling wait from 0.25 s to 32 s as a `live.Retry`) from
`lib/py/mouseion_lib/`.

0.7.4: no form moves. Aider's summary (ChatSummary) isn't a compaction of the engine's context: it summarises Aider's
own `done_messages`, which the `chunks` binding renders into every request, in a thread started from the `stop` hook
whose result lands on one side of a race; its trigger (`too_big`, litellm's token counter against
max_chat_history_tokens) and its split (the tail within half the budget, back to an assistant message) count Aider's
messages, not the conversation's, and in replay the trigger is read from the recording (a summary request follows).
So neither `when: {count: tokens}` nor `cut` has the messages they would need to count.
