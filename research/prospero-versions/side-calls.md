# Prospero 0.24.0: requests besides the chat

- **`GET <base>/models`**, once before the first chat request (model discovery). Through the proxy it returns
  OpenRouter's whole list (~870 kB). Prospero reads ids and, for known kinds, the context length; for an OpenAI-kind
  endpoint it doesn't take OpenRouter's `context_length`, so the context stays unknown (see compaction.md).
- **No title request** in `prospero run`: the title is the prompt's start (`title` event `by: auto`). The GUI may ask
  the model for one; batch mode doesn't.
- Nothing after the last reply: the process exits when the turn ends.
