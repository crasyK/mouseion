# Trae Agent (e839e55): compaction

**None.** The history grows by every step's reply and results until the run ends (`task_done`, 200 steps, an error).
No token counting, no trimming, no summarising, no output cap on `bash` (only `view` cuts file text at 16,000
characters). A context-length error from the provider is an exception like any other: retried up to `max_retries`
times with the identical body, then the run ends.
