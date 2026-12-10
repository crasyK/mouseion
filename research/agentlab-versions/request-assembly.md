# Request assembly

- **Client:** `openai.OpenAI(base_url=VLLM_API_URL, api_key=VLLM_API_KEY)` 1.109.1, `chat.completions.create`, not
  streamed. Body keys in this order: `messages`, `model`, `logprobs: false`, `max_completion_tokens: 16384`,
  `n: 1`, `temperature: 0.1`; compact JSON, `ensure_ascii=False` (httpx 0.29). See `example-request-0.4.2.json`.
- **Headers:** the SDK's `X-Stainless-*` set, `x-stainless-retry-count`, `x-stainless-read-timeout: 600`.
- **Parse retry** (`agentlab.llm.llm_utils.retry`, `n_retry=4`): the reply is parsed by `MainPrompt._parse_answer`
  (tags `think`, `action`; the action checked by the action set's pyparsing grammar). On a `ParseError` the reply is
  appended as `{"role":"assistant","content":…,"log_probs":null}` and the error text as a plain user message, and the
  grown request is sent again. After the 4th failure the step's action is `None` and the episode is truncated.
- **Transport retries:** the SDK retries twice (`x-stainless-retry-count` 1, 2); after that `ChatModel` catches the
  error, sleeps 60 s (`handle_error`) and calls again.
- **Reasoning:** OpenRouter returns `reasoning` / `reasoning_details`; AgentLab reads `content` only and never sends
  reasoning back. `content: null` crashes `retry` (a `TypeError` in the parser).
- **Budget:** `fit_tokens` counts the user parts' text in tiktoken cl100k against `max_prompt_tokens` = min(40 000,
  `max_input_tokens` 100 000) minus the system prompt (60 tokens + 1). Over budget, `MainPrompt.shrink()` shrinks the
  history and the observation (from the 10th call on, each visible shrinkable text loses 30% of its lines), up to
  20 rounds. MiniWoB pages never come near it.
