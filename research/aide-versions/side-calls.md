# AIDE ML 0.2.2: side calls, retries, probes

Besides the code and review requests (`tree-search.md`), AIDE makes these requests.

## Retries of the same request (backoff)

`backend.utils.backoff_create` is wrapped in `backoff.on_predicate(backoff.expo, max_value=60, factor=1.5)`: it
retries while the result is falsy, **with no limit on tries or time**. A call that raises one of
`RateLimitError` (429), `APIConnectionError`, `APITimeoutError` (600 s read timeout) or `InternalServerError`
(≥ 500) returns `False`, so the **same body** goes again after a jittered wait (full jitter, `random.uniform` on
the global generator, up to 1.5·2ⁿ s capped at 60). The SDK itself doesn't retry (`max_retries=0`). On the wire:
identical bodies back to back; in the copy: `run.py`'s model stub resends while the recording shows a retried
status (`wire.retried`) and checks each resend is the same request.

## The tool fallback

A `BadRequestError` (400) whose `str(e).lower()` contains `"function calling"` or `"tools"` makes AIDE send the
same request **again without `tools` and `tool_choice`** (only possible for a review). The answer is then text, so
the review fails with `TypeError` (string indices) and the run dies. Any other 4xx (401, 404, a 400 without those
words) is raised and kills the process. The copy follows both (`wire.falls_back`, `status_error` builds the SDK's
message form: `Error code: 400 - {body}`); the `retry` scenario checks it.

## The final report (off in the run, and it must be)

With `generate_report: True` (the default) `run.py` ends with `journal2report(journal, task_desc, cfg.report)`:
one request with the whole journal to `report.model` (default **`gpt-4.1`**) with `max_tokens=4096` and `report.temp` 1.0.
Because the name starts with `gpt-`, `backend_openai` sends it to the **Responses API on its hard-coded
`https://api.openai.com/v1` client with `OPENAI_API_KEY`**, so in our run the proxy's key would go to OpenAI. The
probe (`report_probe.py`, sockets blocked) saw two `POST https://api.openai.com/v1/responses` (one per backoff try
before the probe stopped it). With `report.model=kit.glm-5.3-flash` the chat path gets `max_output_tokens` and the
SDK raises `TypeError: Completions.create() got an unexpected keyword argument 'max_output_tokens'` before sending,
so the run would end in an exception after its last step. Hence `generate_report=False` in `record-aide.sh` (NOTES.md,
"For the user").

## What AIDE doesn't send

No model list, no token count, no title, no summary, no version check, no telemetry (Weave/W&B are optional and off),
no keyless requests. `coolname` and `rich` work offline. The only process that talks to the endpoint is AIDE's own;
the sandbox's child processes run model-written code, which **could** open connections (it has the network and the
key in its environment, as the agent's tools have in a Harbor run): the recording would show any request to the
proxy; requests elsewhere aren't seen.
