# DR Tulu 2 9ef5fd0, recording run 1 (2026-12-10)

Specialized round 2, batch 3 (decision 35). DR Tulu 2's own evaluation client (`allenai/dr-tulu2` @ `9ef5fd0`,
`drtulu2.eval.generate`) against DR Tulu's own search-and-terminal service over BrowseComp-Plus, through the
homeserver's OpenRouter recording proxy, on `z-ai/glm-5.3-flash`. Entry: `harnesses/dr-tulu2/9ef5fd0/`; research:
`research/dr-tulu2-versions/`. Not a scored study: answers aren't graded.

| | |
|---|---|
| Where | gaming PC (WSL, Docker), `record-drtulu.sh`; image `mouseion/drtulu2:9ef5fd0` (sha256 `9b8b9a452fb5…`) built from DR Tulu's unchanged `drtulu2-client/Dockerfile` (`git clone https://github.com/allenai/dr-tulu2 && git checkout 9ef5fd0 && cd drtulu2-client && docker build -t mouseion/drtulu2:9ef5fd0 .`) |
| Launcher | `drtulu_run.py` (`research/dr-tulu2-versions/wrapper.md`): the client swap to Verifiers' Chat Completions client, a model URL with a path, `max_tool_calls` 20, the world log's start/end; `sitecustomize.py` logs the asset store's uuid4 draws |
| World | DR Tulu's `bm25_server` behind `mouseion_tap.py`; BrowseComp-Plus's BM25 index (Open Deep Research's copy); the corpus in DR Tulu's form (`prepare-corpus.py`); `research/dr-tulu2-versions/world.md` |
| Tasks | Open Deep Research's: the smoke + BrowseComp-Plus query ids 244, 413, 481, 502, 513, 673, 747, 769, 876, 1089 (`tasks.json`, question hashes only; decrypted on the PC) |
| Sandbox | decision 34 (`sandbox.sh`, `check-sandbox.sh`, `keyfwd.py`): per trial an internal network with the service (it runs the model's shell pipelines) and the client, no proxy key in either; the key forwarder is the only way out, to the proxy only. Check passed before each job (`sandbox-check.txt`); key found in no trial folder (`key_in_out` 0 in all 11) |
| Settings | DR Tulu's `configs/browsecomp-plus.json` (temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 1.5, max_completion_tokens 32768) except `max_tool_calls` 20 / `max_turns` 21 |
| Manifest | `manifest.json` (`make_manifest.py --fetch`: fetches the trials into `data/drtulu2-trials/`, copies each world log to `recordings/openrouter/<trial>.world.jsonl`, replays) |

## The run

All 11 trials exit 0 (`EVAL_GENERATED … ok=True`, one attempt each), no HTTP error, no resend. **All 11 recordings
replay TOKEN- and WIRE-IDENTICAL, 103 of 103 requests byte-identical.**

| Trial | Requests | Calls (search / webterminal) | Ends | Last reply | Cost |
|---|---|---|---|---|---|
| smoke__MwZfQPB | 12 | 21 (10 / 11) | final warning at call 20, answer | stop, answer | $0.0053 |
| bcp-1089__BlIATcD | 13 | 21 (18 / 3) | final warning, answer | stop, answer | $0.0749 |
| bcp-244__a3FVowG | 4 | 7 (5 / 2) | a reply without calls | **length: 32,768 tokens of reasoning, no content** | $0.0302 |
| bcp-413__X7h13d0 | 11 | 20 (9 / 11) | final warning, answer | stop, answer | $0.0379 |
| bcp-481__8hh8SxT | 13 | 20 (9 / 11) | final warning, answer | stop, answer | $0.0528 |
| bcp-502__50KzUU2 | 8 | 23 (20 / 3) | final warning, answer (3 calls past the budget: "Tool not executed") | stop, answer | $0.0172 |
| bcp-513__tNwrmFb | 12 | 21 (20 / 1) | final warning | **length: 32,768 tokens of reasoning, no content** | $0.0235 |
| bcp-673__FScZROj | 7 | 12 (5 / 7) | answer | stop, answer | $0.0126 |
| bcp-747__IsgcSFC | 6 | 20 (20 / 0) | final warning, answer | stop, answer | $0.0290 |
| bcp-769__ymrn0iU | 9 | 15 (10 / 5) | answer | stop, answer | $0.0034 |
| bcp-876__X6XiYm2 | 8 | 20 (20 / 0) | final warning, answer | stop, answer | $0.0093 |

Spend: **$0.30** for the 11 trials (OpenRouter's `usage.cost`, summed), plus nothing for the static check (a mock
model). Largest prompt 72,864 tokens; no context error.

What the recordings cover: parallel calls in one reply (two per reply is GLM's habit here, up to four), search, `browse | rg`,
cached pages, 404 fetches of URLs outside the corpus (three tries, the asset id in the error), the final-call
warning, calls past the budget in the budget's last reply answered "Tool not executed", `reasoning_content` sent
back, OpenRouter's leading whitespace before the JSON. Not covered by live recordings (only by the static check's
mock): malformed arguments, an unknown tool. Not covered at all: the stop after the budget (every reply after the final warning had no calls), the token and turn warnings (no trial got near
262,144 output tokens or 19 replies), SDK resends, an overlong prompt, a second rollout attempt (the runner handles
them; untested against a recording).

## How GLM fits DR Tulu's prompts

DR Tulu's prompts are tuned for its own 4B model, trained on this loop. GLM-5.3-flash fits the mechanics well: from
the first reply it uses `search` and `browse <url> | rg -n -i '…'` pipelines as the prompt describes, usually two
calls per reply, follows the final-call warning (in all 8 trials that got it, the next reply has no calls) and
writes a sourced answer. The mismatches:
- **Reasoning eats the budget:** in 2 of 10 questions the answer after the last tool call ran out at 32,768 output
  tokens with only reasoning (content empty): the rollout ends without an answer. ODR's 10,000 ran out the same way.
  DR Tulu's own model reasons briefly; GLM at temperature 1.0 doesn't.
- **Search-heavy:** in 4 questions GLM spent 18–20 of its 20 calls on `search` and read few or no pages
  (bcp-747, bcp-876: no `browse` at all), where the prompt asks to verify in pages. Several of its browses asked for
  URLs outside the corpus (Wikipedia, vendor docs), the 404 path.
- The prompt's "150 calls" against the run's 20: GLM gets the final warning at 20 and stops; it never saw the
  number 20.

## For the user

- **The client swap (a design choice, conservative option taken):** DR Tulu's evaluation client can't run on
  OpenRouter as shipped (it posts token ids to its own vLLM `/inference/v1/generate`). The launcher swaps in
  prime-rl's `EvalClientConfig`, i.e. Verifiers' Chat Completions client, leaving all of DR Tulu's code unchanged.
  The rebuild copies that client. Alternative: run DR Tulu's own 4B model on the Spark with its vLLM server and
  record the token-level client (needs a token-level proxy recording and a renderer port; not attempted).
- **The budget (conservative option taken):** `max_tool_calls` 20 (the environment's own default) instead of the
  config's 150, for the ~$1 budget; the system prompt still says 150. A run at 150 would cost a few dollars per
  question on GLM.
- **max_tokens:** kept at DR Tulu's 32,768; two questions still ended in reasoning without an answer. Raising it or
  setting a reasoning effort would change the original's request, so it wasn't done.
- Nothing needs a sudo step or a licence decision (all Apache-2.0 / MIT).
