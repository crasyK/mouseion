#!/usr/bin/env python3
"""A SearXNG stand-in that answers from a world log's recorded searches (by request path, each once, in order),
appending its own `search` lines to another world log in bcp_searxng_server.py's format. For deerflow_side.py's
`replay:` scenarios: DeerFlow's own code searching as it did in the recorded run, without the BrowseComp-Plus index.

    replay_search.py --from WORLD --world OUT --port PORT
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--from", dest="src", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--port", type=int, required=True)
    a = p.parse_args()
    rec = [json.loads(x) for x in open(a.src, encoding="utf-8") if x.strip()]
    rec = [e for e in rec if e.get("kind") == "search"]
    used: set[int] = set()
    lock = threading.Lock()
    seq = [0]

    class H(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            t0 = time.time()
            with lock:
                hit = next((i for i, e in enumerate(rec) if i not in used and e["path"] == self.path), None)
                if hit is not None:
                    used.add(hit)
                seq[0] += 1
                n = seq[0]
            if hit is None:
                status, body = 404, json.dumps({"error": f"not in the recorded world: {self.path}"})
            else:
                status, body = int(rec[hit]["status"]), rec[hit]["resp_text"]
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            with lock, open(a.world, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "search", "seq": str(n), "ts": str(t0), "method": "GET", "path": self.path,
                                    "status": str(status), "resp_headers": "{}", "resp_text": body,
                                    "ts_end": str(time.time())}, ensure_ascii=False) + "\n")

        def log_message(self, *x) -> None:  # noqa: ANN002
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"replay search on 127.0.0.1:{a.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
