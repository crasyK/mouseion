# Side calls and retries

ODR has no title, summary or classifier side calls in the run's configuration. What exists besides the main stages:

| Call | When | In the run |
|---|---|---|
| clarification (`clarify_with_user`) | first node, when `allow_clarification` | **off** (`allow_clarification: false`, as ODR's own evaluation sets it). On: one structured request (`ClarifyWithUser`: `need_clarification`, `question`, `verification`); a "no" goes on to the brief with the `verification` text as an AI message in `messages` (so `MESSAGES` would hold it too); a "yes" ends the graph with the question. Researched in the static check's `clarify` scenario (8 requests); `clarify.yaml` not built |
| webpage summarization (`summarization_model`) | Tavily search results only (`summarize_webpage`) | never: `search_api: none` |
| the brief's structured-output retry | the brief's answer isn't `ResearchQuestion` JSON | `with_retry` sends the same request again, up to 3 attempts; then the graph raises and the run ends with an error (the copy: `odr_structured` handler) |

## Retries

`request-assembly.md` ("Retries per stage"). In replay, the copy treats a recorded failure by the stage's rule:
the brief, supervisor and researcher re-send the same body until a 200 (the SDK's and `with_retry`'s re-sends look
the same on the wire); compression and the report hand the SDK's final failure (after its 3 sends) to their
`post_response` hooks, which decide like ODR's loops.

## Errors that end things

| Error | ODR | The copy |
|---|---|---|
| the brief fails 3 times | the graph raises: no report, the world log's `end.error` | the run ends `infra_failure`; matched against the world log |
| a researcher raises (unknown tool, 9 failed sends) | research ends, the report is written from the notes so far | not covered (gaps 12, 13) |
| a compression fails 3 times | its text is the error string; research continues | `odr_compress_retry` |
| the report fails | `Error generating final report: …` as the report; no exception | `odr_report_failed` |
