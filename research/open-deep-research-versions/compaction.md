# Token-limit handling (ODR's "compaction")

ODR has no summarising compaction of a running conversation. Three things keep contexts in bounds:

1. **Compression is structural.** Each researcher's whole conversation is reduced to one compressed text before it
   reaches the supervisor, and the supervisor's conversation only ever holds those texts.
2. **Compression's own retry** (`compress_research`): on an error, `synthesis_attempts += 1`; if
   `is_token_limit_exceeded(e, research_model)` the researcher's messages are cut by `remove_up_to_last_ai_message`
   (everything from the last AI message on is dropped, which includes the compress instruction appended just before:
   the next attempt sends **no** final user instruction), then it tries again; other errors retry unchanged. After 3
   attempts: `Error synthesizing research report: Maximum retries exceeded`.
3. **The report's truncation** (`final_report_generation`): on a token-limit error, the findings are cut to
   `4 × model_token_limit` characters (then 10% less per retry, 3 retries) when the model is in `MODEL_TOKEN_LIMITS`;
   for any other model (the kit model) the report is the fixed text `Error generating final report: Token limit
   exceeded, however, we could not determine the model's maximum context length. Please update the model map in
   deep_researcher/utils.py with this information. <e>` and no further request is sent.

`is_token_limit_exceeded` for an OpenAI model: a `BadRequestError` whose text contains `token`, `context`,
`length`, `maximum context` or `reduce`, or an API error whose `code` is `context_length_exceeded` or whose `type` is
`invalid_request_error` (`wire.token_limit`). `str(e)` is the SDK's `Error code: <status> - <parsed body>`
(`wire.status_error`).

The supervisor and the researchers have no token-limit handling of their own: an overflowing request fails (9
sends), and the exception ends the research phase.

In the copy: the compression's retry is `compress.yaml`'s `post_response` hook (`odr_compress_retry`: `retry` with
`replace_context` keeping the messages before the last assistant one); the report's fixed text is
`odr_report_failed`. Static check scenario `overflow` (a 400 `context_length_exceeded` on a compression and on the
report).
