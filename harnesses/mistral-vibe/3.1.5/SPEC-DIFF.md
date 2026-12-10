# Mistral Vibe 3.1.5: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-7 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is
decided.

Vibe fits 0.7.2 well: `as_sent` (its argument text), `post_response` `retry` with `wrap: false` (output-limit
recovery), `replace_context` with `messages` and `system`/`tools` in the `pre_request` input (compaction), line blocks
(the AGENTS.md section). What stays host code is below.

## V1. Engine texts inside JSON (gap 6)

- **Vibe:** every tool-call error is a JSON envelope whose `message` is a JSON string:
  `{"result":{"type":"error","error":{"name":"InvalidToolCall","message":"unsupported top-level tool \"python\""}}}`.
- **Fausth 0.7.2:** `texts` placeholders are inserted unescaped (§8.2), so `{tool}`, `{reasons}` or `{parse_error}`
  inside the envelope break it as soon as a value holds `"`, `\` or a newline. The rebuild has the host give reasons
  and parse errors already JSON-escaped; the model's tool name in `unknown_tool` stays unescaped.
- **Proposal:** a placeholder form `{name:json}` in `texts`: the value written as the inside of a JSON string
  (`"`, `\` and control characters escaped as JSON does). Closed set of forms (only `json`), defined byte for byte.

## V2. A host-written text for arguments that aren't JSON (gap 6)

- **Vibe:** `tool arguments are not valid JSON (<serde_json's message>). Send the arguments as one JSON object that
  matches the tool's input schema.` plus ` The arguments end early; …` only when serde's message starts with
  `EOF while parsing`.
- **Fausth 0.7.2:** `malformed_arguments` is one template with `{parse_error}`; a sentence that depends on the parse
  error can't be written. The rebuild's template is `…"message":"{parse_error}"}}}` and the host writes the whole
  message.
- **Proposal (pick one):** (a) the host MAY supply the whole `malformed_arguments` text, as it may supply the reasons
  of §8.1; or (b) a second template `malformed_arguments_eof` used when the response's `parse_error` marks the text
  as ending early (a boolean `truncated` on a malformed call, §14). (a) is smaller; (b) keeps the words in the file.

## V3. Compaction texts in the file, budget logic in the host (gap 8)

- **Vibe:** the Core's compaction chooses between an in-context and a standalone summary request, retries a cut-off
  summary, and rebuilds the context within a byte-estimate budget, degrading in-flight items to a reduced view
  (clipped, shape only, omitted). The rebuild ports it (`compaction.py`) and answers `replace_context` `messages`.
- **Fausth 0.7.2:** carries the result exactly (kept items by index, new user messages); no change needed for the
  tokens. The texts (instruction, standalone system prompt, continuation and reduced-view messages) sit in the host
  module today (NOTES "For the user" 1).
- **Proposal:** none for the spec. A convention for compaction handlers: every text the model reads comes from the
  hook's `with` (as Kimi Code's and Qwen Code's rebuilds do), the binding holds only the algorithm.

## V4. Reasoning that is logged but not sent back, per response (gap 3)

- **Vibe:** sends earlier reasoning back as `reasoning_content` only for replies that streamed it under the
  provider's configured field; reasoning under another key (vLLM's `reasoning`) is dropped from the history.
- **Fausth 0.7.2:** `reasoning_replay` is per adapter (`none`, `turn`, `all`), not per response; the rebuild's wire
  keeps a note per reply and leaves the reasoning out.
- **Proposal:** a response member `reasoning_replay: false` (§14): logged as `reasoning` like any, never rendered back
  (§9). Hermes and Aider's LiteLLM have the same asymmetry (a key the client doesn't read).

## Not proposed

- The body's writer (Python's default separators) and headers (`x-affinity`): the wire's, as for every entry.
- Tool results saved to files with an excerpt and an inferred type, and `run_typescript`'s sandbox: the environment's
  tools, not the harness file's (Fausth §3.4: code-executing tools are opaque).
