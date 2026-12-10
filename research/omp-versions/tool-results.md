# omp 19.2.1: tool results as the model reads them

Every text below was captured (runs `s1`, `s2`, `s6`; `README.md` §Method) unless marked [source]. A result goes back as
`{"role":"tool","content":<text>,"tool_call_id":<id>}`, one per call, in call order; `content` is a plain string (text
parts joined), never a list. Sources: `packages/coding-agent/src/tools/*.ts`, `tools/output-meta*.ts` (spill),
`tools/hashline-format.ts`, `packages/agent/src/agent-loop.ts` (unknown tool, validation).

## Against pi 1.5.2

| | pi 1.5.2 | omp 19.2.1 |
|---|---|---|
| `read` | `cat -n`-style lines, 2000 lines / 50 KB, `[Showing lines …]` notices | **hashline**: `[<path>#<TAG>]` header (4 hex of the file's hash), then `N:line`; pages of **300 lines**: `\n\n[Showing lines 1-300 of 3000. Use :301- to continue]` |
| `bash` | output + `\n\nCommand exited with code N`; `(no output)` | output as is (trailing `\n` kept) + `\n\nCommand exited with code N` only when N ≠ 0; `(no output, exit code 0)` |
| Large output | truncated to the tail, 2000 lines / 50 KB | head + tail kept, middle elided, full text spilled to an artifact: `[Showing lines 1-4317 and 14882-20000 of 20000; 10,564 middle lines (56.3KB) elided. Read local://0.log for full output]` |
| `write` | `Successfully wrote N bytes to <path>` | `[<path>#<TAG>]\nSuccessfully wrote N bytes to <path>` (the new tag first) |
| `edit` | old/new string replace; diff text | hashline patch language; result = the edited file's new hashline view (`[a.txt#03AE]\n1:line one\n2:line TWO\n3:line three`) |
| Unknown tool | `Tool x not found` | = |
| Malformed JSON | `{}` run against the schema | `Validation failed for tool "read": Tool call arguments are not valid JSON.\nParse Error: <msg>\nRaw JSON:\n<raw>` |
| Missing file | `ENOENT…` | `Path 'missing.txt' not found` |

## Captured texts

| Call | Result text (JSON-escaped as sent) |
|---|---|
| `bash` `echo hi && ls` | `"hi\na.txt\nnotes.txt\n"` |
| `bash` `echo out; echo err 1>&2; exit 3` | `"out\nerr\n\n\nCommand exited with code 3"` (stdout and stderr merged in order) |
| `bash` `true` | `"(no output, exit code 0)"` |
| `bash` `seq 1 3000` (13,893 bytes) | the whole output, untruncated |
| `bash` `seq 1 20000` (108,894 bytes) | lines 1–4317, `\n…`, lines 14882–20000, then `\n\n[Showing lines 1-4317 and 14882-20000 of 20000; 10,564 middle lines (56.3KB) elided. Read local://0.log for full output]` |
| second `bash` in the same reply, while the first runs | output, then `\n\nRan in a copy of the busy session shell; changes here won't persist.\n\nCommand exited with code 127`: **parallel bash calls run in a forked shell copy and say so** |
| `bash` unknown command | `bash: line 1: nosuchcmd: command not found` (omp's in-process bash 5.3 wording) |
| `read` `notes.txt` | `"[notes.txt#6C9A]\n1:some notes"` |
| `read` 3000-line file | 300 lines, then `\n\n[Showing lines 1-300 of 3000. Use :301- to continue]` |
| `read` `{"path": 5}` | `"Path '5' not found"` (the number coerced to a string, not a schema error) |
| `read` missing | `"Path 'missing.txt' not found"` |
| `write` | `"[out.txt#5BF9]\nSuccessfully wrote 6 bytes to out.txt"` |
| `edit` with a stale tag | `"Edit rejected for a.txt: the header needs this file's current tag, #2172.\nThe current file hashes to #2172. If the rows below are the ones you mean, resend the edit under #2172; otherwise re-read the file with \`read\` and copy its [path#tag] header verbatim.\n\n 1:line one\n*2:line two\n 3:line three\n 4:"` |
| `edit` valid | `"[a.txt#03AE]\n1:line one\n2:line TWO\n3:line three"` |
| `glob` `*.txt` | `"a.txt\nbig.txt\nnotes.txt"` |
| `grep` `notes` | `"# notes.txt#6C9A\n*1:some notes"` |
| `todo` `init` | `"Remaining items (2):\n  - Read file [in_progress] (Work)\n  - Edit file [pending] (Work)\nOverall: 0/2 done, 2 open.\nActive phase 1/1 \"Work\" (0/2).\n  Work:\n    - [ ] Read file (in progress)\n    - [ ] Edit file"` |
| unknown tool | `"Tool nosuchtool not found"` |
| malformed JSON | `"Validation failed for tool \"read\": Tool call arguments are not valid JSON.\nParse Error: Expected ',' or '}' in object\nRaw JSON:\n{\"path\": \"a.txt\""` |

## Host state in the texts

The results depend on more than the call's arguments:

- **Hash tags** (`#6C9A`): a 4-hex hash of the file's content (`hashline-format.ts`); deterministic, but the rebuild's
  tool pack must compute the same hash to produce a `read`/`write`/`edit`/`grep` result offline [source: the
  hashline header, numbering and the edit patcher are Rust (`@oh-my-pi/pi-natives` → `crates/edit`,
  `crates/natives/src/edit.rs`); a TS tool pack would port or call them].
- **Spill ids** (`local://0.log`): a per-session counter; the full text lives in the session's artifact store, which
  the model can `read` back.
- **Shell state**: the in-process bash keeps cwd, variables and functions between calls (a session shell); a call
  made while another runs gets the "copy of the busy session shell" line. The order in which parallel calls finish
  therefore changes the texts.
- **Leftover processes** [source: `leftover-processes.md`]: background processes started with `&`/`nohup` get a
  `<system-reminder>` listing pids, ages and commands; pids vary per run.
- **Elapsed time** is not in any captured result. Long-running commands go async after a wait and come back through
  `wait`/`job` [source: `async.enabled` true, `tools/bash.ts`], which a Terminal-Bench run may hit (builds, tests).

## Caps

[source, `omp config list --json`, `drivers/omp-config-defaults-19.2.1.json`] Spill threshold 50 KB (head/tail kept,
middle elided, as seen); `read` pages 300 lines and caps a page at the spill threshold; image results only for
image-capable models. `--max-time` and `--max-cost` exist but are unset in our wrapper.
