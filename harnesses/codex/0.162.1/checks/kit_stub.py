#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Codex static check (never a real model): Mouseion's
shared stub (lib/py/mouseion_lib/kit_stub.py, its reply grammar documented there).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

The recording proxy (proxy/recorder.py, a test instance) sits between Codex and this stub, so what Codex receives is
the proxy's own Responses translation. Stdlib only; listens on loopback only.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib.kit_stub import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
