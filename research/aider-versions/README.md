# Aider 0.86.2: the model-facing layer

Research for Mouseion's round 4, part 2 (brief `docs/briefs/new-entry.md`, Phase 1 only), done 2026-11-26 from
source. Scope: what Aider sends to the model endpoint (and anywhere else) in a headless single-task run as Harbor
0.27.0 starts it: `aider --yes --chat-history-file=… --model-settings-file=… --model=openai/<m> --message=<task>`,
Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. Nothing was committed; no model was called; no command
chosen by a model ran (the driver's replies were scripted by me and only edited files in a scratch repo).

## Version (for the user to confirm or move)

Aider is not on the Harness Leaderboard, so the plan fixes the version when the round starts (`plan-automation.md`
§5). **Pinned: 0.86.2**, the latest release on 2026-11-26 and the one Harbor's install gets.

| What | Value |
|---|---|
| Latest GitHub *release* | `v0.86.0` (2025-08-09); 0.86.1 and 0.86.2 were tagged and published to PyPI without a GitHub release (the survey's "0.86.0 on GitHub" is the release list, not the tags) |
| Tag | `v0.86.2` → commit `253f0368b873ba30d8ee26e463718f0c03614ddf` ("version bump to 0.86.2", 2026-02-11 16:42 −0800) |
| Wheel | `aider_chat-0.86.2-py3-none-any.whl`, sha256 `64f6a0c66c9f4633ad9f479bca3e64ebcba02b9da03c6b604b74a44736b2416e`, uploaded 2026-02-12 00:42 UTC |
| sdist | `aider_chat-0.86.2.tar.gz`, sha256 `f38a9d322f5609f0c13af82d50c6a11170185b3fdf26956e4a7e89ba19819159` |
| Wheel vs tag | `aider/` at the tag equals the wheel's `aider/` except the website content (not packaged) and the generated `_version.py` |
| Later activity | tag `v0.86.3.dev` (`7a1bd15f…`) exists; last push to `main` 2026-05-22; no later release. Dormant. |
| 0.86.1 → 0.86.2 | model settings for Claude 4.5/4.6, Gemini 3, GPT-5.1/5.2, DeepSeek Reasoner, Fortran/Haskell/Julia/Zig repo-map tags, litellm and openai pins raised (`HISTORY.md`). Nothing that changes the bytes for an unknown `openai/` model except the dependency pins. |

**Harbor installs the newest release, not a pinned one:** `curl -LsSf https://aider.chat/install.sh | sh` runs uv 0.5.9
(the installer's own pin) and then `uv tool install --force --python python3.12 --with pip aider-chat@latest`
(`harbor.md` §1). Today that is 0.86.2; a new release would change it under us. The recording wrapper should pin it
(`harbor.md` §5).

## LiteLLM and the OpenAI SDK: pinned by Aider itself

Unlike mini-swe-agent, **Aider pins every dependency exactly** (its wheel carries 301 `Requires-Dist` lines with
`==`): `litellm==1.81.10`, `openai==2.20.0`, `httpx==0.28.1`, `tiktoken==0.12.0`, `tokenizers==0.22.2`,
`tree-sitter==0.25.2`, `grep-ast==0.9.0`, `networkx==3.4.2`, `posthog==7.8.6`. A uv install of `aider-chat==0.86.2`
resolves to exactly these (checked: `uv pip install aider-chat==0.86.2 pip` on Python 3.12.13; only `pip` itself,
added by the installer's `--with pip`, floats). So the LiteLLM key-order change between 1.103.5 and 1.111.0 that
mini-swe-agent's research found does not reach Aider: its bodies are written by **litellm 1.81.10 + openai 2.20.0**,
with this key order (`request-assembly.md` §2):

```text
main request:    {"messages","model","stream","temperature"[,"reasoning_effort"]}
commit/summary:  {"messages","model","temperature"[,"reasoning_effort"]}
```

Compact JSON (separators `,` `:`), UTF-8, non-ASCII unescaped (checked: `json.dumps(body, separators=(",", ":"),
ensure_ascii=False)` reproduces every captured body byte for byte). LiteLLM still matters in two places: it fetches
its cost map from GitHub at import (`side-calls.md` §3), and its `token_counter` (tiktoken) sizes the repo map and
decides when the chat-history summary fires (`compaction.md`).

## License

Apache-2.0 (`LICENSE.txt` at the tag; GitHub's licence API says the same; the wheel's metadata has no licence field).
Copying or quoting Aider's prompts, templates or logic into Mouseion requires keeping the Apache-2.0 licence text and
a notice of changes (Apache-2.0 §4); Aider ships no `NOTICE` file. Its copyright line is the author's (Paul
Gauthier). LiteLLM is MIT (Copyright (c) 2023 Berri AI); Harbor is Apache-2.0; the uv installer script is MIT/Apache-2.0
(Astral).

## Files

| File | What |
|---|---|
| `harbor.md` | how Harbor 0.27.0 installs and starts Aider (captured), environment, what Mouseion's wrapper must change |
| `prompt-assembly.md`, `system-prompt-0.86.2.txt` | the request as Aider renders it every time: system message, example conversation, repo map, files, history, the reminder appended to the user's text; every host value |
| `tools-0.86.2.json` | `[]`: Aider sends no tools in its `whole` format (`request-assembly.md` §1) |
| `request-assembly.md`, `example-request-0.86.2.json` | body keys and order, streaming, temperature, effort, how replies (and reasoning) are kept, retries |
| `tool-results.md` | there are no tool results; what comes back to the model instead: edit outcomes, commit notes, lint errors, malformed-edit errors, added files, scraped URLs |
| `side-calls.md` | commit-message requests, chat-history summaries, the version check, two cost-map fetches, analytics, browser offers, the Playwright install a URL triggers |
| `compaction.md` | `ChatSummary`: when it fires, its prompt, and why its result is usually thrown away in a `--message` run |
| `memory.md` | none between trials; what Aider writes to `$HOME/.aider` and into the task's repo |
| `drivers/` | the offline drivers and their scenarios (below) |

## Drivers (offline)

`drivers/aider_drive.py` runs **Aider's own `aider.main.main()`** in-process with Harbor's exact argv (captured from
Harbor's adapter, `harbor.md` §3) in a fresh scratch `HOME` and a scratch git repo snapshotted the way Harbor does
it. `drivers/netstub.py` refuses every DNS lookup and socket `connect` made from Python and replaces httpx's
transports: a request to the model host is recorded (method, URL, headers with the key redacted, raw body) and
answered from the scenario (a KIT-like SSE stream with `reasoning_content` deltas, or a JSON answer); any other
request is logged and refused. Every run was also under `strace -f -e trace=connect -e inject=connect:error=ENETUNREACH`
(no connect from native code was seen apart from refused ones), with `python -I` from outside the downloads, in a
uv venv holding exactly Aider's pinned resolution. Scenarios (`drivers/scenarios/`):

| Scenario | What it exercises | Requests (kinds) |
|---|---|---|
| `regexlog` | Terminal-Bench regex-log in an empty repo, `LANG=C.UTF-8`, effort forced; the source of `example-request` and `system-prompt` | main, commit |
| `first` | a 3-file repo: repo map, a file mentioned in the task, an edit with a syntax error → commit, lint reflection, a reply that names a repo file → file-added reflection, the fixed edit → commit | main, commit, main, main, commit |
| `summary` | a long task: the chat-history summary fires after each commit (and is discarded) | main, commit, summary, main, commit, summary |
| `effort-harbor` / `effort-forced` | Harbor's `--reasoning-effort high` (dropped) vs with `--no-check-model-accepts-settings` (sent) | main |
| `lang-c`, run with `env -i LANG=C.UTF-8` and with no `LANG` | the language line in a container locale | main |
| `url` | a URL in the task (Playwright install stubbed to "refused") | main |
| `malformed` | a bare fence with one file in the chat (applied to that file) | main, commit, main |
| `retry` | four HTTP 500s then success: 5 identical bodies | main ×5 |
| (`abspath-error`, kept as output only) | a file listing with an absolute path outside the repo: the exception text becomes the next user message | main, main |

`drivers/harbor_capture.py` builds Harbor's `Aider` adapter through `AgentFactory.create_agent_from_config` and runs
`install` and `run` against a stand-in environment that records each `exec` and runs nothing.

## Findings in one paragraph

Aider is **not a tool-calling harness**. With an unknown model (`openai/kit.glm-5.3-flash` has no entry in Aider's
model settings) it uses the **`whole` edit format**: the model must answer with complete file listings (`path` line,
fence, whole content, fence) and Aider writes them to disk after the reply. No `tools` key is ever sent. Every
request is **rebuilt from scratch** out of chunks: a fixed system message (the `whole` prompt plus its reminder), a
fixed one-shot example conversation (a user message, an assistant listing, a "switched to a new code base" user
message, an assistant "Ok."), a **repo map** (tree-sitter tags of the git-tracked files ranked by PageRank, ≤1,024
tokens) with a canned assistant acknowledgement, the done history, the current contents of every file "in the chat"
with another canned acknowledgement, the current turn, and the reminder **appended to the last user message's text**.
Bodies are `{"messages","model","stream":true,"temperature":0}` (litellm 1.81.10 order), streamed; reasoning is read
from `reasoning_content` deltas, wrapped in a private tag, shown, and **stripped**, so it is never sent back; the
kept reply is the stripped content only. A `--message` run is one user turn with **up to three "reflections"**:
lint errors in a file Aider just wrote (Python: compile + flake8; others: tree-sitter), files the reply names
(Aider adds them and says so), or an edit Aider could not apply; each goes back as a plain user message and a new
request. After every applied edit Aider **commits** and asks the same model for a commit message (a non-streamed
side call), then often starts a **background chat-history summary** (another side call, usually discarded; the
process waits for it, so it can be the trial's last request). Shell commands are never run (`--yes` answers "no" to
the only question that needs an explicit yes), URLs in the task are scraped into the prompt, and the reasoning
effort Harbor passes is silently dropped for this model unless the wrapper adds `--no-check-model-accepts-settings`.

## Not verified

- No live Aider run: all bytes come from Aider's own code driven offline. In particular the shape of KIT's stream for
  Aider (whether `reasoning_content` arrives before any content, as assumed) and what GLM does with a whole-file
  prompt and no tools.
- The repo map of a real Terminal-Bench `/app` (it depends on the task's files; the offline repos were toy repos).
- Playwright's install inside a Terminal-Bench container (needs root for `--with-deps`; not run) and the scraped
  markdown of a real page.
- The analytics opt-in path (10% of fresh `HOME`s; with `--yes` the answer is yes): reasoned from source, not driven.
- `webbrowser.open` in a container that has a text browser (`lynx`, `w3m`, `www-browser`): it would block on it;
  not tested.
- Which Terminal-Bench tasks of run 1 contain URLs (and so trigger scraping and the Playwright install).

## Rebuild notes

What will be hard for a Fausth rebuild, in order of weight:

1. **No tools at all: actions are parsed out of the reply's text** (the case `docs/design.md` §2 names as "something
   Fausth can't express"). Fausth 0.6 can carry a harness with no `tools` (the field is optional), and a reply
   without tool calls reaches the `stop` hooks, so the shape "host parses the reply, applies the edits, and either
   ends or pushes a user message back" maps onto `stop` → `continue`. But the pushed-back text must be **unwrapped**
   (the lint errors, the "I added these files…" note, the malformed-edit error are plain user text) and must get the
   reminder appended — gaps.md row "A hook's user text without the wrapper" (OpenCode O4). The edit parser itself
   (the `whole` listing grammar, the filename heuristics, `Create new file?`) belongs in the host's tool pack.
2. **The context is re-rendered on every request, with scripted assistant turns.** Aider's messages are not an
   append-only transcript: the example conversation, the repo map and the in-chat files are rebuilt each time (file
   contents re-read from disk, the map re-ranked from the current mentions), the reminder is appended to the last
   user message only in the rendering, and the history holds **assistant messages Aider wrote itself** ("Ok.",
   "Ok, I won't try and edit those files without asking first.", "Ok, any changes I propose will be to those
   files.", the example listing) plus a **user message after each commit** ("I committed the changes with git hash
   … & commit msg: …"). Fausth renders only the log's own assistant messages and only `user`-role hook text. This
   needs `pre_request` → `replace_context` with a full `messages` list (the proposal of gaps.md row "Compaction shapes
   beyond 'one user message + newest n'", Hermes D4) applied on *every* request, plus gaps.md row "System prompt and
   tools in the `pre_request` input" (OpenCode O6). New: scripted assistant messages (proposed row 1 below).
3. **Host values everywhere:** the repo map (tree-sitter + PageRank + tiktoken sizing, refreshed per request), the
   in-chat files' current contents, the order of those files (a Python `set`: it depends on `PYTHONHASHSEED`, so it
   varies between runs of the same task), the language line from the locale, lint output with absolute paths and the
   interpreter path, git hashes in commit notes, scraped web pages — gaps.md row "Host values in the prompt" (now 5
   harnesses; here not authoring-time values but run-time renderings the replay must take from the recording).
4. **Side calls from the harness, mid-run and after the last reply:** a commit-message request after every applied
   edit (synchronous, before the next main request) and a summary request in a background thread whose result is
   kept only if the history did not change meanwhile (a race, `compaction.md` §3), which the process waits for at
   exit. Both send the conversation as **one text block** (`USER: …\nASSISTANT: …`, or `# USER\n…`), not as messages.
   gaps.md rows "Check after the last reply" (pi) and the 0.6 binding that launches another run (§13.1, Hermes's
   title): a commit message is a one-shot sub-run, but its trigger is the host's edit application, not an event
   Fausth has. New: proposed row 2.
5. **Reply clean-ups on the wire:** the reasoning stream is folded into the content inside a private tag and cut out
   again (`<thinking-content-7bbeb8e1441453ad999a0bbba8a46d4b>`), the rest is `.strip()`ed; a reasoning-only reply
   keeps the opening tag and the raw reasoning as its content (the closing tag never came); tool calls in the stream
   are ignored. Custom wire work (like Hermes's stream reader); `reasoning_replay: none`.
6. Retries re-send the identical body: the OpenAI SDK's 2 retries times Aider's own loop (0.25 s doubling to 32 s,
   then it gives up): up to 27 identical requests (`request-assembly.md` §6). Wire only.

Rows of `docs/gaps.md` this adds to: "A hook on the reply before its calls run" (Aider's reflections are its
post-reply hook: up to 3, then stop); "A hook's user text without the wrapper"; "Compaction shapes beyond…" (full
`messages` list); "System prompt and tools in the `pre_request` input"; "Host values in the prompt"; "Check after the
last reply"; "A decision that ends the run" (the reflection limit and an unanswerable context end the run quietly).

**Proposed new rows** (not written into `docs/gaps.md`):

| Need | Aider 0.86.2 | Stand-in meanwhile | Proposal |
|---|---|---|---|
| Scripted assistant messages in the context (canned acknowledgements, a one-shot example conversation) | the example pair + "Ok.", the repo-map and files acknowledgements, "Ok." after each commit note | host renders the whole list in `pre_request` | `replace_context` `messages` entries may carry `role: assistant` (text only, never logged as model output) |
| A side request triggered by the host's own action, with the conversation flattened into text | commit message after each applied edit; history summary in a thread, waited for at exit | host code outside the engine | a handler event for host-driven sub-runs, or §13.1 bindings callable from any hook's handler with the log as input |
| No tools; the reply's text is the action | `whole` edit format (and `diff`, `udiff`, … for other models) | `stop` hook handler parses and applies; `continue` with the outcome | none beyond `wrap: false` on `continue`; the parser stays host code (custom) |
| Transient text appended to the last user message at render time | `system_reminder` after the current user text, re-added every request, never stored | host rendering | `add_context` placement `append_to_last_user`, not logged into history |

## For the user

1. **Version:** 0.86.2 (latest, Harbor's `@latest` today). Aider is dormant; a `0.86.3.dev` tag exists. Recommend
   keeping 0.86.2 and pinning it in the wrapper (`uv tool install … aider-chat==0.86.2` instead of `@latest`).
2. **Reasoning effort:** Harbor's `--ak reasoning_effort=high` becomes `--reasoning-effort high`, which Aider
   **ignores** for an unknown model ("does not support 'reasoning_effort', ignoring"). To send it, the wrapper adds
   `--no-check-model-accepts-settings`; it then rides in `extra_body` and reaches the body as
   `"reasoning_effort":"high"` on main **and** side requests. Options: (a) add the flag (recommended: the run plan
   says effort high); (b) Aider as Harbor ships it, no effort key.
3. **Third-party traffic:** about 10% of fresh homes (the analytics UUID's first six hex digits ≤ `199999`) are asked
   to opt in to PostHog analytics, and `--yes` answers yes: those trials send usage events (model name redacted to `openai/REDACTED`, edit format,
   token counts, OS and Python versions; no code) to `us.i.posthog.com`. Every trial also asks PyPI for the latest version and fetches
   LiteLLM's price map from GitHub twice. Options: (a) add `--no-analytics` (recommended; no model-facing change);
   (b) leave as shipped.
4. **The task's workspace is changed by Aider itself:** `.gitignore` gains `.aider*` (created if missing), and
   `.aider.input.history` and `.aider.tags.cache.v4/` are written into `/app`; Harbor's adapter also commits all task
   files first. A test that inspects `git status` or the file list could see this. Nothing to decide unless a run-1
   task fails on it.
5. **URLs in a task make Aider install Playwright and Chromium** (`pip install aider-chat[playwright]`,
   `playwright install --with-deps chromium`) inside the container and paste the scraped page into the prompt. The
   page bytes are a host value the replay takes from the recording. Options: (a) leave as shipped; (b)
   `--no-detect-urls` (a behaviour change). Recommend (a), and noting which tasks contain URLs.
6. **Aider is a one-shot editor here:** it cannot run commands under `--yes`, and a `--message` run ends after one
   turn plus at most three reflections. Terminal-Bench tasks that need commands will fail by design; that is the
   harness, not the rig.
