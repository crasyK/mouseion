# Mistral Vibe 3.1.5: compaction

The Rust Core compacts automatically (`harness/core/src/core/features/compaction/`); the thresholds come from the
Python completion profile (`mistralai_vibe_local_harness/vibe/completion_profile/bounds.py`).

## 1. When

- **Window:** the model's `max_context_length` from config, else the catalogue/known-model table, else **262,144
  tokens** with a `window_guessed` warning. `kit.glm-5.3-flash` is unknown, so 262,144 under Harbor.
- **Threshold:** `auto_compact_threshold` from config, else `min(256,000, window − 60,000)` moved into
  `[max(min(50,000, window/2), 10,000), window − min(24,000, ⌈window/4⌉)]`. For 262,144: **202,144 tokens**
  (range 50,000–238,144).
- **Check:** before each agent request the Core compares the size of the next request with the threshold: the
  provider's last reported input size (`usage.prompt_tokens` of the previous reply) plus an estimate of what was
  added since (serialized bytes ÷ 4), the estimate multiplied by a per-session factor `r` = reported ÷ estimated size of
  the last request, never below 1 (`overflow.rs`, `request_size.rs`). So KIT's usage chunk drives it.
- If KIT's real window for GLM-5.3-Flash is below ~202k, the provider refuses first; per the source, a
  `context_overflow` refusal raises `r` to at least window ÷ refused estimate and reruns the check, which then
  compacts.

## 2. The summary request: in context first

The same request as the next agent request would be (same system prompt, tools, `reasoning_effort`, temperature),
except:

- the result of the newest tool call is replaced by `<system>The result of this call is kept outside this summary
  request.</system>`;
- a user message is appended: `compaction-instruction-3.1.5.txt` ("CRITICAL: Respond with text only. Do NOT call any
  tools. … You are performing a CONTEXT CHECKPOINT COMPACTION. … Wrap the ENTIRE summary in <summary></summary> tags
  …").

The reply's `<summary>…</summary>` is the summary.

## 3. Fallback: a standalone summarizer

If the in-context request fails, returns an unusable summary (checked: a reply with a tool call) or cannot fit, a
second request goes out (`standalone.rs`): system
`compaction-standalone-system-3.1.5.txt` ("You are a dedicated conversation summarizer. …"), one user message with the
whole conversation rendered as a transcript (`<conversation_transcript>\nUserMessage: …\nAssistantMessage: …\nbash(
command="seq 10000 12400")\n<OK> <result>…`), **no tools, `reasoning_effort: "none"`**, same model and temperature,
streamed. (A configured `compaction_model` would take this route too.)

## 4. The context afterwards

```text
system      (unchanged)
user        "You are continuing a trajectory after a context compaction.\n\nHere are some of the most recent previous
             user messages, preserved verbatim where possible. Treat them as prior context, not as new requests.\n\n
             <previous_user_messages>"
user        <each earlier user message, verbatim, one message each>
user        "</previous_user_messages>\n\nHere is a summary of what has happened so far:\n\n<compaction_summary>\n
             <summary text>\n</compaction_summary>"
assistant   the in-flight reply (its reasoning and call)
tool        its real result
…           the turn continues
```

(`compaction-continuation-3.1.5.json` has the three user messages verbatim.) The tags around the model's summary are
stripped and the text re-wrapped in `<compaction_summary>`. The session journal starts a new generation; Harbor's
adapter would follow the chain of sessions for Vibe 2.x, which 3.1.5 no longer writes (`harbor.md` §4).

## 5. Verified how

Offline with the real program, the window set to 40,000 tokens in `config.toml` (`max_context_length`, threshold
then 20,000) so five tool results reached it; the mock's usage reported `len(body)/4` prompt tokens. Under Harbor's
config only the numbers differ.
