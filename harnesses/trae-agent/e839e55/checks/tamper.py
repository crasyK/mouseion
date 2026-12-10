#!/usr/bin/env python3
"""Make the static check's altered recordings from capture.py's recordings (scratch dir as for static_check.sh).

    python3 -I tamper.py <scratch dir>

- `onebyte/recording.jsonl`: s1-basic with one byte changed in Trae's second request (the argument text of an earlier
  call: `echo hi` → `echo hj`); the replay must fail at that request and member.
- `synthetic-cut/recording.jsonl`: s1-basic with its last entry as the proxy writes a call whose client hung up
  (`client_disconnected`, `status: null`, no answer: a trial killed by its timeout); the replay must pass as far as
  recorded.
- `synthetic-exhausted/recording.jsonl`: s4-errors's first request answered HTTP 500 33 times (1 + 10 attempts of
  Trae's retry_with, each with the SDK's 2 retries) and nothing after: Trae's step fails and its run ends; the replay
  must pass as complete.
- `synthetic-short/recording.jsonl`: the same with 32: Trae would send it once more, so the replay passes only as far
  as recorded.
- `synthetic-extra/recording.jsonl`: s1-basic plus a keyless `GET /v1/models` the proxy answered itself; Trae never
  sends one, so the replay must report it (wire not identical).
"""
import json
import sys
from pathlib import Path

S = Path(sys.argv[1])


def lines(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().split("\n") if l.strip()]


def put(name: str, entries: list[dict]) -> None:
    (S / name).mkdir(exist_ok=True)
    for i, e in enumerate(entries):
        e["seq"] = i + 1
    (S / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


e = lines(S / "s1-basic" / "recording.jsonl")
t = e[1]["req_text"]
old = '"arguments":"{\\"command\\": \\"echo hi\\", \\"restart\\": false}"'
assert t.count(old) == 1, "the argument text to change is not in request 2"
e[1]["req_text"] = t.replace(old, old.replace("echo hi", "echo hj"))
put("onebyte", e)

e = lines(S / "s1-basic" / "recording.jsonl")
e[-1].update({"client_disconnected": True, "status": None, "resp_text": "", "resp_headers": {},
              "error": "client hung up before the answer"})
put("synthetic-cut", e)

e = lines(S / "s4-errors" / "recording.jsonl")
assert e[0]["status"] == 500
put("synthetic-exhausted", [dict(e[0]) for _ in range(33)])
put("synthetic-short", [dict(e[0]) for _ in range(32)])

e = lines(S / "s1-basic" / "recording.jsonl")
extra = {"seq": len(e) + 1, "ts": e[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
         "req_headers": {"user-agent": "OpenAI/Python 1.86.0"}, "req_text": "", "status": 401, "resp_headers": {},
         "resp_text": '{"error":"missing key"}', "answered_by": "proxy", "auth": "missing", "ttfb_s": 0.0,
         "latency_s": 0.0}
put("synthetic-extra", e + [extra])
print("onebyte, synthetic-cut, synthetic-exhausted, synthetic-short, synthetic-extra written")
