# MiniMax Code 0.7.10: tool results

From captures `m2`, `m4cmp`, `m5sub`, `m8a`; tool descriptions in `tools-0.7.10.json`; the bundle for caps.

## Seen

| Case | Tool message `content` |
|---|---|
| `read` of a 1-line file (`limit: 5`) | `     1→hello from a scratch file\n` (line number right-aligned in 6 columns, `→`, the line; trailing newline kept) |
| `read` again (`offset: 1`) | the same text (no dedup) |
| `bash` `echo hi` | `hi\n` (stdout as is; no exit-code line on success) |
| Unknown tool `Glob` | `Tool Glob not found` |
| `read` of a missing file (repaired truncated arguments) | `ENOENT: no such file or directory, access '/…/missing.txt'` (Node's error message, unwrapped) |
| `task` (explore, foreground) | the child's final text (see `example-request-0.7.10.json`, last parent request) |

There is no error flag or wrapper on the wire: errors are tool messages like results.

## Caps and behaviour (descriptions and bundle)

- `read`: up to 2,000 lines, "subject to byte limits", with a continuation instruction and `next_offset` when cut;
  images, PDFs (`pages`), notebooks, video/audio when the model supports them.
- `bash`: foreground calls wait up to 60 s, then return a `task_id` and continue in the background (completion is
  notified); `run_in_background` returns a `task_id` at once; working directory and shell state reset per call. Large
  outputs are saved under the session's `reports/tool-outputs` (paths named in the compaction summary).
- `grep`: output over 16,384 bytes is capped (ripgrep-based; the binary was not installed here).
- `task_output`: waits up to 30,000 ms.
- MiniMax installs an `rm` shim (`$DATA_DIR/shims/rm`, `bin/mavis-trash`) that moves files to a trash folder instead of
  deleting them: command behaviour, not wire.
- `web_search` needs a MiniMax login (BYOK runs have none); `web_fetch` fetches from the container.

## For the rebuild

Tool stubs return recorded texts; the unknown-tool text and Node error messages are host texts (Fausth §8.2). The
repaired-arguments case means the tool ran with the parser's completion, not the model's text.
