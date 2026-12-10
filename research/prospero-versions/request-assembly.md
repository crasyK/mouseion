# Prospero 0.24.0: requests

**Order:** `GET <base>/models` once (discover: the model list), then `POST <base>/chat/completions` per step.

**Headers:** `Connection: close`, `Authorization: Bearer <key>`, `User-Agent: prospero/0.24.0`,
`Accept: text/event-stream`, `Content-Type: application/json`, Content-Length (no chunking).

**Body** (`provider.cpp` encodechat), key order: `model`, `messages`, `tools`, `stream: true`,
`stream_options: {include_usage: true}`, then the effort. With `[model …] effort = high` and
`effort_as = reasoning.effort` it is `"reasoning":{"effort":"high"}` (else `reasoning_effort`). No temperature, no
max tokens. JSON compact, non-ASCII raw (no `\u` escapes), a lone surrogate written as U+FFFD; integral numbers as
integers.

**Messages:** system, user (the task), then per step:
- assistant `{"role":"assistant","content":<text or "">,"reasoning_content":<reasoning, only if non-empty>,
  "tool_calls":[…]?}`; reasoning goes back on every later request (it is not dropped);
- one `{"role":"tool","tool_call_id","content"}` per call, in call order;
- nudges and notices as user messages of their own, after the tool messages.

**Arguments sent back** (wireargs): the model's own text when it is a JSON object; otherwise the repaired object
written compactly (a string holding an object, raw control characters escaped, one bracket missing or extra at the
end), or `{}` when it can't be repaired.

**Call ids:** sanitized to `[A-Za-z0-9_-]`, at most 64; a missing id becomes `call_<turn>_<step>_<n>`; a duplicate
gets `_dup2`, `_dup3`.

**Streaming:** reasoning per chunk from the first non-empty of `reasoning_content`, `reasoning`, `reasoning_text`;
OpenRouter's `reasoning_details` is never read or sent back. Tool-call fragments by `index`. Usage from the last
chunk.

`example-request-0.24.0.json` is one whole body (a capture: AGENTS.md, a shell call whose timeout came as a string).
