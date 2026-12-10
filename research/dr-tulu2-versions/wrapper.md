# The wrapper: drtulu_run.py (runs/2026-12-10-dr-tulu2-rec1/)

`drtulu_run.py` runs DR Tulu's own `drtulu2.eval.generate.main()` in the image's environment (`/opt/eval/bin/python`)
with four changes, all outside DR Tulu's files:

1. **The client swap** (`request-assembly.md`): `generate.TrainClientConfig` is replaced by a function that returns
   prime-rl's `EvalClientConfig` with the same base URL and key variable, so prime-rl builds Verifiers' Chat
   Completions client instead of the token client OpenRouter can't serve.
2. **A model URL with a path:** `generate.server_root` strips only a trailing `/`, so `http://proxy:8789/r/<trial>`
   keeps its `/r/<trial>` (the proxy's recording id); `/v1` is appended as before.
3. **The tool budget:** a copy of `configs/browsecomp-plus.json` with `max_tool_calls` 20 and `max_turns` 21 (the
   environment constructor's own default; the config's 150/151 would cost several dollars per question). The
   system prompt still says 150.
4. **The world log:** a `start` line (argv, versions, the question's sha256, the settings) and an `end` line in
   `$MOUSEION_WORLD_LOG`; `sitecustomize.py` logs the asset store's `uuid4` draws.

It writes the question as `/out/question.jsonl` and calls `main()` with `--benchmark browsecomp-plus --questions …
--output /out/run --model … --model-url … --search-url … --concurrency 1`.
