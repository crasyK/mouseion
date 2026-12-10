# Codex 0.162.1: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-2 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi Code K1–K5, Qwen Code Q1–Q8.

Nothing here is decided. "Recurs" names the other entries (and researched harnesses) with the same need.

## X1. Context messages before the task, with their own roles (gap 1)

- **Codex:** between the base instructions (a `developer` message) and the task, a `developer` message of two text
  parts (the skills list, the permissions text) and a `user` message of one or two parts (an AGENTS.md if any, the
  `<environment_context>`). They are separate messages, unwrapped, each a list of parts; after a compaction Codex
  writes them again (new ids) before the last real user message.
- **Fausth 0.7:** `session_start` `add_context` is appended to `system` with the wrapper (§9.1); `user_prompt`
  `add_context` is appended to the user's text (§9.3). Neither makes a message of its own, a `developer` role, or
  parts.
- **Stand-in:** four `session_start` hooks (`codex-skills`, `codex-permissions`, `codex-agents-md`,
  `codex-environment`); `src/wire.rs` `split_system` takes their wrappers out of `system` and writes the first two as
  the parts of a `developer` message and the last two as the parts of a `user` message (§9.2's escape undone).
- **Proposal:** on `session_start`, an `add_context` decision may carry `message: {role: "user" | "developer", group:
  <name>}`: its text is then not appended to `system` but rendered unwrapped as one part of a message of that role,
  placed after `system` and before the first user message, the texts of one `group` as the parts of one message in
  hook order (a neutral message gets a `parts` list, as Qwen Q2 proposes for user messages). A `replace_context` keeps
  these messages in front of what it writes (Codex re-emits them; Qwen and Kimi re-state their reminders too). The
  Chat Completions adapter joins parts with `"\n\n"` and writes `developer` as `system` unless told otherwise.
- **Recurs:** Kimi K2 (reminders as messages of their own, after the task), Qwen Q2 (the first user message as six
  parts), OpenCode O4; researched: Muse Code (a `developer` message with the rules and AGENTS.md) and MiniMax Code (a
  `developer` prompt and two user messages) open with context messages of their own too.

## X2. Host values in hook texts (gap 2)

- **Codex:** `${CODEX_HOME}` (the skills root), `${CWD}`, `${SHELL_NAME}`, `${DATE}`, `${TZ_NAME}` (IANA, e.g.
  `Etc/UTC`) in the environment context, `${CWD}` and the file's text in the AGENTS.md part.
- **Fausth 0.7:** §2.1 fills `prompt` and tool descriptions only; `with` is taken as written.
- **Stand-in:** the handler `codex_context` fills `with.text` with Fausth's own §2.1 filler (`fill_host_values`) and
  answers `add_context` (or `allow` when `${AGENTS_MD}` is empty). The file declares the names in `host_values`.
- **Proposal:** as Kimi K3 and Qwen Q8: fill §2.1's `${NAME}` in the `text` of built-ins' `with` (`core_context`), so
  these four hooks become `run: core_context`; plus a block form for a whole hook (`${if AGENTS_MD}` around the text,
  the hook skipped when the value is empty), or a hook member `if: AGENTS_MD`.
- **Recurs:** Kimi K3, Qwen Q8: now three harnesses.

## X3. A reply as an ordered list of items (gap 3)

- **Codex:** a Responses reply is a list of output items, re-sent verbatim in later requests: `reasoning` items (id,
  `summary`, raw `content`, `encrypted_content`), assistant `message` items (id, parts, optional `phase`), and
  `function_call` items (id, `call_id`), in the order they streamed, possibly several reasoning or message items
  (KIT's reasoning between two texts gives two of each).
- **Fausth 0.7:** an `assistant` entry has one `text`, one `reasoning`, the calls and an opaque blob (§7).
- **Stand-in:** `src/wire.rs` `to_engine` keeps the items' skeleton (kind, id, `summary`, `encrypted_content`,
  `phase`, the byte length of each part's text, the provider's call id) in `reasoning_opaque` as `{provider: "codex",
  data: {items: [...]}}`; the texts stay in `text`, `reasoning` and the calls; the wire rebuilds the items from both.
- **Proposal:** an optional `items` member on the `assistant` entry and the neutral assistant message: an ordered list
  of `{kind: "reasoning" | "text" | "call", ...}` whose texts concatenate to `reasoning` and `text` and whose calls are
  `tool_calls` in order, each item with an optional provider `id` and provider extras (`summary`, `phase`,
  `encrypted`). Adapters that don't need it ignore it. Or keep it custom (a host blob), since only Responses-API
  harnesses need it so far.
- **Recurs:** researched: Muse Code and Trae Agent on the Responses API (Trae drops reasoning itself; Muse re-sends
  items).

## X4. No schema check (gap 4)

- **Codex:** never validates arguments against the schema it sends; each handler deserializes them with serde into
  its own struct, and serde's message is the result (`failed to parse function arguments: invalid type: integer \`5\`,
  expected a string at line 1 column 9`). Extra members pass; `2.0e2` for a `usize` fails although the schema says
  `number`.
- **Fausth 0.7:** every call is checked against `input` (§8); failures get `invalid_arguments`.
- **Stand-in:** `invalid_arguments: "{reasons}"`; `reasons` returns Codex's recorded output (replay) or the stub's text
  (live). A Rust runner could give serde's own messages for Codex's structs; the live tools are stubs, so it doesn't.
- **Proposal:** the round 1 row's per-tool `check_arguments: none` (the call goes to the binding with the parsed
  arguments; a binding's `{ok: false, error}` is the text), so the handler's own parse decides as in Codex.
- **Recurs:** Hermes D1, mini-swe-agent M5: now three harnesses.

## X5. Argument text that isn't JSON, sent back as it came (gap 5)

- **Codex:** keeps `arguments` as the model's string whatever it holds: `{"cmd": "echo` and `""` go back in every
  later request byte for byte.
- **Fausth 0.7:** `as_sent` is the response call's `raw`; a call whose text wasn't JSON goes back as `{}` in every form
  (§9.4).
- **Stand-in:** the skeleton (X3) keeps the text of a malformed call; the wire writes it.
- **Proposal:** with `argument_text: as_sent`, a malformed call's argument text is its `malformed` text (the log keeps
  it already, §7); `{}` stays for the other two forms. A one-sentence change in §9.4.
- **Recurs:** mini-swe-agent (LiteLLM re-sends the provider's string; its malformed calls are dropped by its reply
  check, so it never showed).

## X6. Compaction with a replacement of several messages and its own request (gap 6)

- **Codex:** the summary request is the history plus the prompt as an id-less user message, with `tools: []` and
  `parallel_tool_calls: false`; the replacement is the initial context again (X1), the user's own messages (newest
  first, up to 20,000 tokens of 4 bytes, kept with their ids; the one that doesn't fit cut in the middle) and a summary
  user message (`<prefix>\n<the last assistant message>`); a summary request that fails six times ends the turn.
- **Fausth 0.7:** `replace_context` writes one user message; the `pre_request` hook input has no `system` or `tools`
  (O6); a `pre_request` hook can't end the run.
- **Stand-in:** the binding `codex_compact` sends the summary request itself (the host's last `system`, no tools),
  answers `replace_context` (`keep: 0`, `wrap: false`) with the kept messages and the summary joined by `"\n\n"`, and
  registers the parts; the wire writes them as Codex's items. A failed compaction ends the run from the host
  (`host_end`).
- **Proposal:** the round 1 row's `replace_context` with a `messages` list, here `[{keep_user: <index>}, …, {role:
  "user", text: <summary>}]` (kept user messages by reference, so a rebuild keeps their ids), rendered after the X1
  context messages; plus `end` as a `pre_request` decision for a compaction that fails.
- **Recurs:** Kimi K4, Qwen Q4, Hermes D4, OpenCode O6, pi gap 7: the compaction rows of review 2.

## Custom (no proposal)

- Ids Codex makes (`msg_`/`fco_` + UUIDv7, the base instructions' UUIDv5), `client_metadata` (a HashMap's order, the
  turn metadata, the window ids): host values of the wire.
- The stream-failure rule (gap 7) is expressible with 0.7's `post_response` (`retry` with `keep_reply`, `end`); its
  count spans the host's own retries, so the handler asks the host.
- The Responses event-stream reader (which events count, how a cut or a failed stream reads).
