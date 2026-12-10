# OpenCode 2.2.7: tool results and errors as the model sees them

Reference card, read from source. OpenCode 2.2.7 = tag `v2.2.7`, commit `fedc6f208aa2bd54c1019227214568083f6380ad`;
compared with 2.2.6 = `v2.2.6`, `dc2ffcf8bf26f9e669b6aa22b95f50e12be15e06`. Quoted texts are from OpenCode
(MIT, "Copyright (c) 2025 opencode"). Paths are relative to `packages/`; line numbers are 2.2.7 unless marked.
Setting assumed: Harbor 0.27.0, `opencode run --standalone --model=<p>/<m>[#effort] --format=json --thinking --auto`,
OpenAI Chat Completions through `@opencode/ai/providers/openai-compatible`, agent `build`, cwd `/app`, Linux.
`tools-2.2.7.json` and `example-request-2.2.7.json` in this folder are captured from builders and agree with the
reading below (tool order; error framing; read and shell success texts).

## 0. The framing every tool goes through

Pipeline for one local call: provider stream → `tool-call` event → `Tool.Called` stored (input as parsed) →
`execute.before` hooks (input repair, aliasing) → schema decode → tool → `execute.after` hooks → image normalisation →
generic truncation (`ToolOutput.truncate`) → `Tool.Success` / `Tool.Failed` stored → next request rebuilds history
(`core/src/session/runner/to-llm-message.ts`) → `normalizeToolHistory` (`ai/src/tool-history.ts`) → OpenAI Chat
lowering (`ai/src/protocols/openai-chat.ts`).

**Success** (`to-llm-message.ts:114-129`, `openai-chat.ts:595-625`, `tool-history.ts:77-91`):
- One `tool` message per call: `{"role":"tool","tool_call_id":<id>,"content":<string>}`. No header, no tool name, no
  wrapper, no "Output:" prefix.
- Tool content is a list of parts. A single text part is sent verbatim. Several text parts are joined with a
  **single `"\n"`** (`openai-chat.ts:611-612`). This matters for shell (output + exit-code notice), the bash alias
  note and the truncation marker, which are separate parts.
- Empty text: a result whose only text is `""`, or whose text parts are all empty, becomes `(no tool output)`
  (`tool-history.ts:3,82-88`).
- File parts (images, PDFs) are not in the tool message. They go into one `user` message of `image_url`/`file`
  parts after the run of tool messages (`openai-chat.ts:614-615`, flushed at 687-692). If the model lacks that input
  modality, the file part becomes text before lowering: `ERROR: Cannot read "<name>" (this model does not support
  <image|pdf|…> input). Inform the user.` (`core/src/session/model-request.ts:154`), so the tool message reads
  `Image read successfully\nERROR: Cannot read "<path>" (…). Inform the user.`
- Tool-call ids pass through unchanged for a generic openai-compatible model. They are rewritten only for model
  ids containing `claude` (`[^a-zA-Z0-9_-]`→`_`), Mistral families (9 alphanumerics) and provider `openai`/`azure`
  or ids starting `openai/` (first 40 chars) (`openai-chat.ts:670-680`).

**Failure**: every failed call (validation, unknown tool, bad JSON, tool error, interruption) is stored as an error
state, and the tool message content is **compact JSON** (`JSON.stringify`, no spaces):

```
{"error":{"type":"<type>","message":"<message>"},"content":[]}
```

`to-llm-message.ts:130-139` builds `{ error, content: content ?? [] }` with `resultType: "error"`;
`ai/src/protocols/shared.ts:310-320` (`toolResultText`) JSON-encodes a structured error value. Key order is
`error`, `content`; inside the error object it is `type`, `message` (plus `status`/`response`/`retryAfterMs` only
for provider errors; `schema/src/session-error.ts`). For local tools `content` is always `[]`. Captured example:
`{"error":{"type":"unknown","message":"ripgrep execution failed"},"content":[]}`. There is no `Error:` prefix and no
`is_error` flag on Chat.

**Which message and type** (`core/src/session/to-session-error.ts:75-83,99`):
- `Tool.Error`/`ToolFailure` **without** a cause: `type:"tool.execution"`, its own message.
- `ToolFailure` **with** a cause (`error`): the cause decides. A plain `Error` (or Effect tagged error) gives
  `type:"unknown"` and **the cause's message, replacing the wrapper text**. So wrappers such as
  `Unable to execute command: <cmd>`, `Unable to read <path>`, `Unable to fetch <url>`, `Unable to find files matching
  <p>` are shown only when the cause's message is empty. Permission errors give `type:"permission.rejected"`
  (message = block reason, `Permission denied: <action>`, or the reject feedback). Nested `ToolFailure`s recurse.
- Other types: `tool.input-json`, `tool.input-incomplete` (section 3), `aborted`, `tool.result-missing`.
- A history entry with no result at all (crash mid-call) gets the plain string `Tool result missing`
  (`tool-history.ts:4,50-62`). It is a string, so it is sent unencoded.

**Generic truncation** (`core/src/tool-output.ts:13-14,69-120`, called at `session/runner/step.ts:133`): 2000 lines
or 50 KiB (`tool_output.max_lines/max_bytes` in config). It is **skipped when the tool already set
`metadata.truncated`**: shell, read, glob and grep set it, so only edit, write, webfetch, websearch, question,
skill, subagent, todowrite and `execute` go through it. It keeps a head (whole lines, byte-bounded), writes the full
text to `$XDG_DATA_HOME/opencode/tool-output/tool_<12hex…>` and adds a separate text part:

```
[showing lines 1-<kept> of <total>; full output saved to <file>]
```

When the first line alone is over the byte limit: `[showing 0 lines of <total>; full output saved to <file>]`, with no
content before it. On the wire the marker follows the kept text after one `"\n"`. Errors are never truncated.

**Arguments of earlier calls in later requests** (`openai-chat.ts:447-464`, `to-llm-message.ts:100-112`,
`publish-llm-event.ts:31,482-489`, `message-updater.ts:359,381`):
`function.arguments = JSON.stringify(storedInput)`, compact. `storedInput` is the provider-parsed JSON as the model
sent it, stored **before** repair, so whitespace is gone, key order is kept, non-ASCII stays raw, `\uXXXX` escapes are
decoded and numbers are normalised. Keys the repair dropped, string-typed numbers and so on are replayed as the
model sent them (captured: `{"timeout":30000,"command":"wc -l notes.txt","description":"Count lines — é 🙂"}`, where
`description` is not in the schema). Unparseable or incomplete arguments are replayed as `{}`. Valid JSON that is not
an object (array, string, number, null) is replayed as `{"value":<it>}`. `""` arguments parse as `{}`.

## 1. Tool list of the default agent (`build`)

Decided by `core/src/tool.ts:254-327` (snapshot), the session `context` hooks and the registrations:
1. All registered tools minus those **wholly denied** by the merged rules (agent and session permissions; the
   rule for `options.permission ?? name`, e.g. `edit` for edit/write/patch). `build` = `{"*":"allow"}` plus `.env`
   reads `ask` plus `question` allow (`schema/src/agent.ts:46-51`, `core/src/plugin/agent.ts:56-61`). Headless adds
   no session rules. `--auto` only answers `ask` prompts with `once` (`cli/src/run/noninteractive.ts:97-112`). It does
   not change the list. `--thinking` only affects CLI display.
2. Direct tools = registrations with `codemode: false`, **sorted by name** (JS `<`). Then **`execute`** (Code Mode)
   is appended last when the `execute` permission is not wholly denied (true for build). All `codemode: true`
   tools (the `opencode.*` session/worktree/models tools, `browser.*`, MCP tools, schedule/artifact tools when
   flagged) are reachable only inside `execute` and are listed in the system prompt's `# Code Mode` block.
3. Session `context` hooks then remove or modify entries, keeping the order:
   - `patch` vs `edit`+`write` (`core/src/tool/plugin/patch.ts:288-297`): if the model id contains `gpt-`
     and neither `oss` nor `gpt-4`, `edit` and `write` are removed; otherwise `patch` is removed.
   - `websearch` is removed when web search is disabled (stored/config selection `false`) or no provider is
     registered (`websearch.ts:182-190`). Exa, Firecrawl, Parallel, Tavily and TinyFish always register, so it is
     **present by default**.
   - shell's description gets `Commands run on Linux using <shell>.` and subagent's gets `Available subagents:`
     (description only).
4. Registration-time gates:
   - `todowrite` only when flag `todo` is on (`core/src/tool/plugin/todo.ts:52-56`). Flags are off in release builds
     unless `OPENCODE_FLAGS` (e.g. `todo`, `all`) or `experimental.todo`/`experimental.all_flags` say otherwise
     (`core/src/flag.ts:35,46-72`).
   - `experimental_image_generate` only while some **image model** is available (`image-generate.ts:236-256`).
     The capture had one; a plain custom provider usually has none.
   - The OpenAI/Anthropic "drop grep/glob" optimisers exist but are not registered (`core/src/plugin/optimize.ts:32-62`).

Result for a non-GPT model with an image model available (matches `tools-2.2.7.json`):
`edit, experimental_image_generate, glob, grep, question, read, shell, skill, subagent, webfetch, websearch,
write, execute`. Without an image model, drop `experimental_image_generate`. With `todo`, `todowrite` sits between
`subagent` and `webfetch`. For `gpt-*` ids, `patch` replaces `edit` and `write` (sorted after `glob`/`grep`). All
schemas are closed (`additionalProperties: false`).

## 2. Per tool (success, errors, caps)

### shell (`core/src/tool/plugin/shell.ts`, `core/src/shell.ts`, `core/src/shell/result.ts`)
- Runs `$SHELL -c <command>` with the compatible shell (`zsh` adds `+o nomatch`), stdin ignored, stdout and stderr
  combined in arrival order. Env adds `AGENT=1`, `OPENCODE=1`, `AI_AGENT=opencode`, `OPENCODE_SESSION_ID=<ses>`,
  `TERM=xterm-256color`, `OPENCODE_TERMINAL=1` (`shell.ts:200-203`, `core/src/shell.ts:310-314`).
- Timeout: foreground default `120000` ms (`shell.ts:22,187`). `0` disables it. Background default is no timeout.
  On expiry the process gets SIGTERM, then a forced kill 3 s later.
- Content parts = `[captured]` plus `[notice]` if any. On the wire: `captured` or `captured + "\n" + notice`
  (`shell.ts:77-80`).
- `captured` (`core/src/shell.ts:259-293`): the tail window of `max_bytes` (50 KiB), cut at a UTF-8 boundary.
  - Not truncated: the decoded output verbatim, **trailing newline kept**; `(no output)` if empty.
  - Truncated (window started after byte 0, or more than 2000 lines): the partial first line is dropped, then the
    last ≤2000 whole lines joined by `\n` (no trailing newline), then
    `\n\n[showing lines <a>-<b> of <total>; full output saved to <file>]`.
  - One giant line: `<tail of line>\n\n[showing the last <n> KB of line <N> (<size>); full output saved to <file>]`,
    where size is `round(kB) KB` or `x.y MB` above 1024 KB.
  - `<file>` = `$XDG_DATA_HOME/opencode/shell/<projectID>/sh_<id>.out` (random per call).
  - `Shell command output is no longer available.` if the capture vanished.
- `notice` (`result.ts:31-43`), only when something went wrong. **Exit 0 has no notice**, despite the changelog's
  "Shell results end with `Exit code: N`".
  - exit ≠ 0: `Exit code: <N>`
  - killed by a signal, no exit code: `Exit code: <128+signum> (<SIGNAME>)`, e.g. `Exit code: 143 (SIGTERM)`;
    `Exit code: unknown` if neither is known.
  - timeout: `Command timed out after <ms/1000> seconds. If it needs longer and isn't waiting for input, rerun with a
    larger timeout.\nExit code: <…>`. The ` after … seconds` part is omitted when the timeout is 0. The number is
    `timeout/1000` as JS prints it (`120`, `1.5`).
- Background (`background:true`): parts `Command moved to the background (shell ID: sh_<id>).\nOutput is streaming
  to: <file>` and the fixed BACKGROUND_INSTRUCTION (`shell.ts:24-25,94-99`, "You will be notified automatically when
  the command finishes. …"), joined by `\n`. On completion a synthetic user message is added:
  `<shell id="<id>" state="completed|cancelled|error" command="<cmd>">\n<captured[\n\nnotice]>\n</shell>`
  (`result.ts:54-72`, `shell.ts:144-176`).
- Errors (wrapper `Unable to execute command: <cmd>`, `shell.ts:262`; the cause's message wins, type `unknown`):
  `Working directory does not exist: <abs>`, `Working directory is not a directory: <abs>`, `Command failed`,
  `Command cancelled`, spawn and permission errors.
- `metadata.truncated` is always set, so generic truncation is skipped.

### read (`core/src/tool/plugin/read.ts`, `core/src/tool/read-filesystem.ts`)
- Text (`read.ts:348-362`): header, then `<n>: <line>` per line, joined by `\n`, no trailing newline.
  - Header: `Read file <path>, lines <s>-<e>`, or `Read file <path>, 0 lines` for an empty file. `<path>` is the
    model's `path` string as given (the recovered name if a case or Unicode variant was found).
  - Offset past the end adds ` (offset <o> is past the end; the file has <T> line|lines)`.
  - If a page is cut: `\n[Output truncated. Continue reading with offset: <next>]`.
- Unpaged (file ≤ 50 KiB and no `offset`/`limit`): **the whole file, no 2000-line cap**, lines kept with their `\r`.
  Paged (> 50 KiB, or `offset`/`limit` given): ≤ `limit` lines (default and cap 2000) and ≤ 50 KiB, `\r` stripped.
  Every line is clamped at 2000 UTF-16 units plus `... (line truncated to 2000 chars)`; 2.2.7 backs off one unit
  before a high surrogate (`read-filesystem.ts:14-21,357-362`).
- `offset`: 1-based. **Negative** = from the end (`-50` → last 50 lines). Past the end returns the last
  min(limit, 100) lines that fit in 50 KiB (`read-filesystem.ts:18,176-196,322-331`).
- Directory (`read.ts:335-346`): `Read directory <path>, entries <s>-<e>` (or `, 0 entries`), then one entry per
  line (directories first with a trailing `/`, each group in localeCompare order), plus the `[Output truncated. …]`
  line when paged.
- Image or PDF: parts `Image read successfully` / `PDF read successfully` plus a data-URI file part (section 0).
  Undecodable images add `[1 image omitted: could not be decoded.]`; over the size limit:
  `[N images omitted: could not be resized below the image size limit.]` (`core/src/tool.ts:111-120`).
- Errors (`read.ts:162-172`, `read-filesystem.ts:24-59`): `Cannot read binary file: <resource>` (NUL byte),
  `Media exceeds 20971520 byte ingestion limit: <resource>`, `Path is not a file or directory: <resource>`,
  `Path is not a file: <resource>`, `A negative offset only works for files, and <resource> is a directory`.
  These are wrapped with a cause, so type is `unknown`. Otherwise `Unable to read <path>` (cause wins).
  `<resource>` is the path relative to cwd, or absolute outside the project.
- Missing file (`read.ts:196-258`, type `tool.execution`):
  - `File not found: <path>`, optionally followed by `\n\nDid you mean one of these?\n<up to 3 lines>`.
  - Missing folder: `File not found: <path>\n\nThe folder <abs> does not exist. The nearest folder that does is
    <abs>.` plus the optional "Did you mean" block.
  - Suggestions in order: (a) a re-rooted path (`/x/src/a.ts` for a location `/x/repo` → `<loc>/src/a.ts`, if it
    exists and is readable); (b) same folder entries ranked by same name ignoring case, then same stem with another
    extension, then substring, then edit distance ≤1 (stem 3-4 chars) or ≤2 (stem ≥5).
- Side effect: an `AGENTS.md` between the file's folder and cwd (exclusive) is injected as a user message (section 4).
- `metadata.truncated` is always set, so generic truncation is skipped.

### edit (`core/src/tool/plugin/edit.ts`)
- Success: `Edited <resource> (<N> replacement|replacements)` (`edit.ts:358`).
- Matching tiers: exact (on an LF view of CRLF files), then typographic quote, dash and space variants, then
  per-line trailing whitespace. No diagnostics or LSP text is added.
- Errors (type `tool.execution` unless a cause is attached):
  - `No changes to apply: oldString and newString are identical.`
  - `oldString must not be empty. Use write to create or overwrite a file.`
  - `File not found: <path>`
  - `Path is a directory, not a file: <path>`
  - `Could not find oldString in <path>. It must match exactly, including whitespace and indentation.` plus an
    optional `\n\n` hint, only if reading the file is allowed. The hint is either `newString is already in the file,
    so this edit may already be applied.` (newString ≥ 20 chars) or `The closest lines in the file:\n<n>: <line>…`
    (≤12 lines, each cut at 200 chars plus `…`).
  - `Found <N> matches for oldString, but expected exactly one. Add more surrounding context to make oldString
    unique, or set replaceAll to true to replace every occurrence.`
  - `No changes to apply: <path> already has those line endings.`
  - `No changes to apply: the edit leaves <path> unchanged. Line endings follow the file; to change them, write \r
    explicitly in oldString or newString.` (a literal backslash-r in the text).
  - Other failures use the wrapper `Unable to edit <path>`.

### write (`core/src/tool/plugin/write.ts`)
- Success: `Created file successfully: <resource>` or `Wrote file successfully: <resource>` (`write.ts:32-33`).
- Error wrapper: `Unable to write <path>` (cause wins). Missing parent directories are created.

### glob / grep (`core/src/tool/plugin/glob.ts`, `grep.ts`, `core/src/tool/search.ts`, `core/src/ripgrep.ts`)
- glob: absolute paths, one per line, in **ripgrep `--files` order (unsorted)**. Hidden files, `.git` and
  gitignored files are excluded. `No files found` when empty. When over `limit` (default 100):
  `\n\n(Results are truncated: showing first <n> results. Consider using a more specific path or pattern.)`.
- grep (`grep.ts:45-62`): `Found <N> matches` (no singular form), then per file `<abs path>:` and
  `  Line <n>: <text>`, with a blank line between files, plus the same truncation note. `No matches found` when
  empty. Match text is cut at 2000 chars plus `...` (`ripgrep.ts:247-249`). It is ripgrep's `lines.text`, which
  probably keeps the line terminator (see the uncertain list).
- Errors: `Search path does not exist: <p>`, `Search path is not a directory: <p>` (glob),
  `Search timed out after 30 seconds. Consider using a more specific path or pattern.`,
  `Invalid regex pattern: <rg stderr>` (grep), and wrappers `Unable to find files matching <p>` /
  `Unable to grep for <p>` (cause wins: e.g. `ripgrep execution failed`, type `unknown`). An empty grep pattern
  fails validation: `- pattern: Pattern must not be empty`.
- Both set `metadata.truncated`, so generic truncation is skipped.

### webfetch (`core/src/tool/plugin/webfetch.ts`)
- Success: the body only, as text, HTML converted to markdown (default) or text, otherwise raw. Generic
  truncation applies. Limits: response 5 MiB (`html-markdown.ts:50`), timeout 30 s default, 120 s max, 10 redirects.
- Errors (wrapper `Unable to fetch <url>`, cause wins): `URL must use http:// or https://`,
  `URL must not include credentials`, `Request timed out`, `Response too large (exceeds 5242880 byte limit)`,
  `Unsupported fetched image content type: <mime>`, `Unsupported fetched file content type: <mime>`,
  `Too many redirects (more than 10)`, HTTP status errors (Effect `HttpClientError` text).

### websearch (`core/src/tool/plugin/websearch.ts`)
- Success: entries `## [<title|url>](<url>)` plus `\nPublished: <ISO>` if known, plus `\n\n<content>` if any,
  joined by `\n\n`. `No search results found. Please try a different query.` when empty.
- Errors: `Web search rate limited (HTTP 429)`, `Web search authentication failed (HTTP 401)`,
  `Web search request failed (HTTP <s>)`, else `Unable to search the web for <query>` (cause wins).
- **Headless first use:** no provider is selected, so the tool opens a "Web Search" consent form. `opencode run`
  cancels non-question forms and records the run failure `Cancelled a request for input this run cannot answer:
  Web Search`. The tool then fails with message `Web search cancelled`, type `unknown`
  (`websearch.ts:64-145`, `noninteractive.ts:122-139`).

### question (`core/src/tool/plugin/question.ts`)
- Success: `User has answered your questions: "<q>"="<a, b>", …. You can now continue with the user's answers in
  mind.` (`question.ts:38-46`).
- Headless: the form is cancelled with feedback, so the result is an error, type `tool.execution`: `This
  non-interactive run cannot ask the user questions, so the question was cancelled. Continue without an answer; make
  reasonable assumptions and state them.` (`noninteractive.ts:54-55`, `question.ts:93-94`).

### skill, subagent, todowrite, execute
- skill: `<skill_content name="<n>">\n# Skill: <n>\n\n<body>\n\nBase directory for this skill: <dir>\nRelative paths
  in this skill (e.g., scripts/, reference/) are relative to this base directory.\nNote: file list is
  sampled.\n\n<skill_files>\n<file>…</file>…\n</skill_files>\n</skill_content>` (`core/src/skill.ts:40-57`). Error:
  `Unable to load skill <id>`.
- subagent (`subagent.ts`):
  - Foreground: `<subagent sessionID="ses_…" state="completed">\n<final text or "Subagent completed without a text
    response.">\n</subagent>`.
  - Background: four fixed lines starting `The subagent is working in the background (sessionID: …)`.
  - Errors: `Subagent failed (sessionID: …): <err>`, `Subagent cancelled (sessionID: …)`, `Unknown agent: <a>`,
    `Agent <a> cannot run as a subagent`, `Subagent depth limit reached (1). …`. An aborted subagent call gets
    ` (sessionID: …)` appended (`publish-llm-event.ts:359-360`).
  - The child's first prompt is `You are a subagent spawned by another session.\n<prompt>`.
- todowrite (if on): `Todos updated: <c>/<n> completed[, <k> in progress][, <k> pending][, <k> cancelled][. In
  progress: "<json-quoted>", …]` or `Todos cleared` (`todo.ts:31-42`).
- execute (Code Mode, `core/src/codemode/tool.ts:160-185,422-435`):
  - One text part. A string return value as is; anything else `JSON.stringify(value, null, 2)`. Then
    `\n\nWarnings:\n- [<kind>] <msg>` and `\n\nLogs:\n<console lines>` when present.
  - A failed program is still a *successful* tool result whose text is the error message plus suggestions.
  - Generic truncation applies.

## 3. Failed calls before or around execution

- **Schema validation** (`core/src/tool/runtime.ts:64-101`): Effect Schema `decodeUnknownEffect(…, {errors:"all"})`,
  formatted by `SchemaIssue.makeFormatterStandardSchemaV1()`. Type `tool.execution`. Message:
  ```
  Invalid arguments for tool "<name>":
  - <path>: <issue>            (≤5 lines; path like a.b[0], or "root")
  - ...and <k> more issue|issues
  
  Arguments provided:
  <JSON.stringify(repairedInput, null, 2)>
  
  Update the arguments and call the tool again.
  ```
  Issue texts are Effect's: `Missing key`, `Expected <type>, got <value>`, check messages. "Arguments provided"
  shows the input **after** repair, so unknown keys are already gone.
- **Input repair** (`core/src/plugin/tool-input-repair.ts`, an `execute.before` hook, first internal plugin):
  - What it repairs, only where the schema is unambiguous: a stringified root or nested object/array is parsed;
    unknown keys of closed objects are dropped; optional plain fields set to `null` or `{}` are dropped; `"20"`→20
    and `"true"`→true; nullable and single-branch unions; a scalar into a one-item array; tuple items; typed
    dictionaries; up to depth 6. Not for `execute`.
  - **The alias `bash`→`shell`**, used only when no tool named `bash` exists. The result then gets an extra part,
    `There is no "bash" tool, so this ran as "shell". Call "shell" directly.` (`\n`-joined on the wire). On error
    it is appended to the message after `\n\n`, but the rebuilt `ToolFailure` keeps the original cause, so the note
    **survives only for errors without a cause** (e.g. validation errors). For a shell error with a cause, the
    cause's message replaces it (`tool-input-repair.ts:57-63`, `to-session-error.ts:77-83`).
  - Repairs change only what executes. **The stored and replayed arguments stay the model's originals** (section 0).
    The subagent hook (empty `model`/`sessionID` deleted) behaves the same way.
- **Unknown tool** (`core/src/tool.ts:311-323`, type `tool.execution`):
  - Never registered, or flag-gated off (e.g. `todowrite`): `No tool named "<name>" is currently available.
    Please use a tool from the available tool list.`
  - Registered but removed for this request by a context hook (e.g. `patch` on a non-GPT model, or `edit` on GPT,
    or a removed `websearch`): `Tool is not available for this request: <name>`.
- **Unparseable JSON arguments** (`ai/src/protocols/utils/tool-stream.ts:79-99`; `publish-llm-event.ts:42-57,
  322-348,607-619`): the call is not executed, the stored input becomes `{}`, type `tool.input-json`:
  `The tool input could not be parsed as JSON, so the call was not executed. Reissue the call with valid JSON
  arguments.\n\nInput excerpt (first <n> of <m> characters):\n<raw ≤2048 chars>[\n[truncated]]`. There is no JSON
  repair at the parser.
- **Cut off by `finish_reason: length`** (pending calls are not finished, `openai-chat.ts:1267-1287`), type
  `tool.input-incomplete`: `The tool call was not executed because the output token limit (stop reason: length) was
  reached before you could complete the arguments. Break large payloads into smaller tool calls and reissue the call
  with complete arguments.` plus the same excerpt block. Without `length`: `Tool call arguments were not completed
  and were not executed. Reissue the call with complete arguments.`
- Other stored errors (`step.ts:62-64,104,230-248`):
  - `{"type":"aborted","message":"Tool execution interrupted"}`
  - `Tools are disabled after the maximum agent steps` (`tool.execution`)
  - `The user declined this tool call`, `The user dismissed this question`,
    `Interaction cancelled because the location shut down` (`aborted`). These end the step; with `--auto` they do
    not occur.
  - Without `--auto`, an `ask` is rejected with `permission.rejected`: `This non-interactive run cannot ask the user
    for permission, so the request was rejected. Continue without this action.`
- `ai/src/tool-runtime.ts` (`Invalid tool input: …`) is the AI package's own loop. Core does not use it.

## 4. Injected texts

**Inside tool results**, only these: the bash-alias note; the image-omitted notes; the generic truncation marker; the
unsupported-media `ERROR: Cannot read …` replacement. No `<system-reminder>`, file-change, diagnostics/LSP, todo
or permission text is added to results for `build`. Plan mode's reminder and error rewrite apply only to agent
`plan` (`core/src/plugin/plan.ts`).

**Between turns, as user-role messages:**
- `Instructions from: <abs path>\n<content>`: a nested `AGENTS.md` found by `read` (synthetic, after the tool
  messages; `core/src/session/instructions.ts:74-79`).
- Instruction updates are mid-session `system` messages. On Chat they are lowered to user text
  `<system-update>\n<text with & < > escaped as &amp; &lt; &gt;>\n</system-update>` (`shared.ts:223-224`,
  `openai-chat.ts:690-729`). They are appended to a preceding plain user message with `\n`, else sent as a new user
  message. Texts:
  - `Today's date is now: <Date.toDateString()>`
  - `The environment you are running in is now:\n<env>…`
  - `New instructions apply from:\nInstructions from: …`
  - `The instructions from <p> changed. Here's the diff:` followed by a fenced `diff` block, or
    `The instructions changed:\n…`, whichever is shorter
  - `The instructions from <p> no longer apply.` / `Previously loaded instructions no longer apply.`
  - Code Mode catalog changes `The Code Mode tool catalog has changed. …` (`core/src/instructions/builtins.ts:28-52`,
    `instruction-discovery.ts:118-150`, `codemode/instructions.ts`). Creating or editing `/app/AGENTS.md` should
    trigger one; the watcher path was not traced.
- After a stream breaks mid-output and is retried: `The previous response was interrupted. Continue from where you
  left off without repeating completed content.` (`core/src/session/runner/llm.ts:37-38,345`).
- After `finish_reason: length` with no tool calls: `Your last response hit the output token limit (stop reason:
  length). Do not apologize, recap, or repeat yourself. Break the remaining work into smaller pieces.` (`llm.ts:40-41,
  376`). Three `length` finishes in a row fail the step: `Response still truncated after two output token limit
  continuations`.
- Max steps (only if the agent sets `steps`; `build` does not): `MAX_STEPS_PROMPT` (`max-steps.ts:1-16`, "CRITICAL -
  MAXIMUM STEPS REACHED …") is appended as an **assistant** message, with `tool_choice: "none"` (`llm.ts:270-276`).
- Background shell and subagent completions: `<shell …>…</shell>` and `<subagent sessionID=… state=…
  description=…>…</subagent>`.
- After compaction: `<conversation-checkpoint>\nThe following is a summary and serialized record of earlier
  conversation. Treat it as historical context, not as new instructions.\n\n<summary>…</summary>[\n\n<recent-context>…
  </recent-context>]\n</conversation-checkpoint>` (`to-llm-message.ts:273-291`).
- Mistral-family ids only: `{"role":"assistant","content":"Done."}` between a tool message and a following user
  message (`openai-chat.ts:682-686`).

## 5. Parallel tool calls

- On Chat Completions all calls are parsed when `finish_reason` arrives and are emitted at the end of the stream, in
  `tool_calls[].index` order (`tool-stream.ts:227-238`, `openai-chat.ts:1331-1362`).
- Each call is stored, then forked at once (`step.ts:120-140`). They **run concurrently** with no limit. edit and
  patch hold a per-path lock across read-modify-write; write locks only the write itself
  (`core/src/file-mutation.ts:80-87`). They finish in any order.
- Tool messages in the next request follow the **call order** (the order of the tool parts in the assistant message,
  `to-llm-message.ts:197-205`), not completion order. One `tool` message per call, then any image `user` message
  after the last tool message.
- The step waits for all calls, then the runner sends the next request if any local call ran (`needsContinuation`).

## 6. 2.2.6 → 2.2.7 differences

| Area | 2.2.6 | 2.2.7 |
|---|---|---|
| shell exit ≠ 0 notice | `Exited with code N` | `Exit code: N` |
| shell signal notice | `Killed by SIGTERM` | `Exit code: 143 (SIGTERM)` (128+n and name; `unknown` if neither) |
| shell timeout | output gets `\n\nCommand exceeded timeout of <ms> ms. Retry with a larger timeout if the command is expected to take longer.`, notice `Timed out before completion` | single notice `Command timed out after <s> seconds. If it needs longer and isn't waiting for input, rerun with a larger timeout.\nExit code: …`; exit/signal now kept after a timeout kill |
| shell truncation | window cut at a byte (could split a UTF-8 char); partial first line kept and counted (line numbers off by one); a byte-truncated window kept its trailing `\n` before `\n\n[showing …` | char-boundary cut; partial first line dropped, exact `[showing lines a-b of N; …]`; no trailing `\n`; new single-line form `[showing the last X KB of line N (size); …]` |
| user-run shell status | `Exited with code unknown` | `Exit code: unknown` |
| read `offset` schema | `NonNegativeInt` (tool JSON schema `minimum: 0`) | `Int` (no `minimum`): **tool definition bytes change** |
| read offset past end | error `Offset <o> is out of range for this file (<n> line|lines)` | tail page plus header suffix ` (offset <o> is past the end; the file has <T> lines)` |
| read negative offset | validation error | from end; directory: `A negative offset only works for files, and <p> is a directory` |
| read not-found suggestions | substring matches only, folder order, `Did you mean one of these?` | ranked (case / stem / substring / typo), re-rooted path first, max 3 |
| read long-line clamp | could split a surrogate pair | backs off one unit |
| Code Mode VM switch | explicit opt-in only | `codemode_vm` flag (still off in release builds) |
| Code Mode catalog update text | coarse namespace counts / full replacement | per-tool delta (`New tools are available:` …), search note, 1000-cost budget |
| Unchanged | | result framing (to-llm-message, tool-history, `toolResultText`, `lowerToolMessages`); error JSON; input repair; invalid-args, bad-JSON, unknown-tool texts; generic truncation; edit, write, glob, grep, webfetch, websearch, question, skill, subagent and patch texts; tool list logic (`tool.ts` only gained a Flag dependency); todo (flag plumbing only) |
| Out of path | | openai-chat: Copilot `reasoning_opaque`, usage and content-filter category; MCP: results that miss the output schema no longer fail |

## Not verified / uncertain

- grep: whether `lines.text` from `rg --json` keeps the trailing `\n` (likely). If so, each `  Line n: …` row ends in
  `\n`, giving blank lines on the wire. Check against a capture.
- The exact Effect issue strings for checks (e.g. a negative value against `NonNegativeInt` in 2.2.6, `Expected
  object, got null` for non-object input) and `HttpClientError` messages in webfetch.
- Whether a timed-out command reports `Exit code: 143 (SIGTERM)` (killed by signal) or a plain shell-reported code;
  this depends on how `$SHELL -c` and the process group die.
- Code Mode runtime error and suggestion wording (in `@opencode/codemode`, not read).
- The websearch headless path (consent form → `Web search cancelled` plus a run-level failure) is from code only.
  The exit-code effect on `opencode run` was not traced.
- Harbor may set `OPENCODE_FLAGS` or config permissions, which would change the tool list. The capture setting had
  an image model, so `experimental_image_generate` appears.
- Shell and tool-output file names (`sh_<id>.out`, `tool_<id>`) and subagent session ids are random per run, so
  results that contain them cannot be byte-identical across runs without normalisation.
