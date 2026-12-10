#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Vanna static check (never a real model): Mouseion's
shared stub (lib/py/mouseion_lib/kit_stub.py, its reply grammar documented there), plus one thing Vanna's scenarios
need: `@FILE@` in a reply's call arguments becomes the last `query_results_<8>.csv` name the request's messages show
(RunSqlTool names its files with uuid4, so a script can't know them).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

The recording proxy (proxy/recorder.py, a test instance) sits between Vanna and this stub. Stdlib only; listens on
loopback only.
"""
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import kit_stub  # noqa: E402

FILE = re.compile(r"query_results_[0-9a-f]{8}\.csv")
_post = kit_stub.Handler.do_POST


def do_POST(self):
    n = int(self.headers.get("content-length") or 0)
    body = self.rfile.read(n)
    self.rfile = io.BytesIO(body)
    names = FILE.findall(body.decode("utf-8", "replace"))
    i = kit_stub.STATE["n"]
    replies = self.server.cfg["replies"]
    if names and i < len(replies):
        replies[i] = json.loads(json.dumps(replies[i]).replace("@FILE@", names[-1]))
    _post(self)


kit_stub.Handler.do_POST = do_POST

if __name__ == "__main__":
    sys.exit(kit_stub.main())
