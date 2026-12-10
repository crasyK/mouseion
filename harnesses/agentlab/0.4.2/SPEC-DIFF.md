# AgentLab 0.4.2: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

**The bytes match with 0.7.5 as is** (11 of 11 recordings and three PC scenarios byte-identical). GenericAgent has
the AIDE shape (a request rebuilt from state each step; AIDE's A2) plus a browser: the action is text the
environment executes, and the observation's serializer is harness code in a side Python.

## A1. A call extracted from text, logged as a call (gap 2)

- **AgentLab:** the model writes `<action>click('13')</action>`; the harness parses and validates it and the
  environment runs it. Its result comes back only as the next observation.
- **Fausth 0.7.5:** a call is a `tool_call` from the provider; the `post_response` handler can parse the text but
  can't turn it into a call, so the log shows a reply and then a new step, not "called `click`, got this".
- **Stand-in:** `Agent.on_reply` executes the action itself (the world log) and answers `retry`.
- **Proposal:** a `post_response` decision `call: {tool, input}` that the engine logs and runs as a tool call
  without adding a `tool_result` message to the context (`render: none`), so the next request is still the host's.
- **Recurs:** mini-swe-agent (a bash block), Aider (edit blocks), every "action as text" harness.
- **In 0.7.7** (the user's decision 41): `call: {tool, input}` on a `post_response` decision (spec §5.4). `al_reply`
  answers `retry` with a call of `act` (declared, `offered: false`); the engine logs it in the hook entry and logs
  the binding's `tool_result`, renders nothing (the next step's message replaces the context), and the next `step`
  hook ends the run once the episode is done (it ended at the reply's hook before). 11 of 11 recordings as expected.

## A2. A placeholder repeated over a list (gap 3)

- **AgentLab:** the history is one `## step i\n\n<action>\n…\n</action>\n` block per earlier action.
- **Fausth 0.7.5:** a placeholder takes one string.
- **Stand-in:** the host renders the list (`texts.STEP`) into `${HISTORY}`.
- **Proposal:** a line block `${each ACTIONS as a, i}` … `${end}` over a host value that is a list, with
  `${a}`/`${i}` inside.

## A3. A slot that keeps its empty line (gap 4)

- **AgentLab:** an empty AXTree leaves `## AXTree:` followed by an empty line.
- **Fausth 0.7.5:** a line whose only content is an empty placeholder is dropped.
- **Stand-in:** none needed on MiniWoB (never empty); a replay would catch it.
- **Proposal:** a keep-line marker (`${AXTREE!}` or `${keep AXTREE}`) for slots whose emptiness is part of the text.

## A4. Wire extras (gap 8, note only)

`"log_probs": null` on the kept assistant message, a parts list for every user message, `logprobs: false` and `n: 1`
in the body. The wire writes them; no spec change proposed unless another entry needs them.

## A5. Token-budgeted shrinking of host values (gap 7)

- **AgentLab:** `fit_tokens` shrinks the history and the observation until the prompt fits 40,000 cl100k tokens.
- **Fausth 0.7.5:** a `tokens` bound exists for compaction triggers, not for trimming a value.
- **Stand-in:** the runner stops if a prompt might need it; not reached.
- **Proposal:** only if a recording reaches it: a `fit: {tokens, counter, shrink: [VALUE, …]}` on a hook's `with`,
  or leave it host code (the policy is AgentLab's own).
