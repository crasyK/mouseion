# DeerFlow 2.2.0: research notes

DeerFlow 2.0 (ByteDance), github.com/bytedance/deer-flow, tag `v2.2.0` = `58fc5bd5b8e6ea46538e9481ba06ca2a46e14e2a`,
released 2026-11-04, MIT. Python, LangGraph/LangChain (`langchain.agents.create_agent` with a middleware stack). Pinned
for specialized round 3 (decision 39). Read at the tag with its backend's `uv.lock` (langchain 1.3.14, langchain-core
1.4.9, langchain-openai 1.2.1, langchain-deepseek 1.0.1, langgraph 1.2.9, openai 2.32.0).

## Files here

| File | What |
|---|---|
| `system-prompt-2.2.0.txt` | the lead agent's system prompt as sent with the example config (its date line made a placeholder by `build_yaml.py`) |
| `tools-2.2.0.json` | the 15 tools as sent |
| `summary-prompt.txt` | LangChain 1.3.14's `DEFAULT_SUMMARY_PROMPT` (DeerFlow's `summarization.prompt` is null) |
| `example-request-2.2.0.json` | a first request as recorded |
| `skills/public/<skill>/SKILL.md` | DeerFlow's shipped skill files a recording read, unchanged (MIT): `deep-research` |

## How a run is driven

The README's embedded client: `DeerFlowClient(config_path).stream(question, thread_id=…)`; one lead agent (subagents and
plan mode off by the client's defaults), `recursion_limit` 100 from `config.example.yaml` (the web UI sends
1000). The middleware order, read off `create_agent`: InputSanitization, KnowledgeScope, ToolOutputBudget,
ToolResultSanitization, ThreadData, Uploads, Sandbox, DanglingToolCall, LLMErrorHandling, ToolReceipt,
ArtifactResolution, SandboxAudit, ReadBeforeWrite, ToolErrorHandling, ArtifactCapture, DynamicContext,
SkillActivation, DurableContext, DeerFlowSummarization, TokenUsage, Title, Memory, ViewImage,
SystemMessageCoalescing, LoopDetection, ModelContentCompatibility, TerminalResponse, ModelLengthFinishReason,
SafetyFinishReason, Clarification. With this stack LangGraph spends 6 super-steps before the first model call and 14
per call: the 7th call's step reaches 100.

## Prompt assembly

The system prompt is built per request from the agent's template, the enabled tools and skills; DynamicContext adds a
reminder (`<system-reminder><current_date>…`) as a system message whose id is the question's base id (the question
becomes `<id>__user`); SystemMessageCoalescing folds both into one system message. The question is framed by
InputSanitization and named `user-input` by ThreadData.

## Request assembly

PatchedChatDeepSeek (langchain-deepseek over langchain-openai), streamed. Body keys: `messages, model, max_tokens,
reasoning_effort, stream, temperature, tools, top_p, tool_stream, thinking` (compact JSON, `ensure_ascii=False`); the
GLM profile gives `max_tokens` 131072, `temperature` 1.0, `top_p` 0.95, effort high, `thinking {type: enabled,
clear_thinking: true}`, `tool_stream: true`. Assistant turns carry `reasoning_content` ("" beside calls when none);
arguments are `json.dumps(args, ensure_ascii=False)`. Stream chunks merge as LangChain's `merge_dicts`.

## Tool results

- `web_search` (SearXNG provider): pages `/search?q=…&format=json&language=auto&pageno=N` until 5 results or an empty
  page; answers `json.dumps([{title, url, snippet}], indent=2, ensure_ascii=False)`.
- `web_fetch` (Jina): with no egress, `Error: Request to Jina API failed: ConnectError: <gaierror>`.
- Sanitization of web results (blocked tags, boundary tokens) before the budget.
- ToolOutputBudget: over 12000 characters a result goes to `/mnt/user-data/outputs/.tool-results/<tool>-<sha256(len(id)
  as 8 bytes BE + id + content)>.txt`; the model sees a preview (head 2000, tail 1000, `tool_output_synopsis.py`).
  `read_file` is exempt (its own limit 50000).
- Artifacts: paths under `/mnt/user-data/` and remote URLs with file extensions in tool results become handles
  `art_` + sha256(`thread:tool_call_id:call_index:ordinal:occurrence_id`)[:8] (occurrence id = the tool message's uuid4),
  listed newest first in the durable context, marked consumed once a call's arguments name them.

## Compaction and durable context

DeerFlowSummarization: trigger when `count_tokens_approximately` (chars/4 + 3 per message, scaled by the last reply's
total, factor in [1, 1.25]) over the state plus the summary reaches 32000 (or the provider's reported total, only for
`deepseek`); cut at `len − 10`, moved back so no call loses its results; the system messages, the reminder and the
latest question are kept. The summarized part is rendered with `get_buffer_string` (`Human:`/`AI:`/`Tool:`, calls
appended), chunked to 15564 tokens, and sent as one user message (`<existing_summary>` + `<new_messages>` in
LangChain's prompt) with no system prompt and no tools; the answer, stripped and bounded to 7782 tokens, becomes the
summary. DurableContext inserts `<durable_context_data>` (summary bounded to 6000 characters and HTML-escaped, then the
artifact registry) as a user message before the question and appends an authority contract to the system prompt.

## Memory, side calls

MemoryMiddleware queues an update after the run on a 30-second timer, which never fires in a one-shot embedded run
(the launcher exits when the stream ends): no memory request is sent.
The Title middleware names the thread from the question without a model call at these settings. No other side calls.
