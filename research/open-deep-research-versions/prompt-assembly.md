# Prompt assembly

All texts are `str.format` templates in `src/open_deep_research/prompts.py`; nothing is read from files at run time.
`checks/build_yaml.py` formats each with a sentinel per value and writes the sentinels as Fausth host values, so the
five harness files are ODR's texts by construction (static check line 2).

| Stage | Template | Values | Sent as |
|---|---|---|---|
| clarify | `clarify_with_user_instructions` | `messages` (buffer), `date` | the only user message |
| brief | `transform_messages_into_research_topic_prompt` | `messages`, `date` | the only user message |
| supervisor | `lead_researcher_prompt` | `date`, `max_concurrent_research_units`, `max_researcher_iterations` | system; then the brief as the user message |
| researcher | `research_system_prompt` | `mcp_prompt` (`configurable.mcp_prompt or ""`), `date` | system; then the topic as the user message |
| compression | `compress_research_system_prompt` | `date` | system; the researcher's messages; then `compress_research_simple_human_message` (no values) as a user message |
| report | `final_report_generation_prompt` | `research_brief`, `messages`, `findings`, `date` | the only user message |

## The values

| Value (host value in the files) | ODR's source | In the run |
|---|---|---|
| `date` (`ODR_DATE`) | `get_today_str()`: `datetime.now().strftime("%a %b %-d, %Y")` | e.g. `Wed Dec 9, 2026`; read **per request** (a run crossing midnight changes it mid-run: the copy uses the world log's start date; gap 14) |
| `messages` (`MESSAGES`) | `get_buffer_string(state["messages"])` | `Human: <question>` (the only message, clarification off) |
| `max_concurrent_research_units`, `max_researcher_iterations` | configurable | `3`, `3` |
| `mcp_prompt` (`MCP_PROMPT`) | configurable | "" |
| `research_brief` (`RESEARCH_BRIEF`) | the brief's `ResearchQuestion.research_brief` | the model's text |
| `findings` (`FINDINGS`) | `"\n".join(get_notes_from_tool_calls(supervisor_messages))` | every supervisor tool message's content |

Fausth's standard `DATE` is `YYYY-MM-DD`, so ODR's form is its own host value `ODR_DATE`.

## The texts as sent

`system-prompt-1b7d2e8-{supervisor,researcher,compress}.txt` and `user-prompt-1b7d2e8-{brief,report,clarify,
compress-last}.txt` are from the static check's `main` and `clarify` scenarios (the scenario's question, topics
and findings). The supervisor's prompt tells the model to call `think_tool` before and after `ConductResearch`, to
use at most the unit limit in parallel and to stop after the iteration limit; the researcher's to use `think_tool`
after each search and stop after 2–3 searches for simple questions (5 for complex ones), which the
`max_react_tool_calls` limit backs.

No prompt contains a `$`, so the files need no `$${` escaping (`build_yaml.py` asserts it).
