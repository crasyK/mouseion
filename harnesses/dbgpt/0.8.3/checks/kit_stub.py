#!/usr/bin/env python3
"""A scripted stand-in for the Chat Completions endpoint, for the DB-GPT static check (never a real model): Mouseion's
shared stub (lib/py/mouseion_lib/kit_stub.py, its reply grammar documented there), plus what DB-GPT needs:

- `POST …/embeddings` (DB-GPT embeds each data source's summary when it is registered, the built-in examples at start
  too) is answered with a fixed 1,536-dimension vector per input, derived from the input's sha256, and takes no reply
  of the script;
- `@ARTIFACT@` in a reply's call arguments becomes the last `sql-<32 hex>` artifact id the request shows.

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Stdlib only; listens on loopback only.
"""
import hashlib
import io
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import kit_stub  # noqa: E402

ART = re.compile(r"sql-[0-9a-f]{32}")
_post = kit_stub.Handler.do_POST


def vector(text: str) -> list[float]:
    out, k = [], 0
    while len(out) < 1536:
        h = hashlib.sha256(f"{k}:{text}".encode()).digest()
        out += [round(v / 2**31 - 1, 6) for v in struct.unpack(">8I", h)]
        k += 1
    return out[:1536]


def do_POST(self):
    n = int(self.headers.get("content-length") or 0)
    body = self.rfile.read(n)
    if self.path.rstrip("/").endswith("/embeddings"):
        req = json.loads(body or b"{}")
        inp = req.get("input")
        inputs = inp if isinstance(inp, list) else [inp]
        data = json.dumps({"object": "list", "model": req.get("model"), "usage": {"prompt_tokens": 1, "total_tokens": 1},
                           "data": [{"object": "embedding", "index": i, "embedding": vector(str(x))}
                                    for i, x in enumerate(inputs)]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return
    self.rfile = io.BytesIO(body)
    ids = ART.findall(body.decode("utf-8", "replace"))
    i = kit_stub.STATE["n"]
    replies = self.server.cfg["replies"]
    if ids and i < len(replies):
        replies[i] = json.loads(json.dumps(replies[i]).replace("@ARTIFACT@", ids[-1]))
    _post(self)


kit_stub.Handler.do_POST = do_POST

if __name__ == "__main__":
    sys.exit(kit_stub.main())
