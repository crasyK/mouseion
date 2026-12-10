# Prospero 0.24.0: compaction

Prospero compacts only when it knows the model's context length (from `[model] context`, or a listing it can read)
and a request would pass a share of it. With the proxy's OpenRouter listing and no `context` in prospero.ini (as
recorded) the context is unknown, so no compaction happens and no step budget applies (a warning at 200 steps).
Not ported; a recording that compacts would fail the replay at that request.
