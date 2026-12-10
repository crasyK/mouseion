"""DR Tulu 2's evaluation client (allenai/dr-tulu2 9ef5fd0, drtulu2-client) on one question, as `./run_eval.sh docker
generate browsecomp-plus …` starts it (`/app/eval.sh generate` = `python -m drtulu2.eval.generate`), with three
changes that the endpoint and the budget force, plus Mouseion's world log.

    /opt/eval/bin/python drtulu_run.py --id <query id> --question-file <file> --model <id>
                                       --model-url <proxy root with path> --search-url <service root>
                                       [--max-tool-calls N]

generate.py's own `main()` and `generate()` run unchanged: the same config file (configs/browsecomp-plus.json),
prompts copied into the run folder, the bundled question file as the identity check, prime-rl's EvalEnv, which
serves the legacy Verifiers environment `drtulu2` (environment.py: BrowseCompEnvironment, search + webterminal) in a
subprocess, its sampling (temperature 1.0, top_p 0.95, top_k 20, min_p 0, max_completion_tokens 32768, presence
penalty 1.5, repetition penalty 1.0), three attempts per question when a trace fails. The changes:

1. **The model client.** generate.py builds a `TrainClientConfig` (renderer qwen3.5, thinking on): the prompt is
   rendered to Qwen token ids on the client and sent to vLLM's `/inference/v1/generate`. OpenRouter serves no such
   endpoint and GLM has no Qwen tokenizer, so that path can't reach the proxy at all. Here generate.py's
   `TrainClientConfig` name is bound to a factory that returns Verifiers' own `EvalClientConfig` (same base URL,
   same key variable); prime-rl's legacy bridge (verifiers/v1/legacy.py `_v0_client`) then builds Verifiers'
   `openai_chat_completions` client, the documented eval path (`TrainClientConfig`'s docstring: "a drop-in
   alternative to the chat-completions client"). The messages, tools and sampling are the same objects; only the
   transport differs: JSON Chat Completions instead of token ids, and the model's reasoning goes back as
   `reasoning_content` instead of the renderer's `thinking_retention: tool_cycle`.
2. **`--model-url` with a path.** generate.py accepts only a server root and appends `/v1`; the recording proxy's
   trial URL has a path (`http://proxy:8789/r/<trial>`). `server_root` is relaxed to strip a trailing slash only.
3. **The tool budget** (`--max-tool-calls`, default 20): browsecomp-plus.json allows 150 tool calls and 151 turns
   with 262,144 output tokens per question; at OpenRouter prices that can cost dollars per question. The run uses
   BrowseCompEnvironment's own constructor default (max_tool_calls 20) and the smallest max_turns its loader
   accepts (21: "Reserve a final-answer turn after the tool-call budget"). The system prompt still says 150 (it is
   a fixed text); the final-call warning comes after the 20th call. Everything else in the config is unchanged.

The question: one row {"id", "question"} in a JSONL file in /out (the run folder's inputs keep it; generate.py adds
"answer": ""), checked against the bundled browsecomp-plus-830.jsonl's field names as generate.py does.

World log (MOUSEION_WORLD_LOG): a start entry here; sitecustomize.py (same folder, on PYTHONPATH) logs the uuid4
values the asset store draws in every process; the service container's tap (mouseion_tap.py) logs the search and
terminal service's HTTP exchanges into its own file. record-drtulu.sh merges them.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import os
import platform
import sys
import time
import traceback
from pathlib import Path

LOG = Path(os.environ.get("MOUSEION_WORLD_LOG", "/out/mouseion-world.jsonl"))
HERE = Path(__file__).resolve().parent


def write(entry: dict) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "pid": os.getpid(), **entry}, ensure_ascii=False) + "\n")


def versions() -> dict:
    out = {}
    for p in ("drtulu2", "verifiers", "prime-rl", "prime-rl-configs", "renderers", "openai", "httpx", "pydantic",
              "literegistry-tool-client", "aiohttp", "datasets"):
        try:
            out[p] = md.version(p)
        except md.PackageNotFoundError:
            out[p] = None
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--question-file", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--model-url", required=True)
    ap.add_argument("--search-url", required=True)
    ap.add_argument("--out", default="/out")
    ap.add_argument("--max-tool-calls", type=int, default=20)
    a = ap.parse_args()

    out = Path(a.out)
    question = Path(a.question_file).read_text(encoding="utf-8").strip()
    qfile = out / "question.jsonl"
    qfile.write_text(json.dumps({"id": a.id, "question": question}, ensure_ascii=False) + "\n", encoding="utf-8")

    import drtulu2.environment as envmod
    import drtulu2.eval.generate as g
    from verifiers.v1.clients.config import EvalClientConfig

    # 3. the budget: a copy of the config file with only max_tool_calls / max_turns changed.
    config = json.loads(envmod.BROWSECOMP_CONFIG.read_text())
    config["environment"]["args"]["max_tool_calls"] = a.max_tool_calls
    config["environment"]["args"]["max_turns"] = a.max_tool_calls + 1
    patched = out / "browsecomp-plus.json"
    patched.write_text(json.dumps(config, indent=2) + "\n")
    envmod.BROWSECOMP_CONFIG = patched
    g.BROWSECOMP_CONFIG = patched

    # 1. the model client: Verifiers' Chat Completions eval client instead of the token renderer.
    def client_config(*, base_url, api_key_var, **_renderer_fields):
        return EvalClientConfig(base_url=base_url, api_key_var=api_key_var)
    g.TrainClientConfig = client_config

    # 2. a model URL with a path.
    g.server_root = lambda value: value.rstrip("/")

    write({"kind": "start", "argv": sys.argv, "python": platform.python_version(), "versions": versions(),
           "id": a.id, "question_sha256": hashlib.sha256(question.encode()).hexdigest(), "model": a.model,
           "model_url": a.model_url, "search_url": a.search_url, "max_tool_calls": a.max_tool_calls,
           "environment_args": config["environment"]["args"], "sampling": config["sampling"]})
    sys.argv = ["drtulu2.eval.generate", "--benchmark", "browsecomp-plus", "--questions", str(qfile),
                "--output", str(out / "run"), "--model", a.model, "--model-url", a.model_url,
                "--search-url", a.search_url, "--concurrency", "1"]
    try:
        g.main()
    except BaseException as e:  # noqa: BLE001
        write({"kind": "end", "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()})
        raise
    write({"kind": "end", "error": None})
    return 0


if __name__ == "__main__":
    sys.exit(main())
