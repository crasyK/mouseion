#!/usr/bin/env python3
"""Make the static check's altered recordings from capture.py's recordings (scratch dir as for static_check.sh).

    python3 -I tamper.py <scratch dir>

- `onebyte/recording.jsonl`: s2-quirks with one byte changed in Prime's second request (the repaired argument text
  of an earlier call: `print(1)` → `print(9)`); the replay must fail at that request and member.
- `badheader/recording.jsonl`: s1-basic with request 2's `x-acp-model-request-id` no longer equal to its
  `idempotency-key`; the replay must report the header.
- `synthetic-cut/recording.jsonl`: s6-compact with its last entry (the refine review) as the proxy writes a call whose
  client hung up before the answer (`client_disconnected`, no response: Harbor's teardown); the replay must pass.
- `synthetic-extra/recording.jsonl`: s1-basic plus a keyless `GET /v1/models` the proxy answered itself; Prime never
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
    (S / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


e = lines(S / "runs" / "s2-quirks" / "recording.jsonl")
t = e[1]["req_text"]
old = '"arguments":"{\\"code\\":\\"print(1)\\"}"'
assert t.count(old) == 1, "the argument text to change is not in request 2"
e[1]["req_text"] = t.replace(old, old.replace("print(1)", "print(9)"))
put("onebyte", e)

e = lines(S / "runs" / "s1-basic" / "recording.jsonl")
h = e[1]["req_headers"]
h["x-acp-model-request-id"] = "0" * 32
put("badheader", e)

e = lines(S / "runs" / "s6-compact" / "recording.jsonl")
assert "automatic /refine review gate" in e[-1]["req_text"]
e[-1].update({"client_disconnected": True, "error": "client hung up before the answer ended", "status": 200,
              "resp_text": ""})
put("synthetic-cut", e)

e = lines(S / "runs" / "s1-basic" / "recording.jsonl")
extra = {"seq": len(e) + 1, "ts": e[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
         "req_headers": {"accept": "*/*"}, "req_text": "", "status": 401, "resp_headers": {},
         "resp_text": '{"error":"missing key"}', "answered_by": "proxy", "auth": "missing", "ttfb_s": 0.0, "latency_s": 0.0}
put("synthetic-extra", e + [extra])
print("onebyte, badheader, synthetic-cut, synthetic-extra written")
