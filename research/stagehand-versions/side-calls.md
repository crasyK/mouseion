# Stagehand 4.5.0: side calls

None reach the model endpoint besides the primitives' calls (`request-assembly.md`). With a local browser and the
callback, the SDK and the extension call no Browserbase service (no API key; the cache, Model Gateway, search and
fetch add-ons are Browserbase's and off). The recordings hold only `POST /v1/chat/completions`. OpenTelemetry tracing
is off unless `telemetry.traces.endpoint` is set (it isn't).
