# STORM 1.1.1, recording run 1 (2026-12-10)

Specialized round 2, batch 3 (decision 35; brief `docs/briefs/specialized-round2-entry.md`). STORM's article pipeline
(the README's API example) on the gaming PC wrote a smoke and 10 FreshWiki topics over a local corpus through the
OpenRouter recording proxy, plus a first smoke at the original limits; the rebuild (`harnesses/storm/1.1.1/`)
replays all 12 recordings TOKEN- and WIRE-IDENTICAL, 588 of 588 requests byte-identical. Co-STORM was not recorded
(optional in the round; `research/storm-versions/README.md`).

## Setup

| | |
|---|---|
| STORM | PyPI `knowledge-storm` 1.1.1 (sdist sha256 `68a112e2…0c57`, uploaded 2025-09-29) |
| Libraries | `requirements-lock-py311.txt`: knowledge-storm 1.1.1 locked to packages published by 2025-09-30 (STORM's release day): dspy-ai 2.4.9, litellm 1.77.5, openai 1.109.1, httpx 0.28.1, qdrant-client 1.15.1, langchain-qdrant 0.2.1, sentence-transformers 5.1.1, transformers 4.56.2, torch 2.7.0+cpu; `--require-hashes --no-deps`. Today's resolution doesn't run (qdrant-client 1.20 removed `search`) |
| Image | `Dockerfile`: `python:3.11.15-slim-bookworm@sha256:d29f48a3…`, the lock, BAAI/bge-m3 (`5617a9f6`) and paraphrase-MiniLM-L6-v2 (`c9a2bfeb`) offline, the corpus and the vector store built inside; image `sha256:f2e3840c0991…751a` (10.4 GB); runs as uid 1000 |
| Launcher | `mouseion_storm.py`: the README's API example verbatim (five `LitellmModel`s with `api_base`, temperature 1.0, top_p 0.9; `STORMWikiRunnerArguments` as the VectorRM example script: max_conv_turn 3, max_perspective 3, search_top_k 3, max_thread_num 3; `runner.run(…, do_polish_article=True)` with remove_duplicate off, `post_run`, `summary`), VectorRM("freshwiki", bge-m3, cpu). Observers log the world to `mouseion-world.jsonl` (`research/storm-versions/concurrency.md`); none touches a request |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789`; STORM sends temperature 1.0, top_p 0.9, max_tokens per role, no reasoning setting |
| max_tokens | first smoke: the example's 500/500/400/700/4000 × 8; from the second smoke on 32,000 for every role (below) |
| Sandbox | `sandbox.sh`: internal Docker network `mouseion-storm-sbx` (no route out: every Wikipedia fetch fails), a placeholder key; the key forwarder `keyfwd.py` (alias `proxy`) the only neighbour; `check-sandbox.sh` passed before each of the three jobs; `key_in_out` 0 in every trial; 2 CPUs and 5 GB per container, 2 at a time |
| Hash seed | a random PYTHONHASHSEED per trial (`trial.json`, the world log's `start`) |
| World | FreshWiki (STORM's dataset, branch `NAACL-2024-code-backup` @ `7f6f5df2`; Wikipedia text, CC BY-SA): its 100 articles as the corpus (`make_corpus.py`, sha256 in `tasks.json`), embedded by STORM's own `QdrantVectorStoreManager` |
| Tasks | `tasks.json`: the smoke "Luttra Woman" and 10 topics drawn with `random.Random(20261210)` from FreshWiki's |

## The run

```
# on recording-pc (~/mouseion/storm-rec1 holds this folder's files)
docker build -t mouseion/storm:1.1.1-rec1 .                       # ~45 min (the vector store on CPU)
ONLY=smoke JOB=storm-1.1.1-smoke STORM_MAX_TOKENS=4000,4000,3200,5600,32000 ./record-storm.sh   # (first smoke)
ONLY=smoke JOB=storm-1.1.1-smoke2 ./record-storm.sh               # the smoke at 32,000
./record-storm.sh                                                 # the 10 topics, 2 at a time
# on the homeserver: the trials, the world logs next to the recordings, the manifest (replays each once)
rsync -a --exclude results recording-pc:mouseion/storm/jobs/<job> data/storm-trials/
python3 -I runs/2026-12-10-storm-rec1/make_manifest.py data/storm-trials/storm-1.1.1-smoke data/storm-trials/storm-1.1.1-smoke2 data/storm-trials/storm-1.1.1-rec1
python3 tools/verify.py --run storm-rec1
```

- The static check first (`harnesses/storm/1.1.1/checks/first_check.py`, ALL OK): 8 scenarios through STORM's own
  code, three mutations caught.
- 08:40 UTC: the first smoke (`smoke__MXIbekS`) at the example's limits × 8. The model spent the whole 4,000 tokens
  reasoning on 3 of 36 replies; on the last one (a writer question) the content was null and STORM raised
  `AttributeError` in dspy's `extract` (the conversation thread; the others ran to their end). The replay matches it,
  the raise included. The launcher's default stays as it was (the image is unchanged); the record script now passes
  32,000 for every role, as Open Deep Research's rerun at 32,000 output tokens (the user, 2026-12-10).
- 08:47 UTC: the second smoke (`smoke__fyKflki`, 7 min): a full article, 53 requests; identical before the main job.
- 08:57–09:35 UTC: the 10 topics, 4–8 min each. 8 wrote their article; 2 ended in STORM's raise on a null reply
  (below).
- Spend: **$0.678** for the 12 recordings (OpenRouter's `usage.cost`; the first smoke $0.023). The key's total went
  from $1.00 to $3.62 meanwhile, shared with the other agents' entries.

## Results

`python3 tools/verify.py --run storm-rec1`: 12 of 12 as expected (`manifest.json`).

| Recording | Topic | Requests | Tokens in / out | Cost | Personas | Sections | Extensions | Cut | End |
|---|---|---|---|---|---|---|---|---|---|
| `smoke__MXIbekS` | Luttra Woman (limits ×8) | 36 | 23,748 / 51,399 | $0.0229 | – | – | 0 | 3 | raised: null reply (ask_question_with_persona, cut at 4,000) |
| `smoke__fyKflki` | Luttra Woman | 53 | 49,843 / 144,339 | $0.0670 | 4 | 11 | 1 | 0 | article |
| `t01__Iy7jlKp` | Fantastic Beasts: The Secrets of Dumbledore | 48 | 46,847 / 121,978 | $0.0571 | 4 | 7 | 0 | 0 | article |
| `t02__cLT4at6` | John Harrison Stonehouse | 52 | 44,606 / 106,972 | $0.0539 | 4 | 11 | 0 | 0 | article |
| `t03__65M455b` | Takeoff (rapper) | 51 | 51,715 / 109,305 | $0.0561 | 4 | 9 | 1 | 0 | article |
| `t04__IhH1g1I` | 2022 Welsh Open (snooker) | 51 | 45,456 / 100,596 | $0.0452 | 4 | 10 | 0 | 0 | article |
| `t05__HHqBpqJ` | 2023 Emilia-Romagna floods | 49 | 60,535 / 196,381 | $0.0857 | 4 | 8 | 0 | 0 | article |
| `t06__V1AUBRM` | Cyclone Batsirai | 45 | 42,681 / 152,723 | $0.0678 | 4 | – | 0 | 1 | raised: null reply (write_section reasoned through all 32,000 tokens) |
| `t07__Z6EyuDu` | Illegal operation (euphemism) | 50 | 43,903 / 99,182 | $0.0457 | 4 | 9 | 0 | 0 | article |
| `t08__ItCHWGN` | Pishdadian dynasty | 49 | 53,677 / 126,386 | $0.0542 | 4 | 8 | 0 | 0 | article |
| `t09__8xGsrr7` | Dumas Malone | 52 | 42,822 / 150,514 | $0.0641 | 4 | – | 0 | 0 | raised: null reply (write_section: HTTP 200 with `finish_reason: "error"`) |
| `t10__Yl0llSk` | Speak Now (Taylor's Version) | 52 | 49,784 / 121,684 | $0.0578 | 4 | 11 | 0 | 0 | article |

Every recording: TOKEN-IDENTICAL (all requests byte-identical) and WIRE-IDENTICAL (each thread's order, each stage
after the previous one, no resends needed). No request was served from STORM's cache. Every Wikipedia fetch failed
(no egress), so every persona step saw "N/A". In t06 and t09 the section stage's other threads ran to their end
before STORM raised; the copy's run raises in the same predictor with the same error. Personas: the default one plus
three from the model's list.

What the recordings exercise beyond the static check: real thread interleavings (2 stages, 3 threads each) with
content matching, `list(set(...))` orders under 12 hash seeds, dspy's extension at real `max_tokens` (smoke2, t03),
replies cut at the limit with content (smoke, kept as the field's text) and without (raise), OpenRouter's
`finish_reason: "error"` at HTTP 200 (the SDK doesn't resend it), non-ASCII text in prompts.

## For the user

- **max_tokens.** STORM's example limits (500/500/400/700/4000) are far too small for a reasoning model; the first
  smoke used them × 8 and crashed, the rest 32,000 for every role (as ODR's rerun). Even so, 2 of 10 topics crashed:
  one runaway reasoning (32,000 tokens, no answer) and one provider error at HTTP 200. That is STORM's behaviour (no
  guard around `write_section`); no rerun was made. Alternatives: a `reasoning_effort` setting (STORM sends none:
  it would change the wire), or rerunning t06 and t09.
- **The topic's own article is in the corpus**, as STORM's VectorRM example does; the articles are therefore close to
  the source. A held-out corpus would need one store per topic.
- **Wikipedia fetches blocked** by the sandbox (decision 34): the persona step always works from "N/A".
- **Co-STORM** not recorded (optional).
