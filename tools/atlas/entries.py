"""Where the atlas finds entries: the tree, not a hard-coded list.

An entry is a folder `harnesses/<name>/` in this repo or, when the private collection is checked out at `private/`,
in `private/harnesses/<name>/`; the private ones are the entries found there. With `private/` present the atlas
reads every entry and writes its datasets into `private/tools/atlas/` (the full set stays in the private
collection); without it, or with MOUSEION_ATLAS_PUBLIC=1, it reads this repo's entries and writes into
`tools/atlas/`. Recordings come from $MOUSEION_RECORDINGS (default `recordings/`).

Private entries' display names and rounds live in `private/tools/atlas/meta.json`, and the study scripts' hand data
for them in the full-set copies `private/tools/atlas/*.full-set`, so no private name is written into this folder's
code.
"""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "private"
WITH_PRIVATE = PRIVATE.is_dir() and not os.environ.get("MOUSEION_ATLAS_PUBLIC")
COLLECTIONS = [ROOT] + ([PRIVATE] if WITH_PRIVATE else [])
RECORDINGS = Path(os.environ.get("MOUSEION_RECORDINGS") or ROOT / "recordings")
PUBLIC_OUT = ROOT / "tools" / "atlas"
OUT = PRIVATE / "tools" / "atlas" if WITH_PRIVATE else PUBLIC_OUT


def entries() -> dict[str, Path]:
    """Entry name -> the collection root that holds it."""
    found: dict[str, Path] = {}
    for c in COLLECTIONS:
        for d in sorted((c / "harnesses").glob("*/")):
            found.setdefault(d.name, c)
    return found


PRIV = {h for h, c in entries().items() if c == PRIVATE}


def entry_dir(h: str, v: str) -> Path:
    return entries()[h] / "harnesses" / h / v


def manifests() -> list[str]:
    """Every run's manifest.json in the collections read, sorted by run folder name."""
    out = [m for c in COLLECTIONS for m in glob.glob(str(c / "runs" / "*" / "manifest.json"))]
    return sorted(out, key=lambda m: Path(m).parent.name)


def recording(name: str) -> Path:
    return RECORDINGS / f"{name}.jsonl"


def meta() -> dict:
    """Display names and rounds of the private entries (`private/tools/atlas/meta.json`), when read."""
    p = PRIVATE / "tools" / "atlas" / "meta.json"
    return json.loads(p.read_text()) if WITH_PRIVATE and p.is_file() else {"display": {}, "round": {}}


def output(name: str) -> str:
    """Where a dataset is written: OUT (created when needed)."""
    OUT.mkdir(parents=True, exist_ok=True)
    return str(OUT / name)


def source(name: str) -> str:
    """A dataset read as input: OUT's when it has one, else this folder's."""
    return str(OUT / name) if (OUT / name).exists() else str(PUBLIC_OUT / name)
