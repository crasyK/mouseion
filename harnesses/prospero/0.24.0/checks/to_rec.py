#!/usr/bin/env python3
"""A capture (requests.jsonl of checks/pc/fakeprov.py) as a recording in the proxy's format (proxy/README.md)."""
import base64
import json
import sys

src, dst = sys.argv[1], sys.argv[2]
with open(dst, "w") as out:
    for seq, line in enumerate(open(src), 1):
        r = json.loads(line)
        p = r["path"].split("/r/TRIAL", 1)[-1]
        chat = r["method"] == "POST" and p.endswith("/chat/completions")
        models = '{"object": "list", "data": [{"id": "z-ai/glm-5.3-flash", "object": "model", "context_length": 202752}]}'
        rec = {"seq": seq, "method": r["method"], "path": p[3:] if p.startswith("/v1") else p, "url_path": p,
               "req_text": base64.b64decode(r["body_b64"]).decode(), "status": 200 if chat or p.endswith("/models") else 404,
               "resp_text": r.get("resp") if chat else models}
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
