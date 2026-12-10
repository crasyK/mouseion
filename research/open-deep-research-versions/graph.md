# The graph: a supervisor delegating to parallel researchers

ODR 1b7d2e80db9f, `src/open_deep_research/deep_researcher.py`. The pattern Mouseion hasn't had before: **one model
call site per stage, each with its own messages, prompt, tools and token budget, and a supervisor whose tool runs a
whole sub-agent per call, several at once.** Every stage uses the same configurable model
(`init_chat_model(configurable_fields=("model", "max_tokens", "api_key"))`), set per stage with `with_config`.

```
START → clarify_with_user ──(allow_clarification false: goto)──→ write_research_brief
      → research_supervisor (subgraph)                                     ┐
            supervisor ⇄ supervisor_tools                                  │ notes = tool messages' contents
               └ ConductResearch × k  →  researcher_subgraph × k (asyncio.gather)
                      researcher ⇄ researcher_tools → compress_research    │
      → final_report_generation → END                                       ┘
```

## Stages

| Stage | Node | Messages sent | Tools | max_tokens | Retry around the call |
|---|---|---|---|---|---|
| clarify (off in the run) | `clarify_with_user` | one user message: `clarify_with_user_instructions` (messages as a buffer, date) | structured output `ClarifyWithUser` | research 10000 | `with_retry(3)` |
| brief | `write_research_brief` | one user message: `transform_messages_into_research_topic_prompt` (messages buffer, date) | structured output `ResearchQuestion` | 10000 | `with_retry(3)` |
| supervisor | `supervisor` | system `lead_researcher_prompt` (date, max units, max iterations), user = the brief, then its own turns and tool results | `ConductResearch`, `ResearchComplete`, `think_tool` | 10000 | `with_retry(3)` |
| researcher | `researcher` | system `research_system_prompt` (mcp_prompt, date), user = the topic, then its turns and results | `ResearchComplete`, `think_tool`, the MCP tools | 10000 | `with_retry(3)` |
| compression | `compress_research` | system `compress_research_system_prompt` (date), the researcher's messages, user `compress_research_simple_human_message` | none | compression 8192 | its own loop, 3 attempts (`compaction.md`) |
| report | `final_report_generation` | one user message: `final_report_generation_prompt` (brief, messages buffer, findings, date) | none | 10000 | its own loop for token limits only |

Under all of them the OpenAI SDK retries a failed request twice (`request-assembly.md`).

## The brief

`write_research_brief` asks `with_structured_output(ResearchQuestion)` (one field, `research_brief`) and then
**starts the supervisor's conversation itself**: `supervisor_messages = [System(lead_researcher_prompt),
Human(research_brief)]`. The original question never reaches the supervisor except through the brief.

## The supervisor's loop

`supervisor` calls the model with `supervisor_messages` and increments `research_iterations`. `supervisor_tools`
then decides, **before running any call**:

1. `research_iterations > max_researcher_iterations` → END of the subgraph;
2. the reply has no tool calls → END;
3. any call is `ResearchComplete` → END (the reply's other calls never run, and get no result).

Otherwise every `think_tool` call gets `Reflection recorded: <reflection>`; the `ConductResearch` calls are split
into the first `max_concurrent_research_units` (run) and the rest (each answered with the overflow error); the run
ones go to `researcher_subgraph.ainvoke` all at once with `asyncio.gather`. The tool messages are appended **think
first, then the run research in call order, then the overflow errors**, which isn't the reply's call order
(`request-assembly.md`). A call of any other name gets no tool message at all. Then back to `supervisor`.

If anything in step 2 raises (a researcher's exception, a KeyError for a missing argument), the `except` checks
`is_token_limit_exceeded(...) or True` and ends the research phase with the notes so far: **any error ends research
and goes to the report**. The other researchers in the same `gather` are not cancelled; their requests continue in
the background while the report is written (not covered: NOTES.md gap 13).

**Notes** (`get_notes_from_tool_calls`): the contents of every tool message in `supervisor_messages`, in message
order: reflections, compressed research and overflow errors alike. They become the report's `findings`, joined by
`"\n"`.

## The researcher

A subgraph with its own state (`researcher_messages`, `tool_call_iterations`, `research_topic`). `researcher` binds
`[ResearchComplete, think_tool] + MCP tools` (the MCP client is built and `get_tools()` called on **every step**,
twice, so every step opens MCP sessions and lists tools: `world.md`), calls the model, increments
`tool_call_iterations`. `researcher_tools`:

- a reply without calls (and no provider-native search) → `compress_research`;
- otherwise every call runs at once (`asyncio.gather` of `execute_tool_safely`): an unknown tool name raises
  KeyError (which ends the whole research phase, above); a tool's exception becomes `Error executing tool: <e>`;
- then, if `tool_call_iterations >= max_react_tool_calls` or a `ResearchComplete` was called → `compress_research`,
  else back to `researcher`.

`ResearchComplete` runs like any tool (its result is `""`) before the exit check, so its tool message is in the
history the compression sees.

## The compression

`compress_research` appends `Human(compress_research_simple_human_message)` to the researcher's messages and sends
`[System(compress prompt)] + messages` without tools. Its text is the researcher's result: the supervisor's
`ConductResearch` tool message. Three failures give `Error synthesizing research report: Maximum retries exceeded`.

## The report

`final_report_generation` formats one prompt with the brief, `get_buffer_string(messages)` (the user's messages:
`Human: <question>`), the findings and the date, and sends it as the only (user) message. Token-limit errors truncate
the findings for models in `MODEL_TOKEN_LIMITS` and give up with a fixed text for others (the kit model):
`compaction.md`. Any other error returns `Error generating final report: <e>`. The graph returns `final_report`.

## Limits in the run

| Limit | Value | Effect |
|---|---|---|
| `max_researcher_iterations` | 3 | at most 3 supervisor replies run tools; the 4th reply ends (exit 1) |
| `max_concurrent_research_units` | 3 | per supervisor reply: 3 researchers, the rest get the overflow error |
| `max_react_tool_calls` | 5 | a researcher's 5th reply with calls is its last |
| `max_structured_output_retries` | 3 | the brief's `with_retry` attempts |

Upper bound on model requests (no retries): 1 brief + 4 supervisor + 3 × 3 researchers × (5 + 1 compression) + 1
report = 60; a typical run sends 15–40.
