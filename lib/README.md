# Mouseion's shared runner library

Each entry's bare runner keeps only what is its harness's own; the plumbing every runner wrote again lives here, once per runner language. The three libraries
mirror each other's names and behaviour as Fausth's engines do (Python `snake_case`, TypeScript `camelCase`).

| Module | Python `lib/py/mouseion_lib/` | TypeScript `lib/ts/src/` | Rust `lib/rs/src/` | What |
|---|---|---|---|---|
| recording | `read_lines`, `url_path`, `answered`, `incomplete`, `requests`, `sequence`, `summary` | `readLines`, `urlPath`, `answered`, `incomplete`, `requests`, `sequence`, `summary` | `read` → `Line` (`answered`, `is`, `summary`), `url_path`, `sequence` | the proxy's lines (`proxy/recorder.py`): old `path` and new `url_path`, whole answer or not, requests of one kind with bodies parsed, a line a report names without comparing it (`seq <n> <method> <path> (HTTP <status>)`) |
| compare | `normalise`, `diff`, `first_byte_difference`, `Tally` (`compare(…, note=, extra=, strict=)`) | the same, `Tally` (`compare(…, {note, extra, strict})`) | (`json::diff`), `first_byte_difference`, `Tally` (`compare`, `compare_with(…, Opt {note, extra, strict})`) | one request against its recording: JSON by member name, then bytes; report lines and counts; a note ending the line, the entry's own further differences (headers), same bytes required |
| verdict | `token`, `wire_sequence`, `wire_coverage`, `Report` | `token`, `wireSequence`, `wireCoverage`, `Report` | the same | the lines `tools/verify.py` reads (format below) and the report file |
| replay | `Stream` | `Stream` | `Streams` (`add`, `stop`, `take`, `compare`, `result`, `stop_before`), `status`, `result_text`, `function_output`, `header(s)` | the copy's requests walking one recorded stream; an unanswered request re-sent unchanged when the harness does (`resend`), each such one an `attempt` text for the engine (Fausth 0.7.3 §7). Python's `answered=` (what counts as a whole answer) only for Factory Droid, which closes streams itself; the one TS entry on `Stream` (MiMo Code) doesn't need it |
| sse | `events`, `objects` | `events`, `objects` | `events`, `objects` | server-sent events split exactly as the recorder splits them |
| chat | `accumulate`, `parse_stream`, `parse_plain`, `tool_result`, `tools`, `dumps` | `accumulate`, `parseStream`, `parsePlain`, `toolResult`, `tools` | `accumulate`, `parse_stream`, `tool_result` | Chat Completions: stream chunks to text, reasoning (first of the given fields), calls by index, finish, usage |
| json | (stdlib) | (stdlib) | `write`, `obj`, `s`, `diff` | compact JSON in stored member order, objects in a given order |
| harness | `load` (`when=`), `set_when`, `when_with_bound`, `hook_with`, `decision`, `ALLOW`, `run_end`, `end_text`, `prompt_template`, `template_values` | `loadHarness` (`when`), `setWhen`, `whenWithBound`, `hookWith`, `decision`, `ALLOW`, `runEnd`, `endText`, `promptTemplate`, `templateValues`, `flags` | `read`, `load`, `load_with`, `set_when`, `when_with_bound`, `hook_with`, `decision`, `allow`, `run_end`, `prompt_template`, `template_values`, `with_attempts`; `cli::flags` | the harness file around the Fausth engine (`$include`s resolved in all three, host values filled, refused when invalid), the prompt as the file holds it and the host values a recorded prompt shows read against it, and the command line; a hook's `when` replaced at load, as the original's own setting (a configured threshold or window) changes its trigger (decision 27's compaction proof; Crush's precedent), or a configured threshold added to the file's `tokens` `min` list (`when_with_bound`, Fausth 0.7.5: the count reaches the smallest; Codex, Claude Code, MiniMax Code) |
| cli | `main`, `task`, `model_id`, `write_log` | `main`, `task`, `modelId`, `writeLog`, `USAGE` | `cli::{main, task, key, harness_path, write_log, shell, live_end}`, `cli::flags` | the command line every runner has (`replay <recording> [--report] [--log]`, `live --task --base-url --model [--key-env] [--effort] [--log] [--no-tools]`), entry options added by a callback, exit 2 on a usage error; `--task @file`; a LiteLLM `openai/` prefix dropped; the log and side logs to `--log` |
| live | `Retry`, `OPENAI_SDK`, `SERVER_ERRORS`, `post`, `finish` | `Retry`, `OPENAI_SDK`, `SERVER_ERRORS`, `NO_ANSWER`, `post`, `finish` | `request`, `exchange`, `split`, `Answer`, `NO_ANSWER`, `tool_stub` | the never-run live mode's HTTP post with the harness's retry policy as data (tries, statuses sent again, wait), and the run's end (Rust: raw HTTP/1.1, the entry's headers in order; retries stay in the hosts, which replay walks too); TypeScript's `post` gives the last answer, failed or not (`{status, text}`), and notes each resend in `attempts` |
| host | `Host` | `baseHost` | — | a Fausth host's `user` (the task once), `interrupts` (none), `host_values` (fixed, or none); entries add `model` and `call` |
| replay (phase 2) | `Calls` (`reply`, `take`, `advance`), `same_arguments`, `finish` | `Calls` (`reply`, `take`, `find`, `advance`), `sameArguments`, `ANY`, `recordedResult`, `runRecorded`, `finish` | `replay::Streams` | the reply's calls a binding stands for, by tool and canonical arguments (taken in any order, or walked in the engine's order); a call's result from the first later request that carries it; how the copy's run ended; the verdicts (wire by sequence or by coverage), logs, report |
| o200k | `o200k.Tokenizer` (`load(path, split)`, `count`), `shared(split)`, `VOCAB`, `SPECIAL` | `Tokenizer` (`load(path, split)`, `count`), `shared(split)`, `VOCAB`, `SPECIAL` | `o200k::Tokenizer` (`load`, `load_split`, `count`, `try_count`), `shared`, `shared_gpt_tokenizer`, `shared_gpt_tokenizer_3`, `VOCAB`, `SPECIAL` | o200k_base token counts for the copies that compute an o200k trigger count. Three splits before the byte-pair merges: `tiktoken` (tiktoken's o200k pattern; Copilot, later Goose, omp), `gpt-tokenizer` (the npm package's o200k_base as Continue CLI 1.5.47 bundles it: its cl100k-style pattern, special tokens refused) and `gpt-tokenizer-3` (gpt-tokenizer 3.4.0 as MiniMax Code 0.7.10 calls it, `allowedSpecial: "all"`: tiktoken's pattern with JavaScript's `\s` and no "ſ" folding, special tokens found only where its sticky pattern finds them, and the byte-order-mark quirk of its byte lookups). Python spells the Unicode classes out from `unicodedata` (no `regex` module) |
| kit_stub, capture | `kit_stub.main`, `capture.start/stop/keep`, `KEY` | — | — | the static checks' scripted KIT Chat Completions endpoint behind a test recorder (the checks are Python in every entry) |

Verdict lines (unchanged from the entries'; `tools/verify.py` matches the first `TOKEN…`/`NOT…` and `WIRE…` line):

```
TOKEN-IDENTICAL[ AS FAR AS RECORDED] (<s> of <n> requests also byte-identical[; <extra>])
NOT TOKEN-IDENTICAL: <k> problem(s)
WIRE-IDENTICAL[ AS FAR AS RECORDED] (<n> requests)                       # wire_sequence
WIRE-IDENTICAL[ AS FAR AS RECORDED] (<how>) | WIRE: <n> recorded request(s) the copy doesn't send   # wire_coverage
NOT WIRE-IDENTICAL…
```

Per-request lines: `<label>: identical, same bytes`, `<label>: identical JSON (bytes differ at offset …)`,
`<label>: <n> differences` and the differences indented (`$.path: <copy> (copy) vs <theirs> (<name>)`).

## Using it

The library and Fausth are found from the entry's own folder, so an entry works the same in this repo and in a
private collection checked out at `private/` (one level deeper):

- Python: `sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" /
  "mouseion_lib").is_dir()) / "lib" / "py"))`, then `from mouseion_lib import …` (works under `python3 -I`, which the
  static checks use). Fausth comes from the venv (`pip install -e fausth/engines/py`). Paths to the Mouseion root
  (the proxy, the venv) use the same search for `tools/verify.py`; paths to an entry's own `research/` and `runs/`
  stay relative to its collection.
- TypeScript: `import { … } from "#lib/<module>.js"` and `"#fausth/<module>.js"`: subpath imports in the root
  `package.json` (`./lib/ts/src/*`, `./fausth/engines/ts/src/*`), resolved from the nearest `package.json` upward.
- Rust: `mouseion-lib = { path = "../../../lib/rs" }` and `fausth = { path = "../../../fausth/engines/rs" }` in the
  entry's `Cargo.toml` (Cargo has no search; an entry under `private/` adds one `../`).

What stays in an entry: its host values and how it fills them, its wire's quirks (key order, escaping, reasoning
fields, headers, a stream reader with the harness's own rules), side requests and timing rules Fausth can't hold, and
anything one harness alone does. A piece that fits only two entries stays in them.

## The o200k vocabulary

`lib/data/o200k_base.tiktoken` is OpenAI's public o200k_base vocabulary (tiktoken, MIT), sha256
`446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`. Like every `data/` folder it is not in git. Get
tiktoken's published file and check it:

```
mkdir -p lib/data
curl -fsSL -o lib/data/o200k_base.tiktoken https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken
echo "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d  lib/data/o200k_base.tiktoken" | sha256sum -c
```

Without it `shared()` is none and the copies that need it say so. On 29 texts (requests and replies from three recordings, Unicode edge cases) the
three implementations agree with tiktoken's own Rust implementation in the `tiktoken` split (176,494 tokens each) and with gpt-tokenizer
itself in the `gpt-tokenizer` split (176,844 each; gpt-tokenizer's sources as Continue CLI 1.5.47's source map
carries them, run offline). In the `gpt-tokenizer-3` split all three agree with gpt-tokenizer 3.4.0 itself on those
texts plus 54 edge cases (special tokens in a row and apart, byte-order marks, U+0085, "ſ": 177,440 each; the package's
code and vocabulary lifted from MiniMax Code's bundle `chunks/chunk-333BNRHP.js` and run offline).

## Tests

```
.venv/bin/python -m unittest discover -s lib/py/tests
node --import tsx --test lib/ts/test/*.test.ts
(cd lib/rs && cargo test -j 4)
```

The library was introduced on 2026-12-03 with three pilots (pi in TypeScript, mini-swe-agent in Python, Codex in
Rust); every entry has used it since.
