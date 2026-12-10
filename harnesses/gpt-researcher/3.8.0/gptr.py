"""GPT-Researcher 3.8.0's own steps between the model's answers and its next request, ported for the runner: the
answers' parsing (choose_agent, generate_sub_queries), the custom retriever's reading of the world's answer, and the
research context (`select_context` in its `keyword` mode: LangChain's RecursiveCharacterTextSplitter, the BM25 of
`context/lexical.py`, `pretty_print_docs`), joined as `_get_context_by_web_search` joins it.

Sources: gpt-researcher 0.17.0 (release v3.8.0, commit 597a99e2ef87; Apache License 2.0, Copyright Assaf Elovic):
`actions/agent_creator.py`, `actions/query_processing.py`, `retrievers/custom/custom.py`, `skills/researcher.py`,
`context/select.py`, `context/lexical.py`, `context/retriever.py`, `prompts.py`; langchain-text-splitters 1.2.0
(MIT, Copyright LangChain, Inc.): `character.py`, `base.py` (the splitter, the defaults GPT-Researcher uses:
separators `["\\n\\n", "\\n", " ", ""]`, keep_separator True, length `len`, strip_whitespace True). json_repair
0.64.10's `loads` is ported only for the answers it reads as JSON or JSON inside a fence or text (`loads` below);
anything else is refused as not covered (gap 5).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any
from urllib.parse import parse_qs, urlsplit

# ---------------------------------------------------------------- settings (GPT-Researcher's defaults)

MAX_CONTENT_CHARS = 50000          # context/retriever.py, MAX_CONTENT_CHARS
COMPRESSION_THRESHOLD = 8000       # context/select.py
KEYWORD_RELATIVE_THRESHOLD = 0.5   # context/select.py
KEYWORD_MAX_RESULTS = 25           # context/select.py
SELECT_MAX_RESULTS = 10            # ContextManager.get_similar_content_by_query
ENV = ("MAX_CONTENT_CHARS", "COMPRESSION_THRESHOLD", "KEYWORD_RELATIVE_THRESHOLD", "KEYWORD_MAX_RESULTS",
       "SIMILARITY_THRESHOLD", "CONTEXT_FILTER", "TYPESAFE_API_KEY", "LLM_KWARGS", "CONFIG_PATH")
DEFAULT_AGENT = ("Default Agent", "You are an AI critical thinker research assistant. Your sole purpose is to write "
                 "well written, critically acclaimed, objective and structured reports on given text.")


class NotCovered(Exception):
    """A path of GPT-Researcher the copy doesn't rebuild."""


# ---------------------------------------------------------------- json_repair.loads, the covered part

def loads(text: str | None) -> Any:
    """json_repair.loads(text) for: valid JSON (json.loads); text without `{` or `[` ("", what json_repair gives);
    one JSON value in a ``` fence; one JSON value inside other text with no other bracket after it. Else NotCovered."""
    if text is None:
        raise NotCovered("json_repair of None")
    try:
        return json.loads(text)
    except ValueError:
        pass
    if "{" not in text and "[" not in text:
        return ""
    m = re.fullmatch(r"\s*(?:[^`]*?)```[a-zA-Z]*\s*\n?(.*?)\n?\s*```(.*)", text, re.S)
    if m and "```" not in m.group(2):
        try:
            return json.loads(m.group(1))
        except ValueError:
            pass
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    i = min(starts)
    try:
        value, end = json.JSONDecoder().raw_decode(text, i)
    except ValueError:
        raise NotCovered(f"json_repair of a text that isn't JSON: {text[:120]!r}") from None
    rest = text[end:]
    if "{" in rest or "[" in rest or "```" in text:
        raise NotCovered(f"json_repair of a text with more than one JSON value: {text[:120]!r}")
    return value


def choose_agent(response: str | None) -> tuple[Any, Any]:
    """choose_agent's parse: (server, agent_role_prompt). `response` None: every attempt failed."""
    if response is not None:
        try:
            d = loads(response)
            if isinstance(d, dict) and "server" in d and "agent_role_prompt" in d:
                return d["server"], d["agent_role_prompt"]
        except NotCovered:
            raise
        except Exception:  # noqa: BLE001
            pass
    # handle_json_error: json_repair again (only a dict with both, non-empty), then the greedy regex, then the default
    if response is not None:
        d = loads(response)
        if isinstance(d, dict) and d.get("server") and d.get("agent_role_prompt"):
            return d["server"], d["agent_role_prompt"]
        m = re.search(r"{.*}", response, re.DOTALL)
        if m:
            try:
                d = json.loads(m.group(0))
                if isinstance(d, dict) and d.get("server") and d.get("agent_role_prompt"):
                    return d["server"], d["agent_role_prompt"]
            except ValueError:
                pass
    return DEFAULT_AGENT


def sub_queries(response: str, query: str) -> list[str]:
    """generate_sub_queries' return: _normalize_sub_queries(json_repair.loads(response), query)."""
    parsed = loads(response)
    if isinstance(parsed, dict):
        for key in ("queries", "sub_queries", "subQueries", "items"):
            value = parsed.get(key)
            if isinstance(value, list):
                parsed = value
                break
        else:
            single = parsed.get("query")
            parsed = [single] if isinstance(single, str) else []
    if isinstance(parsed, str):
        parsed = [parsed] if parsed.strip() else []
    if not isinstance(parsed, list):
        parsed = []
    out = [str(item).strip() for item in parsed if str(item).strip()]
    if not out and query.strip():
        return [query.strip()]
    return out


# ---------------------------------------------------------------- the custom retriever

def search_query(path: str) -> str | None:
    """The `query` parameter of a recorded GET (requests' encoding read back)."""
    q = parse_qs(urlsplit(path).query, keep_blank_values=True).get("query")
    return q[0] if q else None


def retriever_results(status: int, body: str) -> list[dict[str, Any]]:
    """CustomRetriever.search: raise_for_status, .json(), a list kept, each dict with a url (`url` or `href`) as
    {url, raw_content} (`raw_content` or `body`, else ""); anything else []."""
    if not 200 <= status < 400:
        return []
    try:
        payload = json.loads(body)
    except ValueError:
        return []
    if not isinstance(payload, list):
        return []
    out = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        url = item.get("url") or item.get("href") or ""
        if not url:
            continue
        out.append({"url": url, "raw_content": item.get("raw_content") or item.get("body") or ""})
    return out


def pages(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """_search_relevant_source_urls for a retriever that declares requires_scraping False: each result with content
    is prefetched as {url, raw_content}; one without would be scraped from the web (not covered)."""
    out = []
    for r in results:
        url = r.get("href") or r.get("url")
        if not url:
            continue
        if not r.get("raw_content"):
            raise NotCovered(f"a search result without content ({url}): GPT-Researcher would scrape it")
        out.append({"url": url, "raw_content": r["raw_content"]})
    return out


# ---------------------------------------------------------------- RecursiveCharacterTextSplitter(1000, 100)

def _split_with_regex(text: str, separator: str) -> list[str]:
    if separator:
        s_ = re.split(f"({separator})", text)
        splits = [s_[i] + s_[i + 1] for i in range(1, len(s_), 2)]
        if len(s_) % 2 == 0:
            splits += s_[-1:]
        splits = [s_[0], *splits]
    else:
        splits = list(text)
    return [s for s in splits if s]


class Splitter:
    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 100) -> None:
        self.size, self.overlap = chunk_size, chunk_overlap
        self.separators = ["\n\n", "\n", " ", ""]

    def _join(self, docs: list[str], sep: str) -> str | None:
        text = sep.join(docs).strip()
        return text or None

    def _merge(self, splits: list[str], sep: str) -> list[str]:
        sep_len = len(sep)
        docs: list[str] = []
        cur: list[str] = []
        total = 0
        for d in splits:
            n = len(d)
            if total + n + (sep_len if cur else 0) > self.size:
                if cur:
                    doc = self._join(cur, sep)
                    if doc is not None:
                        docs.append(doc)
                    while total > self.overlap or (total + n + (sep_len if cur else 0) > self.size and total > 0):
                        total -= len(cur[0]) + (sep_len if len(cur) > 1 else 0)
                        cur = cur[1:]
            cur.append(d)
            total += n + (sep_len if len(cur) > 1 else 0)
        doc = self._join(cur, sep)
        if doc is not None:
            docs.append(doc)
        return docs

    def _split(self, text: str, separators: list[str]) -> list[str]:
        final: list[str] = []
        separator = separators[-1]
        new: list[str] = []
        for i, s in enumerate(separators):
            if not s:
                separator = s
                break
            if re.search(re.escape(s), text):
                separator = s
                new = separators[i + 1:]
                break
        splits = _split_with_regex(text, re.escape(separator))
        good: list[str] = []
        for s in splits:
            if len(s) < self.size:
                good.append(s)
            else:
                if good:
                    final.extend(self._merge(good, ""))
                    good = []
                if not new:
                    final.append(s)
                else:
                    final.extend(self._split(s, new))
        if good:
            final.extend(self._merge(good, ""))
        return final

    def split_text(self, text: str) -> list[str]:
        return self._split(text, self.separators)


# ---------------------------------------------------------------- context/lexical.py

_TOKEN = re.compile(r"\w+", re.UNICODE)
_STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have
having he her here hers herself him himself his how i if in into is it its itself just me more most
my myself no nor not now of off on once only or other our ours ourselves out over own same she should
so some such than that the their theirs them themselves then there these they this those through to
too under until up very was we were what when where which while who whom why will with would you your
yours yourself yourselves
""".split())


def _stem(token: str) -> str:
    if len(token) <= 4 or token.endswith("ss"):
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith(("sses", "xes", "zes", "ches", "shes")):
        return token[:-2]
    if token.endswith("s"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if len(t) > 1 and t not in _STOPWORDS]


def bm25_scores(query: str, passages: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    docs = [Counter(tokenize(p)) for p in passages]
    if not docs:
        return []
    avg_len = sum(sum(d.values()) for d in docs) / len(docs) or 1.0
    query_terms = set(tokenize(query))
    df = {t: sum(1 for d in docs if t in d) for t in query_terms}
    idf = {t: math.log((len(docs) - n + 0.5) / (n + 0.5) + 1) for t, n in df.items()}
    scores = []
    for d in docs:
        length = sum(d.values())
        score = 0.0
        for t in query_terms:
            tf = d.get(t, 0)
            if tf:
                score += idf[t] * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avg_len))
        scores.append(score)
    return scores


# ---------------------------------------------------------------- select_context (keyword mode)

Doc = tuple[str, str, str]   # (page_content, source, title)


def documents(pages_: list[dict[str, Any]]) -> list[Doc]:
    """SearchAPIRetriever: page_content cut to MAX_CONTENT_CHARS, metadata title ("" for these pages) and source."""
    return [((p.get("raw_content") or "")[:MAX_CONTENT_CHARS], p.get("url", ""), p.get("title", "")) for p in pages_]


def pretty_print_docs(docs: list[Doc], top_n: int | None = None) -> str:
    return "\n".join(f"Source: {src}\nTitle: {title}\nContent: {content}\n"
                     for i, (content, src, title) in enumerate(docs) if top_n is None or i < top_n)


def lexical(query: str, pages_: list[dict[str, Any]], max_results: int) -> str:
    sp = Splitter(1000, 100)
    chunks = [(c, src, title) for content, src, title in documents(pages_) for c in sp.split_text(content)]
    chunks = [c for c in chunks if c[0].strip()]
    scores = bm25_scores(query, [c[0] for c in chunks])
    best = max(scores, default=0.0)
    if best <= 0:
        keep = chunks[:max_results]
    else:
        ranked = sorted(range(len(chunks)), key=lambda i: (-scores[i], i))
        keep = [chunks[i] for i in [i for i in ranked if scores[i] >= KEYWORD_RELATIVE_THRESHOLD * best][:max_results]]
    return pretty_print_docs(keep, max_results)


def select_context(query: str, pages_: list[dict[str, Any]], max_results: int = SELECT_MAX_RESULTS) -> str:
    total = sum(len(str(p.get("raw_content") or "")) for p in pages_)
    if total < COMPRESSION_THRESHOLD and len(pages_) <= max_results:
        return pretty_print_docs(documents(pages_)[:max_results], max_results)
    return lexical(query, pages_, KEYWORD_MAX_RESULTS)


def research_context(query: str, initial: list[dict[str, Any]], per_query: list[tuple[str, list[dict[str, Any]]]]
                     ) -> str:
    """_get_context_by_web_search's result for the web: the first search's context (unstripped), then each
    sub-query's (_process_sub_query: stripped by _combine_mcp_and_web_context), the empty ones dropped, joined with
    one space; "" when there are none (GPT-Researcher returns [] then, which write_report treats as no context)."""
    first = ""
    if initial:
        data = pages(initial)
        if data:
            first = select_context(query, data)
    parts = [first]
    for sq, results in per_query:
        data = pages(results)
        web = select_context(sq, data) if data else ""
        parts.append(web.strip() if web and web.strip() else "")
    parts = [c for c in parts if c]
    return " ".join(parts) if parts else ""
