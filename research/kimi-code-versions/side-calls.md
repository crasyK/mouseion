# Kimi Code 2.2.0: side calls and other requests

Source: tag `@moonshot-ai/kimi-code@2.2.0`, the offline captures, the board's thread view
(`../board-trajectories/threads/README.md`: "No title or other side calls").

## 1. To the model endpoint

| Request | When | Shape |
|---|---|---|
| **Subagents** (`Agent`, `AgentSwarm`) | when the model delegates (board: 6.4% of trials; AgentSwarm up to 77 at once) | a same-process loop with its own context and wire file; system prompt = `system.md` with the subagent role prefix ("You are now running as a subagent. …") and the profile's tool set (`agent`, `coder`, `explore`); the parent waits (blocking) unless backgrounded. Board: fresh 8–10k-token threads |
| **Compaction summary** (`compaction.md`) | at the trigger or after a context-overflow error | the main conversation + an instruction user message, `max_tokens` set |
| Length-stop re-send | after `finish_reason: length` | the identical request again (board) |

That is all: the only `requestKind` other than the loop in the source is `full_compaction`.

## 2. Not sent in a Harbor run

- **Session title** (`sessionTitleService`): only for Kimi's own OAuth provider (`fetchChatTitle` to Moonshot's tools
  endpoint); an environment-defined OpenAI model has none, so no title request.
- **Telemetry:** off (`KIMI_DISABLE_TELEMETRY=true` from Harbor).
- **Auto-update check:** off (`KIMI_CODE_NO_AUTO_UPDATE=true`).
- No `/models` listing, no probes: the offline capture saw exactly one request (the chat call), no blocked
  connection attempts.

## 3. Tools that reach other hosts

`FetchURL` fetches the URL from the container (and is timed); `WebSearch` is not declared for this provider. MCP
servers are configured only if Harbor passes them.

## 4. For the recording

Every request is `POST <base>/chat/completions`; nothing follows the last reply (the process exits after the turn),
so no post-exit wait is needed. Subagent requests interleave with the main thread's only when backgrounded.
