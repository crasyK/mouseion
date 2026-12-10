# Vanna 2.0.2: the system prompt

`Agent._send_message` builds it once per question (`send_message` call), before the first request of that
conversation, and keeps it for every request of the question:

1. `DefaultSystemPromptBuilder().build_system_prompt(user, tool_schemas)` (`core/system_prompt/default.py`): no base
   prompt, so the default text:
   - `You are Vanna, an AI data analyst assistant created to help users with data analysis tasks. Today's date is
     {datetime.now().strftime("%Y-%m-%d")}.`, the response guidelines, `You have access to the following tools:
     <names, ", "-joined>` (the user's tools in registry order);
   - a MEMORY SYSTEM section when `search_saved_correct_tool_uses`, `save_question_tool_args` or `save_text_memory` is
     among them: the tool-usage workflow (search before, save after, an example) and, with `save_text_memory`, a
     text-memory part;
   - with any memory tool, every empty string of the parts list is dropped before `"\n".join` (so "Response
     Guidelines:" follows the first line directly, while the `\n` prefixes of later parts stay).
2. `DefaultLlmContextEnhancer(agent_memory).enhance_system_prompt(prompt, message, user)`: searches
   `agent_memory.search_text_memories(query=message, limit=5)` (threshold 0.7) and appends `## Relevant Context from
   Memory` with each match. The quickstart registers no `save_text_memory` tool, so DemoAgentMemory holds no text
   memories and nothing is ever appended (`memory.md`).

Host values: only the date (`${DATE}`, Fausth's standard one: local `YYYY-MM-DD`; Vanna reads it per question, and
each question is one Fausth run). The user's groups decide the tool list and so the prompt: the notebook's admin gets
all four tools (`system-prompt-2.0.2.txt`, `${DATE}` for the date); a `user` would get three, no save tool, and the
prompt would lose the "AFTER successfully executing …" bullet and the save line of the example (not recorded; the
runs ask as admin, the notebook's first user).

The prompt names "calculator" among the tools to search before; the quickstart has none (Vanna's text as it is).
