"""Compaction run (2026-12-08): Hermes 0.22.6 with `custom_providers[0].models.<model>.context_length: 64000` and `compression.threshold_tokens: 40000` in config.yaml; everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

from typing import Any

import yaml
from harbor.agents.installed.hermes import Hermes

from mouseion_hermes import MouseionHermes


class CompactHermes(MouseionHermes):
    @staticmethod
    def _build_config_yaml(model: str, max_turns: int | None = None, *, connection: Any = None) -> str:
        config = yaml.safe_load(Hermes._build_config_yaml(model, max_turns, connection=connection))
        providers = config.get("custom_providers") or []
        if len(providers) != 1 or "compression" in config:
            raise ValueError("CompactHermes: expected one custom provider and no compression block")
        providers[0]["models"] = {model: {"context_length": 64000}}
        config["compression"] = {"threshold_tokens": 40000}
        return yaml.dump(config, default_flow_style=False)
