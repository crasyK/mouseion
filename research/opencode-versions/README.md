# OpenCode 2.2.7 (and 2.2.6): the model-facing layer

Phase 1 of Mouseion's third entry (`docs/briefs/new-entry.md`), done 2026-11-26 from source. Scope: what OpenCode sends
to the model endpoint (and any other host) in a headless single-task run as Harbor 0.27.0's `opencode-v2` adapter
starts it, `opencode run --standalone --model='openai/<model>#<effort>' --format=json --thinking --auto -- <task>`,
Terminal-Bench, Chat Completions through Mouseion's proxy. TUI, desktop, MCP, plugins and integrations are out of scope
except where they change those bytes. Nothing was committed; OpenCode's agent loop never talked to any endpoint; no
model was called.

## Sources

**Canonical repo:** https://github.com/anomalyco/opencode (formerly sst/opencode; the npm package's `repository`).

| Version | Tag → commit | Commit date | npm `@opencode/cli` (wrapper, 3 files) |
|---|---|---|---|
| **2.2.7** | `v2.2.7` → `fedc6f208aa2bd54c1019227214568083f6380ad` ("release: v2.2.7") | 2026-11-10 | shasum `8e3b0af64fd3f77b645a93399f5179c86cfe4bbf`, integrity `sha512-qsSExDfpUCqhGXBqZ8xhjg2OG9DxnsnfWl1/7vGINRWw7sxZvK9cXeW6MI8j9e+GItaYtg94zH3Eo2ng86VLCg==`, SLSA provenance |
| 2.2.6 | `v2.2.6` → `dc2ffcf8bf26f9e669b6aa22b95f50e12be15e06` | 2026-11-06 | shasum `450dea3bb8f89ef23853c0917696b30d9a623bdd` |

2.2.7 is the version Hugging Face's harness-adapters run trained on; the Harness Leaderboard ran 2.2.6. The npm
wrapper's `bin` (`opencode`, `opencode2` → `bin/opencode.exe`) is swapped for a native, Bun-compiled binary from one
of twelve optional platform packages (`@opencode/cli-linux-x64@2.2.7`, `-musl`, `-baseline`, …). 1.x was the
`opencode-ai` package (Harbor's legacy `opencode` adapter); 2.x is a rewrite: its own provider layer `@opencode/ai`
(Effect + Schema codecs, **not** the Vercel AI SDK), a server process (`opencode serve --stdio`) that runs the session,
and a CLI client.

**Harbor:** `harbor==0.27.0` wheel, sha256 `79c4eea06e02229e36d85a584b447c907f936b52c02368ded9d0a1bb27bd3a00`
(Apache-2.0), adapters `harbor/agents/installed/opencode_v2.py` (2.x, used) and `opencode.py` (1.x, `opencode-ai`).

**Ground truth used:** OpenCode's own request path, driven offline (below), and the one local board trial of 2.2.6
(`data/board-samples/…/20261107-205835-glm-5-3-flash-full-low-de4d/terminal-bench-2.1/regex-log__n3hgFZK`, the
leaderboard's adapter: provider `huggingface`, `limit` set): its meter (request sizes and parameters), its message
record (lossy: it drops repeated lines) and OpenCode's log. Never republished.

## License

MIT, unchanged between the tags (`LICENSE`; `packages/*/package.json`: `"license": "MIT"`). Copying or quoting the
prompts, tool texts or logic requires keeping this notice:

```text
MIT License

Copyright (c) 2025 opencode

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## How the bytes were captured: OpenCode's own request path, offline

Downloads (untrusted, read only apart from the builders below) were in the session scratchpad, `scratchpad/oc-r/`:
shallow clones `repo-2.2.7`, `repo-2.2.6`, each with `bun install --ignore-scripts --frozen-lockfile` for
`@opencode/server`, `@opencode/core`, `@opencode/sdk` (621 packages; no lifecycle scripts ran). The driver
(`harnesses/opencode/2.2.7/checks/driver.ts`, kept with the entry) runs in Bun 1.4.0 with `checks/block.ts`
preloaded, which makes every outbound connection throw (fetch, net/tls/http/https/dns, `Bun.connect`, WebSocket;
Unix sockets and child processes stay). It:

1. writes Harbor's own `opencode.json` (rendered by Harbor 0.27.0's `OpenCodeV2._native_config`, `harbor.md`) into a
   scratch `XDG_CONFIG_HOME`, sets `OPENCODE_FAKE_VCS=git` and the XDG dirs as Harbor does, and a clean `HOME`;
2. embeds OpenCode's server through the SDK's `EmbeddedHost.create` (the same `makeRoutes` as `opencode serve`) with
   `app: {name: "opencode", version: "2.2.7", channel: "latest"}` (release flags) and `fetch: <mock>`
   (`ServerOptions.fetch`: OpenCode's own HTTP, model requests included);
3. runs one prompt as `opencode run` does: `session.create` with the model ref and variant, `session.prompt` with
   `delivery: "steer"`, then waits for the session's `idle` marker;
4. answers model requests from a scenario script (KIT-style SSE: `reasoning_content`, tool-call deltas, usage frames,
   HTTP errors) and writes every request it sees in the proxy's recorder format (`recording.jsonl`); requests to other
   hosts are answered 404 and marked `answered_by: "driver"`.

Tools run for real on scratch files with the script's arguments (`wc -l`, `git status`, reads and writes in the
scratch dir), never a model's. `checks/capture.py` turned a recording into `system-prompt-2.2.7.txt`,
`tools-2.2.7.json` and `example-request-2.2.7.json`; `checks/dump_compaction.ts` read the compaction
prompts from OpenCode's module into `compaction-prompts-2.2.7.json`. Source paths below are relative to `packages/`.

## Files

| File | What |
|---|---|
| `prompt-assembly.md`, `system-prompt-2.2.7.txt` | the system prompt's parts and their sources; host values as `${…}` |
| `tools-2.2.7.json` | the 13 tools as sent, OpenCode's order (pretty-printed; the wire is compact) |
| `request-assembly.md`, `example-request-2.2.7.json` | body keys and order, messages, argument text, reasoning, ids, the stream reader, retries; a first request, a later request's new messages, a title request |
| `tool-results.md` | every tool's results, errors, caps; failure envelopes; repairs; injected texts (research agent of this session) |
| `side-calls.md` | the title request (captured); every other request and host (from source, a research agent) |
| `compaction.md`, `compaction-prompts-2.2.7.json` | when and how it compacts, the summary request, the checkpoint (research agent, then ported and checked) |
| `memory.md` | none between runs; what is re-read per step (research agent) |
| `harbor.md` | how Harbor installs, configures and runs it; what the wrapper changes |

## What was verified (offline, OpenCode's own code)

`harnesses/opencode/2.2.7/checks/static_check.sh`: 8 scenarios through OpenCode 2.2.7's server, 36 recorded model
requests, replayed through the rebuild: **every one byte-identical** (one scenario differs as expected, gap 3). Details
in the entry's `NOTES.md`.

## What matters most for a byte-identical rebuild

1. **Provider id `openai`** (Harbor's `-m openai/…` with `--api-format openai_chat_completions`): the package is
   `openai-compatible`, but the provider id brings OpenCode's OpenAI plugin: **no output limit** in any main or
   compaction request (`core/src/plugin/provider/openai.ts:322-329`), **`store: false`** (`ai/src/protocols/
   openai-chat.ts` `detectSupportsStore`), call ids cut to 40 characters, and a **title model from the catalog**
   (OpenAI's small model, `gpt-6-luna` in the bundled snapshot, at variant `none`).
2. **Body key order** is `fromRequest`'s literal order: `model, messages, tools, stream, stream_options,
   [max_completion_tokens], [store], reasoning_effort`; compact `JSON.stringify`.
3. **Tools:** the registry's tools sorted by id, then Code Mode's `execute`; each with `strict: false`.
4. **Argument text:** `JSON.stringify` of the parsed arguments (Fausth's `model_order`); unparseable → `{}`; a
   non-object value → `{"value": …}`. Repairs (string numbers, dropped keys, `bash`→`shell`) change only what runs.
5. **Reasoning** goes back on **every** earlier assistant turn under the field it streamed in (`reasoning_content` from
   KIT); `content: null` on a tool-call turn without text; whitespace-only text kept when there are calls.
6. **Failures are JSON envelopes** in the tool message: `{"error":{"type":…,"message":…},"content":[]}`.
7. **System prompt** = agent prompt (tool guidance by tool set) + `# Your Model` block + instructions (Code Mode catalog,
   skills, date, environment, the opencode tool's note), joined by `\n`; host values: model, provider, date, cwd,
   workspace root, git yes/no; the websearch description names the year.
8. **Title** at turn start, concurrent with the first main request; on failure once more with the session's model.
9. **Compaction** at 170,000 estimated tokens for a model the catalog doesn't know (200k default window): the summary
   request is the unchanged thread plus a user prompt; afterwards one user message, the checkpoint.
10. **Nothing after the last reply** in a release build: `run` exits on idle and the server's lease ends.

## 2.2.6 → 2.2.7 on the wire

Measured by running the same scenarios through both tags' code: identical body keys, parameters, messages, title
request and argument text. Differences:

| Part | 2.2.6 | 2.2.7 |
|---|---|---|
| `read` tool | `offset` has `"minimum": 0` | no minimum (negative offsets read from the end) |
| System prompt, Code Mode catalog | `opencode` tools alphabetical (`list_mcp_resources`, `models`, `read_mcp_resource`, `session_move`, `session_rename`, `worktree_*`) | `session_move`, `worktree_create`, `worktree_list`, `worktree_remove`, `list_mcp_resources`, `models`, `read_mcp_resource`, `session_rename` |
| `read` results | offset past the end: error `Offset N is out of range for this file (M lines)` | the file's tail plus `(offset N is past the end; …)`; missing files get suggestions; long lines don't split an emoji |
| `shell` results | `Exited with code N` / `Killed by SIGx`; truncated output keeps a partial first line | `Exit code: N` (`<128+n> (<SIG>)`), new timeout text, partial first line dropped |
| Titles | could include the model's commentary (Responses `phase`) | commentary filtered (no effect on Chat requests) |

Compaction, side calls, memory and the stream reader are unchanged (`compaction.md` §5, `tool-results.md` §6).

## Not verified

- No run of the released binary: the bytes come from the tag's TypeScript run in Bun 1.4.0 (the release is
  compiled with Bun 1.4.4 per `packageManager`). Recording run 1 is the real check.
- The live catalog (`models.opencode.ai`, fetched at start and every 5 minutes): which small OpenAI model the title
  uses in the container, and whether the image tool is offered (it needs an image model in the catalog).
- KIT's answer to the title's catalog model (expected: an HTTP error, then the fallback request with GLM).
- Compaction's shorter forms, overflow recovery, and how KIT's real window compares with OpenCode's assumed 200k.
- Headers are not compared (`user-agent: opencode/latest/2.2.7/opencode`, `x-opencode-*`, `x-session-*`, `b3`,
  `traceparent`).
