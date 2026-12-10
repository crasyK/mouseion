# Mistral Vibe 3.1.5: tool results

Every tool result goes back as one `role: tool` message whose `content` is a string: **the tool's structured result
serialised as compact JSON with sorted keys** (`{"a":1,"b":2}`, no spaces; non-ASCII as is), or a plain string when the
tool returns text. The message also carries `name` (the tool) and `tool_call_id`. Observed:

| Tool | `content` |
|---|---|
| `bash` | `{"command":"ls -la","returncode":0,"stderr":"","stdout":"total 12\n…","timed_out":false,"was_truncated":false}`; a failing command: `"returncode":2` and its `stderr`; no shell state between calls ("Each bash call is a fresh subprocess"); `timeout_seconds` default 120, max 300 |
| `read_file` | `{"content":"hello\n","file_size_bytes":6,"lines_read":1,"next_offset":null,"offset":0,"path":"<absolute path>","returned_bytes":6,"total_lines":1,"was_truncated":false}` (relative paths resolved against the working directory) |
| `edit` | `{"file":"<absolute path>","lines_changed":1,"warnings":[]}` |
| `run_typescript` | the program's value, e.g. `2` (an embedded sandbox, no Node.js; it can call `tools.file_system.*`, `tools.process.*`, `tools.agents.*`, `tools.vibe.todo`) |
| unknown tool | `{"result":{"type":"error","error":{"name":"InvalidToolCall","message":"unsupported top-level tool \"python\""}}}` |
| unparseable arguments | `{"result":{"type":"error","error":{"name":"InvalidToolCall","message":"tool arguments are not valid JSON (EOF while parsing an object at line 1 column 16). Send the arguments as one JSON object that matches the tool's input schema. The arguments end early; if they were cut off, split long content into several smaller tool calls."}}}` (the message embeds serde_json's error text) |

Other tools (`write_file`, `todo`, `unified_harness_scratchpad`, `search_tool_functions`, `wait`, `skill`) return
their own JSON objects the same way (not exercised here). Schema violations and denied calls come back as the same
`{"result":{"type":"error","error":{…}}}` envelope.

## Large results: saved to a file, an excerpt in the context

A result whose serialisation exceeds **16,000 characters** (`settings.tools.large_output`; the Core's hard inline
limit is 25,000 tokens × 4 characters) is written to
`${VIBE_HOME}/logs/session/unified/<session id>/tool-results/<tool>-<call id>-<16 hex>.json`, and the model gets:

```text
<system>The tool output is large. To preserve your context window, it was saved to the file system under <path>.
Output size: 35021 characters
Max size before saving: 16000 characters
The excerpt below keeps about 8000 characters of the tool response: the start and end of each long text field, or of the whole response, with the middle omitted.</system>
<truncated-output>
{ …pretty-printed JSON with long fields cut in the middle… }
</truncated-output>
<output-type>
{ …a TypeScript-like type inferred from the JSON… }
</output-type>
<system>Remember: The full content was saved to <path>.
Read the JSON's inferred type definition from the <output-type> tag first. To see an omitted part, extract the field you need with `jq` and search or slice it with `grep`, or page through the file with `read_file` using `offset` and `limit`.</system>
```

The path holds the session id (random per run) and a 16-hex suffix (the same for the same call id and output across
runs, so derived from them); both are host values the replay takes from the recording. The excerpt is pretty-printed
(2-space indent), unlike inline results.

## Permissions

`--auto-approve` approves every call; nothing is denied under Harbor. Shell commands get `VIBE_SESSION=1` in their
environment.
