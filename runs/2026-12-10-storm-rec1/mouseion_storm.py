"""STORM (knowledge-storm 1.1.1) as its README's API example builds it, over a local corpus (VectorRM), plus Mouseion's
world log.

    python mouseion_storm.py run <topic> --vector-store DIR [--out DIR]           # one STORM article (a trial)
    python mouseion_storm.py build-corpus --csv FILE --vector-store DIR           # the corpus, once (STORM's own code)

`run` is the README's "STORM" section (knowledge-storm 1.1.1, README "API"): `STORMWikiLMConfigs` with five
`LitellmModel`s (`openai_kwargs` = api_key, temperature 1.0, top_p 0.9, plus `api_base`, the LiteLLM setting the
survey names), `STORMWikiRunnerArguments`, `STORMWikiRunner(engine_args, lm_configs, rm)`, `runner.run(topic=…,
do_research=True, do_generate_outline=True, do_generate_article=True, do_polish_article=True)`, `runner.post_run()`,
`runner.summary()`. The retriever is STORM's `VectorRM` over an offline Qdrant store, as
examples/storm_examples/run_storm_wiki_gpt_with_VectorRM.py sets it up (`VectorRM(collection_name, embedding_model,
device, k=search_top_k)`, `init_offline_vector_db`). The store is copied to the working directory first (Qdrant's
local mode locks its folder).

Settings (README "The run" in the run folder; every one logged in `start`): model `openai/$MOUSEION_MODEL`, base URL
$OPENAI_BASE_URL (LiteLLM's `api_base`), key $OPENAI_API_KEY (in the sandbox a placeholder: the key forwarder adds the
proxy key), the five roles' max_tokens ($STORM_MAX_TOKENS, five comma-separated integers), STORMWikiRunnerArguments
from $STORM_ARGS (JSON; the example script's defaults otherwise), VectorRM(collection "freshwiki", BAAI/bge-m3,
device cpu).

Observers (none changes an argument, a return value or the order of anything STORM does; none touches a model
request). One JSON line per event to $MOUSEION_WORLD_LOG (default /out/mouseion-world.jsonl):

  {"kind": "start", ...}     topic, settings, versions, Python, PYTHONHASHSEED (the launcher's; record-storm.sh draws
                             one per trial), the date
  {"kind": "search", "query", "k", "results": [{"content", "metadata", "score"}]}
                             each VectorRM search: what Qdrant's `similarity_search_with_score` answered (the
                             embedding model and the vector store are the world; VectorRM.forward's dicts, the
                             citation removal and the Information objects are STORM's code)
  {"kind": "retrieve", "queries": [...], "exclude_urls": [...]}
                             each Retriever.retrieve, as called: TopicExpert passes `list(set(queries))`, whose order
                             is Python's string hash (randomized per process): the order is logged, not rebuilt
  {"kind": "fetch", "url", "status" | "error"}
                             each requests.get of persona_generator.get_wiki_page_title_and_toc (a URL the model
                             listed; in the sandbox every one fails), with the page as text when one answers
  {"kind": "conversations", "order": [persona, ...], "url_snippets": [[url, [snippet, ...]], ...]}
                             StormInformationTable's construction: the conversations in as_completed order (thread
                             timing) and each URL's snippets after `list(set(...))` (string hash)
  {"kind": "rank", "queries", "k", "top": [[index, ...], ...], "sims": [[...], ...], "out": [[url, [snippet, ...]], ...]}
                             each StormInformationTable.retrieve_information: the snippet indices numpy's argsort put
                             last (the local MiniLM encoder and the cosine similarity are the world), their scores,
                             and what the method returned (its snippet sets' order: string hash)
  {"kind": "section", "n", "sha256", "head"}
                             each StormArticle.update_section in generate_article: the sections in as_completed order
  {"kind": "end", "error" | "files"}
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

LOG = Path(os.environ.get("MOUSEION_WORLD_LOG", "/out/mouseion-world.jsonl"))
_LOCK = threading.Lock()
_LOCAL = threading.local()
COLLECTION = "freshwiki"
EMBEDDING_MODEL = os.environ.get("STORM_EMBEDDING_MODEL", "BAAI/bge-m3")
# The README's roles and the example script's max_tokens (500, 500, 400, 700, 4000), each times eight: the recording
# model reasons before it answers and STORM sends no reasoning setting (README "The run").
ROLES = ("conv_simulator_lm", "question_asker_lm", "outline_gen_lm", "article_gen_lm", "article_polish_lm")
DEFAULT_MAX_TOKENS = "4000,4000,3200,5600,32000"
# STORMWikiRunnerArguments as examples/storm_examples/run_storm_wiki_gpt_with_VectorRM.py passes them (its argparse
# defaults); retrieve_top_k is the dataclass's (the example parses --retrieve-top-k but never passes it).
DEFAULT_ARGS = {"max_conv_turn": 3, "max_perspective": 3, "search_top_k": 3, "max_thread_num": 3}


def _write(entry: dict) -> None:
    entry = {"ts": time.time(), "thread": threading.current_thread().name, **entry}
    line = json.dumps(entry, ensure_ascii=False, default=repr) + "\n"
    with _LOCK, LOG.open("a", encoding="utf-8") as f:
        f.write(line)


def _err(e: BaseException) -> dict:
    return {"type": type(e).__name__, "text": str(e)}


def versions() -> dict:
    from importlib.metadata import version
    out = {}
    for p in ("knowledge-storm", "dspy-ai", "litellm", "openai", "httpx", "sentence-transformers", "transformers",
              "torch", "qdrant-client", "langchain-qdrant", "langchain-huggingface", "numpy", "scikit-learn",
              "requests", "beautifulsoup4"):
        try:
            out[p] = version(p)
        except Exception:  # noqa: BLE001
            out[p] = None
    return out


# ---------------------------------------------------------------- observers

def observe() -> None:
    import numpy as np
    from knowledge_storm import interface
    from knowledge_storm.storm_wiki.modules import persona_generator, storm_dataclass

    # Retriever.retrieve: the query order as STORM passes it
    orig_retrieve = interface.Retriever.retrieve

    def retrieve(self, query, exclude_urls=[]):  # noqa: B006 (STORM's own default)
        _write({"kind": "retrieve", "queries": query if isinstance(query, list) else [query],
                "exclude_urls": list(exclude_urls)})
        return orig_retrieve(self, query, exclude_urls)
    interface.Retriever.retrieve = retrieve

    # persona_generator's requests.get (only that module's name is replaced)
    real_requests = persona_generator.requests

    class _Requests:
        def __getattr__(self, name):
            return getattr(real_requests, name)

        @staticmethod
        def get(url, *a, **kw):
            try:
                r = real_requests.get(url, *a, **kw)
            except BaseException as e:
                _write({"kind": "fetch", "url": url, "error": _err(e)})
                raise
            _write({"kind": "fetch", "url": url, "status": r.status_code,
                    "content_b64": base64.b64encode(r.content).decode()})
            return r
    persona_generator.requests = _Requests()

    # StormInformationTable: the conversations' order and each URL's snippet order
    Table = storm_dataclass.StormInformationTable
    orig_init = Table.__init__

    def init(self, conversations=None):
        orig_init(self, conversations)
        _write({"kind": "conversations", "order": [p for p, _ in self.conversations],
                "url_snippets": [[u, list(i.snippets)] for u, i in self.url_to_info.items()]})
    Table.__init__ = init

    # retrieve_information: argsort's choice (numpy shim in storm_dataclass only) and the result
    class _Np:
        def __getattr__(self, name):
            return getattr(np, name)

        @staticmethod
        def argsort(a, *args, **kw):
            r = np.argsort(a, *args, **kw)
            rec = getattr(_LOCAL, "rank", None)
            if rec is not None:
                rec.append((r, a))
            return r
    storm_dataclass.np = _Np()
    orig_ri = Table.retrieve_information

    def retrieve_information(self, queries, search_top_k):
        _LOCAL.rank = []
        try:
            out = orig_ri(self, queries, search_top_k)
            recs = _LOCAL.rank
        finally:
            _LOCAL.rank = None
        top = [[int(i) for i in r[-search_top_k:][::-1]] for r, _ in recs]
        sims = [[float(a[i]) for i in t] for t, (_, a) in zip(top, recs)]
        _write({"kind": "rank", "queries": queries if isinstance(queries, list) else [queries], "k": search_top_k,
                "n_snippets": len(self.collected_snippets), "top": top, "sims": sims,
                "out": [[i.url, list(i.snippets)] for i in out]})
        return out
    Table.retrieve_information = retrieve_information

    # generate_article's update_section calls: the as_completed order
    Article = storm_dataclass.StormArticle
    orig_us = Article.update_section
    counter = {"n": 0}

    def update_section(self, current_section_content, current_section_info_list, parent_section_name=None):
        counter["n"] += 1
        _write({"kind": "section", "n": counter["n"],
                "sha256": hashlib.sha256(current_section_content.encode()).hexdigest(),
                "head": current_section_content[:120]})
        return orig_us(self, current_section_content, current_section_info_list, parent_section_name)
    Article.update_section = update_section


def observe_search(rm) -> None:
    q = rm.qdrant
    orig = q.similarity_search_with_score

    def search(query, k=4, *a, **kw):
        res = orig(query, k, *a, **kw)
        _write({"kind": "search", "query": query, "k": k,
                "results": [{"content": d.page_content, "metadata": d.metadata, "score": float(s)} for d, s in res]})
        return res
    q.similarity_search_with_score = search


# ---------------------------------------------------------------- commands

def settings() -> dict:
    mt = [int(x) for x in os.environ.get("STORM_MAX_TOKENS", DEFAULT_MAX_TOKENS).split(",")]
    if len(mt) != len(ROLES):
        raise SystemExit(f"STORM_MAX_TOKENS needs {len(ROLES)} integers")
    args = {**DEFAULT_ARGS, **json.loads(os.environ.get("STORM_ARGS") or "{}")}
    return {"model": "openai/" + os.environ.get("MOUSEION_MODEL", "z-ai/glm-5.3-flash").removeprefix("openai/"),
            "api_base": os.environ.get("OPENAI_BASE_URL", ""), "temperature": 1.0, "top_p": 0.9,
            "max_tokens": dict(zip(ROLES, mt)), "runner_args": args, "embedding_model": EMBEDDING_MODEL,
            "collection": COLLECTION, "device": "cpu", "do_polish_article": True, "remove_duplicate": False}


def run(topic: str, store: Path, out: Path) -> int:
    s = settings()
    _write({"kind": "start", "topic": topic, "settings": s, "versions": versions(), "python": sys.version,
            "pythonhashseed": os.environ.get("PYTHONHASHSEED"), "date": datetime.now().isoformat(),
            "argv": sys.argv})
    try:
        work = Path(os.environ.get("STORM_WORK", "/tmp/storm-work"))
        if work.exists():
            shutil.rmtree(work)
        shutil.copytree(store, work / "vector_store")
        observe()
        from knowledge_storm import STORMWikiLMConfigs, STORMWikiRunner, STORMWikiRunnerArguments
        from knowledge_storm.lm import LitellmModel
        from knowledge_storm.rm import VectorRM

        lm_configs = STORMWikiLMConfigs()
        openai_kwargs = {"api_key": os.getenv("OPENAI_API_KEY"), "temperature": s["temperature"],
                         "top_p": s["top_p"], "api_base": s["api_base"]}
        lms = {role: LitellmModel(model=s["model"], max_tokens=s["max_tokens"][role], **openai_kwargs)
               for role in ROLES}
        lm_configs.set_conv_simulator_lm(lms["conv_simulator_lm"])
        lm_configs.set_question_asker_lm(lms["question_asker_lm"])
        lm_configs.set_outline_gen_lm(lms["outline_gen_lm"])
        lm_configs.set_article_gen_lm(lms["article_gen_lm"])
        lm_configs.set_article_polish_lm(lms["article_polish_lm"])
        engine_args = STORMWikiRunnerArguments(output_dir=str(out / "results"), **s["runner_args"])
        rm = VectorRM(collection_name=s["collection"], embedding_model=s["embedding_model"], device=s["device"],
                      k=engine_args.search_top_k)
        rm.init_offline_vector_db(vector_store_path=str(work / "vector_store"))
        observe_search(rm)
        runner = STORMWikiRunner(engine_args, lm_configs, rm)
        runner.run(topic=topic, do_research=True, do_generate_outline=True, do_generate_article=True,
                   do_polish_article=s["do_polish_article"], remove_duplicate=s["remove_duplicate"])
        runner.post_run()
        runner.summary()
    except BaseException as e:  # noqa: BLE001
        _write({"kind": "end", "error": _err(e), "traceback": traceback.format_exc()})
        traceback.print_exc()
        return 1
    files = sorted(str(p.relative_to(out)) for p in (out / "results").rglob("*") if p.is_file())
    _write({"kind": "end", "files": files})
    return 0


def build_corpus(csv: Path, store: Path) -> int:
    """STORM's own QdrantVectorStoreManager.create_or_update_vector_store, as the VectorRM example calls it
    (columns content/title/url/description, batch 64, its default chunking 500/100).

    STORM 1.1.1 imports `Document` from qdrant_client, which qdrant-client no longer exports (1.20.0: ImportError),
    and builds it as LangChain's (`page_content`, `metadata`) for LangChain's text splitter: LangChain's Document is
    put in its place, the only change; the corpus is ours, not STORM's request path."""
    import qdrant_client
    from langchain_core.documents import Document
    if not hasattr(qdrant_client, "Document"):
        qdrant_client.Document = Document
    from knowledge_storm.utils import QdrantVectorStoreManager
    QdrantVectorStoreManager.create_or_update_vector_store(
        collection_name=COLLECTION, vector_db_mode="offline", file_path=str(csv), content_column="content",
        title_column="title", url_column="url", desc_column="description", batch_size=64,
        vector_store_path=str(store), embedding_model=EMBEDDING_MODEL, device="cpu")
    from qdrant_client import QdrantClient
    c = QdrantClient(path=str(store))
    n = c.count(collection_name=COLLECTION).count
    c.close()
    print(f"vector store: {n} chunks in {store}")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("topic")
    r.add_argument("--vector-store", required=True)
    r.add_argument("--out", default="/out")
    b = sub.add_parser("build-corpus")
    b.add_argument("--csv", required=True)
    b.add_argument("--vector-store", required=True)
    a = p.parse_args(argv)
    if a.cmd == "run":
        return run(a.topic, Path(a.vector_store), Path(a.out))
    return build_corpus(Path(a.csv), Path(a.vector_store))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
