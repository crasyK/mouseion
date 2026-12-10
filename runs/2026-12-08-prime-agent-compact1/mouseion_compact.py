"""Compaction run (2026-12-08): Prime Agent 0.10.5 with `contextWindow: 64000` in the wrapper's models.json; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

import json

from mouseion_prime_agent import MouseionPrimeAgent


class CompactPrimeAgent(MouseionPrimeAgent):
    def models_json(self) -> str:
        doc = json.loads(super().models_json())
        for provider in doc["providers"].values():
            for model in provider["models"]:
                model["contextWindow"] = 64000
        return json.dumps(doc, indent=2) + "\n"
