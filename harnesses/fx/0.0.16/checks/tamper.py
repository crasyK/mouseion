#!/usr/bin/env python3
"""Recordings derived from s01-basic's capture (the binary's own), for the static check:

    python3 -I tamper.py <scratch dir>     (reads <scratch>/s01-basic/recording.jsonl)

- onebyte: one byte changed in request 2 (inside the first call's argument text): replay must fail there;
- synthetic-abandoned: request 2 first recorded as a call fx abandoned (`client_disconnected`, no status), then
  re-sent: replay must pass (identical re-send);
- synthetic-recovery: request 2 first recorded with a stream that broke after some text (the recorder's `error`), then
  re-sent with fx's recovery prompt last and answered; request 3 as recorded (the prompt is gone again): replay must
  pass;
- synthetic-extra: a request after fx's final reply: replay must report it as not replayed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROMPT = ("The previous response was interrupted. Restart that response from the beginning using the completed tool "
          "results above. Do not repeat completed tool actions.")


def write(d: Path, lines: list[dict]) -> None:
    d.mkdir(parents=True, exist_ok=True)
    for i, e in enumerate(lines):
        e["seq"] = i + 1
    (d / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines))


def main() -> int:
    s = Path(sys.argv[1])
    src = [json.loads(l) for l in (s / "s01-basic" / "recording.jsonl").read_text().split("\n") if l.strip()]
    # one byte: a space inside request 2's first argument text ("{\"action\": \"run\"" → "{\"action\":  \"run\"")
    lines = [dict(e) for e in src]
    t = lines[1]["req_text"]
    i = t.index('\\"action\\": \\"run\\"')
    lines[1]["req_text"] = t[:i] + t[i:].replace('\\"action\\": ', '\\"action\\":  ', 1)
    write(s / "onebyte", lines)
    # abandoned, then re-sent
    lines = [dict(e) for e in src]
    gone = {**lines[1], "status": None, "resp_text": "", "resp_headers": None, "client_disconnected": True}
    write(s / "synthetic-abandoned", [lines[0], gone] + lines[1:])
    # a broken stream after text, then the re-send with the recovery prompt
    lines = [dict(e) for e in src]
    broken = {**lines[1], "error": "IncompleteRead: IncompleteRead(0 bytes read)",
              "resp_text": lines[1]["resp_text"].split("data: [DONE]")[0].rsplit("data:", 3)[0]}
    body = json.loads(lines[1]["req_text"])
    body["messages"].append({"role": "user", "content": PROMPT})
    again = {**lines[1], "req_text": json.dumps(body, ensure_ascii=False, separators=(",", ":"))}
    write(s / "synthetic-recovery", [lines[0], broken, again] + lines[2:])
    # an extra request after the last
    lines = [dict(e) for e in src]
    write(s / "synthetic-extra", lines + [dict(lines[-1])])
    print("  onebyte, synthetic-abandoned, synthetic-recovery, synthetic-extra written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
