#!/usr/bin/env python3
"""A scripted stand-in for the Chat Completions endpoint behind a test recorder, for ChatDev's static check (never a
real model): Mouseion's shared stub (lib/py/mouseion_lib/kit_stub.py, its reply grammar documented there), with the
reply chosen by a policy instead of a fixed list, since ChatDev's graph decides which role asks next.

    chatdev_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

scenario.json: {"policy": "<name in POLICIES>", "seed": n, ...}. Every policy sees the translated Chat request (the
recorder turns ChatDev's Responses requests into Chat ones) and returns one kit_stub reply. Stdlib only; loopback.
"""
import io
import json
import random
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import kit_stub  # noqa: E402

LOCK = threading.Lock()
ROLE = re.compile(r"You are (Programmer|Code Reviewer|Software Test Engineer|Chief Product Officer|Chief Executive Officer)\.")


def role_of(req):
    for m in req.get("messages", []):
        if m.get("role") == "system":
            g = ROLE.search(m.get("content") or "")
            if g:
                return g.group(1)
    return "?"


def last_user(req):
    for m in reversed(req.get("messages", [])):
        if m.get("role") == "user":
            c = m.get("content")
            return c if isinstance(c, str) else json.dumps(c)
    return ""


def tail_tools(req):
    n = 0
    for m in reversed(req.get("messages", [])):
        if m.get("role") == "tool":
            n += 1
        elif m.get("role") == "assistant" and m.get("tool_calls"):
            continue
        else:
            break
    return n


CODE = 'def main():\n    """Entry point."""\n    print("hello \\u00e9 world")\n\n\nif __name__ == "__main__":\n    main()\n'


def call(i, name, args):
    return {"id": f"call_{i:04d}_{name}", "name": name, "arguments": json.dumps(args, ensure_ascii=False)}


def random_policy(cfg, i, req):
    rnd = random.Random(cfg.get("seed", 0) * 100003 + i)
    tools = [t["function"]["name"] for t in req.get("tools", [])]
    role = role_of(req)
    budget = cfg.get("budget", 120)
    reasoning = f"thinking {i} for {role}"
    if i >= budget:  # wind down: every node ends on the keywords that leave its loop
        return {"reasoning": reasoning, "content": "<INFO> Finished\n<INFO> FINISHED"}
    nt = tail_tools(req)
    if nt < cfg.get("max_tool_rounds", 2) and tools and rnd.random() < cfg.get("p_tools", 0.6):
        k = 1 if rnd.random() < 0.7 else 2
        calls = []
        for j in range(k):
            name = rnd.choice(tools)
            calls.append(call(i * 10 + j, name, ARGS.get(name, lambda r: {})(rnd)))
        return {"reasoning": reasoning, "content": rnd.choice(["", "Let me use a tool."]), "calls": calls}
    texts = ["Here is my review: add input validation.", "<INFO> Finished", "<INFO> FINISHED",
             "The code ran; no bugs found. <INFO> Finished", "Bug: main.py prints the wrong text.",
             "Manual written to manual.md — done ✓ (café)."]
    return {"reasoning": reasoning, "content": rnd.choice(texts)}


ARGS = {
    "save_file": lambda r: {"path": r.choice(["main.py", "util/helper.py"]), "content": CODE},
    "read_file_segment": lambda r: {"path": "main.py", "start_line": 1, "line_count": 5},
    "list_directory": lambda r: {"path": "."},
    "describe_available_files": lambda r: {},
    "search_in_files": lambda r: {"pattern": "main"},
    "create_folder": lambda r: {"path": "util"},
    "delete_path": lambda r: {"path": "nothing.txt"},
    "apply_text_edits": lambda r: {"path": "main.py", "edits": [{"start_line": 3, "end_line": 3, "replacement": '    print("hi")'}]},
    "uv_run": lambda r: {"script": "main.py", "timeout_seconds": 5},
    "init_python_env": lambda r: {},
    "install_python_packages": lambda r: {"packages": ["requests"]},
}

SLEEP = "import time\nprint('started', flush=True)\ntime.sleep(30)\n"
EDGE = [  # the first execution (Programmer Coding, all eleven tools) walks these, one reply each
    [call(0, "save_file", {"path": "sleep.py", "content": SLEEP})],
    [call(1, "uv_run", {"script": "sleep.py", "timeout_seconds": 2})],                 # a time-out
    [{"id": "call_0002_list_directory", "name": "list_directory", "arguments": "{not json"}],   # ChatDev runs it with {}
    [call(3, "run_shell", {"command": "ls"})],                                          # a tool it doesn't offer
    [call(4, "install_python_packages", {"packages": ["-e", "x"]})],                    # the port's own ValueError
    [call(5, "uv_run", {"module": "json.tool", "script": "main.py"})],
    [call(6, "uv_run", {"script": "../outside.py"})],
    [call(7, "uv_run", {"script": "main.py", "shell": True})],                          # an unexpected keyword
    [call(8, "install_python_packages", {})],                                           # a missing argument
    [call(9, "init_python_env", {"python_version": "3.12"}), call(10, "uv_run", {"module": "json.tool", "args": ["--help"]})],
]


def edge_policy(cfg, i, req):
    if i < len(EDGE):
        return {"reasoning": f"edge {i}", "content": "", "calls": EDGE[i]}
    return random_policy(cfg, i, req)


def loop_policy(cfg, i, req):
    """The first execution calls a tool in all of its first 51 replies: ChatDev runs 50 rounds and returns the 51st
    reply with its calls unrun (tool_loop_limit 50); everything after winds down."""
    if i <= 50:
        return {"reasoning": f"loop {i}", "content": f"round {i}", "calls": [call(i, "list_directory", {"path": "."})]}
    return {"reasoning": f"r {i}", "content": "<INFO> Finished\n<INFO> FINISHED"}


POLICIES = {"random": random_policy, "edge": edge_policy, "loop": loop_policy}
_post = kit_stub.Handler.do_POST


SERIAL = threading.Lock()  # one request at a time, so the reply index and the stub's own counter agree


def do_POST(self):
    with SERIAL:
        _do_post(self)


def _do_post(self):
    n = int(self.headers.get("content-length") or 0)
    body = self.rfile.read(n)
    self.rfile = io.BytesIO(body)
    cfg = self.server.cfg
    with kit_stub.LOCK:
        i = kit_stub.STATE["n"]
    try:
        req = json.loads(body)
    except ValueError:
        req = {}
    reply = POLICIES[cfg["scenario"]["policy"]](cfg["scenario"], i, req)
    while len(cfg["replies"]) <= i:
        cfg["replies"].append(None)
    cfg["replies"][i] = reply
    _post(self)


kit_stub.Handler.do_POST = do_POST


def main() -> int:
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        return 2
    srv = ThreadingHTTPServer((host, int(port)), kit_stub.Handler)
    srv.cfg = {"scenario": json.load(open(a.script)), "replies": [], "log": a.log}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
