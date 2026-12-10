"""Derived recordings for the static check, from the scenario captures in <scratch>:

    python3 -I checks/tamper.py <scratch>

- onebyte/: s01-basic with one byte of request 3's argument text changed (`"pwd && ls -la"` → `"pwd && ls -lb"` in the
  call the SDK sent back): both verdicts must fail there;
- synthetic-abandoned/: s03-retry with its first answer replaced by an abandoned call (no status, `client_disconnected`):
  the SDK retries a connection error with the same body, so the replay must stay identical;
- synthetic-extra/: s04-noeffort with one more chat request after the last: it must be reported as not replayed;
- synthetic-400/: s02-args cut after request 3, whose answer is an HTTP 400 (not retried): the copy must end there as
  the SDK's run does.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

S = Path(sys.argv[1])


def read(name: str) -> list[dict]:
    return [json.loads(x) for x in (S / name / "recording.jsonl").read_text().split("\n") if x.strip()]


def write(name: str, lines: list[dict]) -> None:
    (S / name).mkdir(exist_ok=True)
    (S / name / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines))


lines = read("s01-basic")
e = lines[2]
old = '\\"pwd && ls -la\\"'
assert e["req_text"].count(old) == 1, "the argument text to change is not in request 3"
e["req_text"] = e["req_text"].replace(old, '\\"pwd && ls -lb\\"')
write("onebyte", lines)

lines = read("s03-retry")
first = lines[0]
for k in ("status", "resp_text", "resp_headers", "ttfb_s"):
    first.pop(k, None)
first["client_disconnected"] = True
first["error"] = "client disconnected (synthetic)"
write("synthetic-abandoned", lines)

lines = read("s04-noeffort")
extra = dict(lines[-1])
extra["seq"] = lines[-1]["seq"] + 1
write("synthetic-extra", lines + [extra])

lines = read("s02-args")[:3]
lines[-1]["status"] = 400
lines[-1]["resp_text"] = json.dumps({"error": {"message": "context length exceeded (synthetic)", "type": "invalid_request_error"}})
write("synthetic-400", lines)
print("wrote onebyte, synthetic-abandoned, synthetic-extra, synthetic-400")
