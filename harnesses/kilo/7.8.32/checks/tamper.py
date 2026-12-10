#!/usr/bin/env python3
"""The one-byte change and the synthetic recordings of the Kilo CLI 7.8.32 static check.

    python3 -I tamper.py <scratch dir>

From the recordings capture.py made of Kilo's own binary (`<scratch>/<scenario>/recording.jsonl`), in the
recorder's format:
- onebyte/: s1-basic with one byte of an earlier call's argument text changed in request 2 (`wc -l` → `wc -L`): the
  replay must report exactly that difference;
- synthetic-cut/: s5-title cut where Harbor's agent timeout would kill Kilo: request 4 abandoned (client gone, no
  answer, as the recorder writes it on a hang-up), nothing after: TOKEN-IDENTICAL AS FAR AS RECORDED;
- synthetic-notitle/: s5-title without its title request (Kilo exited before sending it): TOKEN-IDENTICAL;
- synthetic-extra/: s5-title plus a keyless probe the copy never sends (`GET /v1/models`, answered 404 by the proxy):
  the tokens stay identical and the wire verdict names the extra request.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def lines(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().split("\n") if l.strip()]


def write(scratch: Path, name: str, entries: list[dict]) -> None:
    d = scratch / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "recording.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


def main() -> int:
    s = Path(sys.argv[1])
    base = lines(s / "s1-basic" / "recording.jsonl")
    e = base[1]
    old = 'wc -l notes.txt'
    assert e["req_text"].count(old) == 1, "request 2 should carry the first call's command once"
    e["req_text"] = e["req_text"].replace(old, "wc -L notes.txt")
    write(s, "onebyte", base)

    title = lines(s / "s5-title" / "recording.jsonl")
    assert len(title) == 5 and "You are a title generator" in title[4]["req_text"]
    cut = [dict(x) for x in title[:4]]
    cut[3].update(status=None, resp_text="", resp_headers=None, ttfb_s=None, client_disconnected=True)
    write(s, "synthetic-cut", cut)
    write(s, "synthetic-notitle", title[:4])
    probe = {"seq": 6, "ts": title[-1]["ts"] + 0.5, "method": "GET", "path": "/models", "url_path": "/v1/models",
             "req_headers": {"User-Agent": "probe"}, "req_text": "", "status": 404, "resp_headers": {},
             "resp_text": "", "answered_by": "proxy", "keyless": True}
    write(s, "synthetic-extra", title + [probe])
    print("onebyte, synthetic-cut, synthetic-notitle, synthetic-extra written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
