"""A scripted stand-in for the model endpoint, for STORM's static checks (never a real model).

    python3 -I checks/storm_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

STORM sends its requests from several threads at once, so the answers go by content, not by order: the stub reads
which STORM signature a prompt is (its instruction text) and answers in that signature's output format, with words
drawn from the prompt's sha256 (the same prompt gets the same answer). A whole `chat.completion` object, not streamed,
with OpenRouter's `reasoning` and `reasoning_details` beside `content` (STORM reads only `content`).

The scenario (`script.json`) turns on the edge cases:
    {"turns": 2,                        # the writer says "Thank you so much for your help!" after this many questions
     "incomplete": ["ask"],             # these signatures answer without their output field once (dspy extends)
     "incomplete_twice": ["persona"],   # ... twice (two extension requests)
     "incomplete_always": ["lead"],     # ... always (dspy's AssertionError after three requests)
     "null": ["answer"],                # content null once (STORM's expert says sorry)
     "error": {"queries": 500},         # one HTTP error for this signature's first request
     "error_always": {"answer": 500},   # this signature always answers the error (the SDK's resends used up)
     "same_personas": false,            # the persona answer lists one editor three times (identical requests)
     "empty_outline": false,            # the outline requests answer no heading
     "urls": 2}                         # how many Wikipedia URLs the related-topics answer lists
Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0, "seen": {}}

WORDS = ("ancient", "river", "council", "festival", "harbour", "record", "season", "archive", "survey", "coalition",
         "province", "storm", "museum", "treaty", "studio", "village", "league", "journal", "monument", "census")

KINDS = [  # (kind, a text only that signature's prompt has)
    ("related", "I'm writing a Wikipedia page for a topic mentioned below"),
    ("persona", "You need to select a group of Wikipedia editors"),
    ("ask", "You are an experienced Wikipedia writer and want to edit a specific page"),
    ("ask_plain", "You are an experienced Wikipedia writer. You are chatting with an expert"),
    ("queries", "You want to answer the question using Google search"),
    ("answer", "You are an expert who can use information effectively"),
    ("outline_conv", "Improve an outline for a Wikipedia page"),
    ("outline", "Write an outline for a Wikipedia page"),
    ("section", "Write a Wikipedia section based on the collected information"),
    ("lead", "Write a lead section for the given Wikipedia page"),
    ("polish", "You are a faithful text editor"),
]


def kind_of(prompt: str) -> str:
    for k, marker in KINDS:
        if marker in prompt:
            return k
    return "?"


def words(seed: str, n: int) -> list[str]:
    h = hashlib.sha256(seed.encode()).digest()
    return [WORDS[h[i % len(h)] % len(WORDS)] for i in range(n)]


def answer(kind: str, prompt: str, cfg: dict) -> str:
    w = words(prompt, 12)
    if kind == "related":
        urls = "\n".join(f"{i + 1}. https://en.wikipedia.org/wiki/{w[i].title()}_{w[i + 1]}" for i in range(cfg.get("urls", 2)))
        return f"find pages about related events. We look at similar articles.\n\nRelated Topics: {urls}"
    if kind == "persona" and cfg.get("same_personas"):
        return "decide on editors. We pick one role.\n\nPersonas: " + "\n".join(
            f"{i}. Local {w[0]} reporter: covers the {w[1]}." for i in (1, 2, 3))
    if kind == "persona":
        return ("decide on editors. We pick a few roles.\n\nPersonas: "
                f"1. {w[0].title()} historian: focuses on the {w[1]} and its {w[2]}.\n"
                f"2. Local {w[3]} reporter: covers the {w[4]} and the people.\n"
                f"3. {w[5].title()} analyst: studies the {w[6]} data.")
    if kind in ("ask", "ask_plain"):
        turns = prompt.count("\nYou: ")
        if turns >= cfg.get("turns", 2):
            return "conclude. We have enough.\n\nQuestion: Thank you so much for your help!"
        return f"ask about the {w[0]}. We need details.\n\nQuestion: What role did the {w[1]} play in the {w[2]}?"
    if kind == "queries":
        return f"- {w[0]} {w[1]} history\n- \"{w[2]} {w[3]}\" impact\n- {w[0]} {w[1]} history"
    if kind == "answer":
        return (f"The {w[0]} was linked to the {w[1]} [1]. Records from the {w[2]} show a {w[3]} [2][1]. "
                f"Another source notes the {w[4]} [3, 1]. An unfinished sentence about the {w[5]}")
    if kind == "outline":
        if cfg.get("empty_outline"):
            return "No outline."
        return f"# Background\n## {w[0].title()} origins\n# {w[1].title()}\n- {w[2]} details\n# References"
    if kind == "outline_conv":
        if cfg.get("empty_outline"):
            return "No outline."
        return (f"# Background\n## {w[0].title()} origins [1]\n# {w[1].title()} and {w[2]}\n## {w[3].title()}\n"
                f"# Legacy\n# See also\n## Related")
    if kind == "section":
        sec = re.search(r"The section you need to write: (.*)", prompt)
        name = sec.group(1).strip() if sec else "Section"
        return (f"# {name}\nThe {w[0]} shaped the {w[1]} [1][2]. Later the {w[2]} grew [3]. Overall, a {w[3]} [9].\n"
                f"## {w[4].title()}\nA {w[5]} followed [2].\n# Summary\nIn summary it ended.")
    if kind == "lead":
        return f"The lead section: The {w[0]} is a {w[1]} [1]. It is known for the {w[2]} [2]."
    if kind == "polish":
        return "# Page\nA polished page."
    return "?"


INCOMPLETE = {  # what a signature answers when it stops before its output field
    "related": "think about related pages and what they hold", "persona": "think about the editors we need",
    "ask": "think about what to ask next", "ask_plain": "think about what to ask next",
    "queries": "", "answer": "", "outline": "", "outline_conv": "", "section": "", "lead": "", "polish": "",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status: int, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        cfg = self.server.cfg
        try:
            req = json.loads(body)
            prompt = req["messages"][-1]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            req, prompt = {}, ""
        kind = kind_of(prompt)
        # dspy's extension request repeats the prompt with the partial completion: its own kind, a different text
        with LOCK:
            i = STATE["n"]
            STATE["n"] += 1
            n_kind = STATE["seen"].get(kind, 0)
            STATE["seen"][kind] = n_kind + 1
        if cfg["log"]:
            with LOCK, open(cfg["log"], "a") as f:
                f.write(json.dumps({"n": i, "kind": kind, "path": self.path, "body": body.decode()},
                                   ensure_ascii=False) + "\n")
        err = (cfg.get("error") or {}).get(kind)
        if (cfg.get("error_always") or {}).get(kind):
            err, n_kind = (cfg["error_always"][kind]), 0
        if err and n_kind == 0:
            self._send(int(err), {"error": {"message": "scripted error", "type": "server_error", "code": int(err)}})
            return
        content: str | None = answer(kind, prompt, cfg)
        if kind in cfg.get("incomplete_always", []):
            content = INCOMPLETE.get(kind, "")
        elif kind in cfg.get("incomplete_twice", []) and n_kind < 2:
            content = INCOMPLETE.get(kind, "")
        elif kind in cfg.get("incomplete", []) and n_kind == 0:
            content = INCOMPLETE.get(kind, "")
        if kind in cfg.get("null", []) and n_kind == 0:
            content = None
        msg = {"role": "assistant", "content": content, "refusal": None, "reasoning": f"Thinking about {kind}.",
               "reasoning_details": [{"type": "reasoning.text", "text": f"Thinking about {kind}.", "format": "unknown",
                                      "index": 0}]}
        self._send(200, {"id": f"gen-stub{i}", "provider": "Stub", "model": req.get("model", "z-ai/glm-5.3-flash"),
                         "object": "chat.completion", "created": 1795592368 + i,
                         "choices": [{"logprobs": None, "finish_reason": "stop", "native_finish_reason": "stop",
                                      "index": 0, "message": msg}],
                         "usage": {"prompt_tokens": 500 + i, "completion_tokens": 50, "total_tokens": 550 + i,
                                   "cost": 0.0001, "completion_tokens_details": {"reasoning_tokens": 10}}})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {**json.load(open(a.script)), "log": a.log}
    srv.serve_forever()


if __name__ == "__main__":
    main()
