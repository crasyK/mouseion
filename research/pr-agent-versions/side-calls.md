# PR-Agent 0.51.0: side calls

- **LiteLLM's model price list:** on import LiteLLM fetches `model_prices_and_context_window.json` from GitHub
  unless `LITELLM_LOCAL_MODEL_COST_MAP=True`. The launcher sets it (the sandbox has no egress; the bundled copy is
  used). Not a model request.
- **tiktoken files:** PR-Agent points tiktoken at LiteLLM's bundled encodings (`token_handler.py`,
  `_use_bundled_tiktoken_files`); no download.
- No other request: the static check counted 0 socket attempts besides the model endpoint.
