"""Mouseion's shared runner library (Python), the twin of `lib/ts/src/` and `lib/rs/` (the user's decision 20).

What every entry's bare runner did the same way, behind small interfaces; an entry keeps only what is its harness's:

    recording   the proxy's lines: read, select requests, url paths, answered or not
    compare     normalise, diff, first byte difference, and `Tally` (one request against its recording)
    verdict     the verdict lines `tools/verify.py` reads (token and wire), and `Report`
    sse         server-sent events split as the recording proxy splits them
    chat        Chat Completions: the stream accumulated, an unstreamed reply, tool results in a recorded request,
                tool declarations, compact JSON
    harness     load a harness file (host values filled, checked), a hook's `with`, the text of the hook that ended
    kit_stub    the scripted KIT Chat Completions endpoint the static checks run behind the recorder
    capture     ports, the recorder's test instance and the stub started and stopped for a static check

An entry imports it with `sys.path.insert(0, str(<mouseion>/"lib"/"py"))` (also under `python3 -I`).
"""
from __future__ import annotations

from pathlib import Path

LIB = Path(__file__).resolve().parent
MOUSEION = LIB.parents[2]
