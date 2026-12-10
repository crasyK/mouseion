# Request assembly (runtime/node/agent/providers/openai_provider.py, runtime/node/executor/agent_executor.py)

## Endpoint and body

`provider: openai` builds an `openai.OpenAI(base_url=${BASE_URL}, api_key=${API_KEY})` client (SDK 2.26.0) and calls
the **Responses API**: `POST <BASE_URL>/responses`, not streamed (`call_model`: `client.responses.create(**payload)`;
the provider's `protocol` isn't set and the client has `.responses`). If that call raises anything, it builds a chat
payload and calls `chat.completions.create` instead (not covered: no recording has it).

`_build_request_payload` with the node's `params` (ChatDev_v1: none): `model`, `input` (the timeline), `temperature`
0.7, `timeout` 300 (an SDK option, not sent), `tools` (ToolSpec.to_openai_dict: `{type: function, name, description,
parameters}`), `tool_choice: "auto"` when there are tools. The SDK writes the body with `openapi_dumps` (compact, raw
UTF-8) in `responses.create`'s keyword order:

    {"input":[...],"model":"z-ai/glm-5.3-flash","temperature":0.7,"tool_choice":"auto","tools":[...]}

No output limit, no reasoning setting, no `store`, no `instructions`, no `previous_response_id`: the whole timeline is
sent each time. `example-request-2.2.0.json` is one from inside a tool loop.

## The timeline

`_build_initial_timeline`: the conversation's messages (system: the role; then the node's input queue), each as
`{"role", "content": [{"type": "input_text" | "output_text", "text"}]}` (`output_text` for an assistant message; an
empty message gets one empty block; `name` and `tool_call_id` when set, never in ChatDev_v1). Then, per round of the
tool loop, `_append_response_output`: **every output item of the response as the SDK parsed it**, dumped back with
pydantic's `model_dump(exclude_unset=True)`, so in the SDK models' field order and with only the members the answer
had (`wire.FIELDS`), reasoning items included; and per call `{"type": "function_call_output", "call_id", "output":
[{"type": "input_text", "text": <result>}]}`.

So **ChatDev sends reasoning back**: a reasoning item with its `content` (`reasoning_text`) goes back in the next
request of the same tool loop. Through Mouseion's proxy, which translates Responses to Chat Completions for
OpenRouter, it becomes the assistant message's `reasoning_content` (`proxy/recorder.py`, `responses_to_chat`). It is
dropped between node executions: an agent's next execution starts from messages (`graph.md`), not from items.

## The answer (`_deserialize_response`)

The `message` items' `output_text` parts become the reply's text blocks (`_extract_fallback_text` if none); each
`function_call` item a call `{id: call_id, name, arguments}`. The reply message keeps no reasoning.

## Retries and failures

`_execute_with_retry`: tenacity, up to 5 attempts, random exponential wait (1–6 s), on the provider's retryable
errors (timeouts, connection errors, 429, 5xx); the SDK itself retries twice first (`max_retries` 2). A node whose call
still fails gets the output `Error calling model <model>: <error>\n\nOriginal input: <first 200 characters>...` and the
graph goes on. None of this is covered by the copy: a non-200 answer in a recording ends the replay with a note.
