# DB-GPT: versions and the path rebuilt

DB-GPT (github.com/eosphoros-ai/DB-GPT, MIT, Copyright (c) 2023 magic.chen) is an AI-native data app framework: a
web server with chat modes, AWEL workflows, RAG and agents. Its 0.8 line's headline is the "agentic data assistant",
a ReAct agent over a selected datasource with native function calling, sub-agents and report tooling.

## Pin

| | |
|---|---|
| Release | **v0.8.3**, GitHub tag `v0.8.3`, commit `547882b84b15b32b2894f1bccc6bfb535b7b70c3`, 2026-11-17 (the latest release on 2026-12-10) |
| Archive | `https://github.com/eosphoros-ai/DB-GPT/archive/refs/tags/v0.8.3.tar.gz`, sha256 `98dc6cda3dfaf40e573f7c8e26b316b6e394b95208b811990752a48c424a17c4` |
| PyPI | only 0.8.2 (`dbgpt-app` and the other packages, 2026-08-26): 0.8.3 is installed from the tag with its `uv.lock` |
| Install | `uv sync --frozen --all-packages --no-dev --extra base --extra proxy_openai --extra rag --extra storage_chromadb --extra dbgpts` (uv 0.11.29, Python 3.11), then `dbgpt setup --profile openai` writes `~/.dbgpt/configs/openai.toml` |
| SDK | openai 1.74.0 (`AsyncOpenAI`), httpx from the lock |

## The path

`POST /api/v1/chat/react-agent` (`packages/dbgpt-app/src/dbgpt_app/openapi/api_v1/agentic_data_api.py`,
`_react_agent_stream_impl`, lines 2048–5096) with the body the web UI sends (`web/pages/index.tsx`):
`chat_mode: chat_react_agent`, `temperature: 0.6`, `max_new_tokens: 8000`, `ext_info: {locale: en, database_name,
database_type: sqlite}`. No skill, no file, no knowledge space: the "full prompt with all tools" branch.

- The agent: `ToolCallingReActAgent` (`dbgpt/agent/expand/tool_calling_agent.py`), `max_retry_count=60`,
  `max_timeout=900` s, `AgentContext(enable_context_management=True, enable_native_function_calling=True,
  max_new_tokens=max(8000, 16384))`; parallel execution and error classification off.
- Memory: `AgentMemory` → `ShortTermMemory(buffer_size=5)` of `StructuredAgentMemoryFragment`s (memory.md).
- Tools: a ToolPack of 33 (`tools-0.8.3.json`), sub-agent dispatch (`dispatch_parallel_tasks`, at most 3) and the
  report sub-agent (`generate_report`) among them; `question` blocks until the user answers (the launcher rejects).
- Dashboard mode (a creation request or "dashboard"/"看板" words with "create/build/…") switches prompt and agent; no
  BIRD question triggers it, and the copy doesn't rebuild it.

## Files here

- `prompt-assembly.md`: the system prompt and its one variable part; `system-prompt-0.8.3.txt` (superhero's).
- `request-assembly.md`: messages per round, the body, the stream reader, retries; `example-request-0.8.3.json`.
- `tool-results.md`: run_tool, sql_query, terminate, failures, the text ReAct path.
- `memory.md`: fragments, rendering, snapshot paths, the five-fragment window.
- `compaction.md`: the ContextManager's layers and why BIRD stays in the normal state.
- `side-calls.md`: the datasource summaries' embedding requests.
- `world.md`: what the launcher logs.
