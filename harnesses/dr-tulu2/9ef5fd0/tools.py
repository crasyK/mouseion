"""DR Tulu 2's two tools, rebuilt from the world's raw answers: what drtulu2/environment.py (BrowseCompEnvironment,
url references, query_only search) and literegistry-tool-client 0.1.2 (SearchClient, FetchClient,
TerminalExecutionClient, WebTerminalExecutionClient, WebAssetStore, the output rendering) do between the model's call
and the tool message. The world is the search-and-terminal service's HTTP answers (runs/2026-12-10-dr-tulu2-rec1/
mouseion_tap.py) and the asset store's uuid4 draws (sitecustomize.py); every text the model sees is made here.

Each POST the client would send is written as aiohttp's `json=` writes it (`json.dumps` with its defaults) and must
equal the logged request text, in order; the logged status and body are the answer. The client's transport sends a
request again on 429, 502 and 503 and on any other status of 400 or more until its third try (0.5 s, then 1 s
between them), then raises `<name> failed with HTTP <status> at <url>: <body, first 1,000 characters>`.

Ported from DR Tulu 2 (Apache-2.0, Copyright 2026 Allen Institute for AI) and literegistry-tool-client 0.1.2 (Apache-2.0).
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

RETRYABLE = frozenset({429, 502, 503})


class World(Exception):
    """The world log doesn't hold what the copy asks for (a request it never logged, or one that differs)."""


class WorldLog:
    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.start = next((e for e in entries if e.get("kind") == "start"), None)
        self.http = [e for e in entries if e.get("kind") == "http"]
        self.uuids = [e["value"] for e in entries if e.get("kind") == "uuid4"]
        self.h = 0
        self.u = 0

    def post(self, path: str, text: str) -> dict[str, Any]:
        if self.h >= len(self.http):
            raise World(f"no logged exchange left for POST {path} {text[:120]}")
        e = self.http[self.h]
        if e["method"] != "POST" or e["path"] != path or e.get("req") != text:
            raise World(f"exchange {e.get('n')}: logged POST {e.get('path')} {str(e.get('req'))[:160]!r}, "
                        f"the copy sends POST {path} {text[:160]!r}")
        self.h += 1
        return e

    def uuid4(self) -> str:
        if self.u >= len(self.uuids):
            raise World("no logged uuid4 left for the asset store")
        self.u += 1
        return self.uuids[self.u - 1]

    def left(self) -> str:
        parts = []
        if self.h < len(self.http):
            parts.append(f"{len(self.http) - self.h} HTTP exchange(s)")
        if self.u < len(self.uuids):
            parts.append(f"{len(self.uuids) - self.u} uuid4 draw(s)")
        return ", ".join(parts)


class Transport:
    """ToolClient._post_with_retries_async against the world log (max_retries 3)."""

    def __init__(self, world: WorldLog, service: str, max_retries: int = 3) -> None:
        self.world, self.service, self.max_retries = world, service.rstrip("/"), max_retries

    def post(self, name: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        text = json.dumps(payload)
        url = self.service + path
        for attempt in range(self.max_retries):
            e = self.world.post(path, text)
            status, resp = int(e["status"]), e.get("resp", "")
            if status in RETRYABLE and attempt < self.max_retries - 1:
                continue
            if status >= 400:
                if attempt == self.max_retries - 1:
                    raise RuntimeError(f"{name} failed with HTTP {status} at {url}: {resp[:1000]}")
                continue
            try:
                result = json.loads(resp)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"{name} response was not valid JSON") from exc
            if not isinstance(result, dict):
                raise RuntimeError(f"{name} response was not a JSON object")
            return result
        raise RuntimeError("unreachable")


# ---------------------------------------------------------------- rendering (environment.py, output.py)

def format_search_output(output: Mapping[str, Any]) -> str:
    data = output.get("data") or {}
    results: Any = []
    if isinstance(data, Mapping):
        results = data.get("organic") or data.get("results") or []
    if not isinstance(results, list):
        results = []
    results = [r for r in results if isinstance(r, Mapping)]
    if not results:
        return json.dumps(dict(output), ensure_ascii=False)
    rendered = []
    for r in results:
        title = str(r.get("title") or "Untitled result").strip()
        snippet = str(r.get("snippet") or r.get("description") or "").strip()
        url = str(r.get("link") or r.get("url") or "").strip()
        lines = [f"**{title}**"]
        if snippet:
            lines.append(snippet)
        if url:
            lines.append(f"Source: {url}")
        rendered.append("\n".join(lines))
    return "\n\n".join(rendered)


def terminal_output_to_tool_content(out: Mapping[str, Any]) -> str:
    payload = {
        "execution_time": out.get("execution_time"),
        "exit_code": out.get("exit_code"),
        "stderr": out.get("stderr") or "",
        "stdout": out.get("stdout") or "",
        "success": bool(out.get("success", False)),
        "truncated": bool(out.get("truncated", False)),
        "truncated_characters": int(out.get("truncated_characters", 0) or 0),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def terminal_error(stderr: str) -> dict[str, Any]:
    return {"success": False, "stdout": "", "stderr": stderr, "exit_code": 1}


def parse_asset_cat_command(command: str) -> tuple[list[str], str]:
    m = re.match(r"^\s*cat\s+(.+?)\s*$", command, flags=re.DOTALL)
    if m is None:
        return [], command
    ids_text, sep, pipeline = m.group(1).partition("|")
    ids = ids_text.split()
    if not ids:
        return [], command
    return ids, pipeline.strip() if sep and pipeline.strip() else "cat"


def parse_browse_command(command: str) -> tuple[str | None, str]:
    m = re.match(r"^\s*browse\s+(\S+)(?:\s*\|\s*(.*?))?\s*$", command, flags=re.DOTALL)
    if m is None:
        return None, command
    return m.group(1), m.group(2).strip() if m.group(2) else "cat"


class AssetError(Exception):
    pass


# ---------------------------------------------------------------- the tools

class Tools:
    """One rollout's tool state: the page cache (WebAssetStore), the clients' settings from the run's config."""

    def __init__(self, world: WorldLog, service: str, *, num_results: int = 10, truncation: int = 10000,
                 model_path: str = "localsearch:browsecomp-plus") -> None:
        self.world = world
        self.t = Transport(world, service)
        self.search_url = "/search"
        self.num_results, self.truncation, self.model_path = num_results, truncation, model_path
        self.assets: dict[str, dict[str, Any]] = {}
        self.by_url: dict[str, str] = {}

    # SearchClient.execute, then _format_search_output (the closure `search(query)` of the query_only interface)
    def search(self, args: dict[str, Any]) -> str:
        extra = [k for k in args if k != "query"]
        if extra:
            raise TypeError(f"BrowseCompEnvironment.__init__.<locals>.search() got an unexpected keyword argument "
                            f"'{extra[0]}'")
        if "query" not in args:
            raise TypeError("BrowseCompEnvironment.__init__.<locals>.search() missing 1 required positional argument: "
                            "'query'")
        query = args["query"]
        if not query:
            raise ValueError("query is required")
        payload = {"mode": "query", "query": query, "num_results": self.num_results, "parameters": {},
                   "model_path": self.model_path}
        return format_search_output(self.t.post("Search request", self.search_url, payload))

    def terminal(self, command: str, contents: Any) -> dict[str, Any]:
        return self.t.post("Terminal execution", "/terminal",
                           {"contents": "" if contents is None else str(contents), "command": command,
                            "truncation": self.truncation})

    def fetch(self, url: str) -> dict[str, Any]:
        url = str(url or "").strip()
        if not url:
            raise ValueError("url is required")
        return self.t.post(f"Gateway URL fetch request ({self.model_path})", self.search_url,
                           {"mode": "url", "url": url, "model_path": self.model_path})

    def add_url(self, url: str) -> str:
        if url not in self.by_url:
            aid = f"asset_{self.world.uuid4()}"
            self.assets[aid] = {"url": url}
            self.by_url[url] = aid
        return self.by_url[url]

    def content_for_asset(self, aid: str) -> str:
        if aid not in self.assets:
            raise AssetError(f"cat: {aid}: No such file or directory")
        asset = self.assets[aid]
        if asset.get("content") is not None:
            return str(asset["content"])
        url = asset.get("url")
        if not isinstance(url, str) or not url:
            raise AssetError(f"cat: {aid}: asset has no URL")
        try:
            out = self.fetch(url)
        except Exception as error:  # noqa: BLE001
            raise AssetError(f"cat: {aid}: failed to fetch {url}: {error}") from error
        if out.get("success") is not True:
            raise AssetError(f"cat: {aid}: failed to fetch {url}: {out.get('error', 'request failed')}")
        data = out.get("data")
        content = None
        if isinstance(data, Mapping):
            c = data.get("content", data.get("text"))
            content = None if c is None else str(c)
        if content is None:
            raise AssetError(f"cat: {aid}: fetched response did not contain content")
        asset["content"] = content
        return content

    # WebTerminalExecutionClient.execute (no documents: url references)
    def webterminal_raw(self, command: str) -> dict[str, Any]:
        ids, pipeline = parse_asset_cat_command(command)
        if not ids:
            url, pipeline = parse_browse_command(command)
            if url is None:
                return self.terminal(command, None)
            aid = self.add_url(url)
            try:
                content = self.content_for_asset(aid)
            except AssetError as e:
                return terminal_error(str(e))
            return self.terminal(pipeline, content)
        try:
            contents = [self.content_for_asset(a) for a in ids]
        except AssetError as e:
            return terminal_error(str(e))
        return self.terminal(pipeline, "\n\n".join(contents))

    def webterminal(self, args: dict[str, Any]) -> str:
        command = args["command"]   # a missing command: KeyError, "'command'"
        out = self.webterminal_raw(command)
        if not isinstance(out, Mapping):
            raise TypeError("webterminal client returned a non-object response")
        return terminal_output_to_tool_content(dict(out))


def error_text(e: BaseException) -> str:
    """The environment's error_formatter: f"{e}"."""
    return f"{e}"
