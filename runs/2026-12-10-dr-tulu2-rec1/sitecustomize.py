"""Mouseion's observer for DR Tulu 2's client processes (on PYTHONPATH in the client container only).

The asset store (literegistry_tool_client.asset_store, `from uuid import uuid4`) names each fetched page
`asset_<uuid4 hex>`; the name reaches the model only inside a failed fetch's text ("cat: asset_…: failed to fetch …").
This wraps uuid.uuid4 before anything imports it and writes each value drawn from that module to the world log
({"kind": "uuid4", "value": hex}); every other caller gets its value untouched and unlogged. Nothing else changes.
Runs in the main process and in the environment server prime-rl starts (multiprocessing), since both import site.
"""
import json
import os
import sys
import time
import uuid

_LOG = os.environ.get("MOUSEION_WORLD_LOG")
_real = uuid.uuid4


def _uuid4():
    value = _real()
    if _LOG:
        caller = sys._getframe(1).f_globals.get("__name__", "")
        if caller == "literegistry_tool_client.asset_store":
            with open(_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "pid": os.getpid(), "kind": "uuid4", "value": value.hex}) + "\n")
    return value


if _LOG:
    uuid.uuid4 = _uuid4
