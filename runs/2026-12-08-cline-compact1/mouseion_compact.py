"""Compaction run (2026-12-08): Cline 3.0.75 with `contextWindow: 40000` in the openai-compatible provider settings (~/.cline/data/settings/providers.json, written by `cline auth`); everything else is the rec1 wrapper, unchanged.
docs/compaction-proof-plan.md, decision 26 (3)."""
from __future__ import annotations

import shlex

from harbor.agents.installed.cline.cline import ExecInput

from mouseion_cline import NVM, MouseionCline

# providers.json is @cline/core 0.2.1's StoredProviderSettings: {version, providers: {<id>: {settings: {...}}}};
# ProviderSettings has `contextWindow` (provider-settings.d.ts). Fails the setup if the entry isn't there.
SET_WINDOW = (
    "const fs=require('fs'),p=process.env.HOME+'/.cline/data/settings/providers.json';"
    "const d=JSON.parse(fs.readFileSync(p,'utf8'));"
    "const e=d.providers&&d.providers['openai-compatible'];"
    "if(!e||!e.settings){console.error('providers.json: no openai-compatible settings');process.exit(1)}"
    "e.settings.contextWindow=40000;fs.writeFileSync(p,JSON.stringify(d,null,2));"
)


class CompactCline(MouseionCline):
    def create_run_agent_commands(self, instruction: str) -> list[ExecInput]:
        setup, run = super().create_run_agent_commands(instruction)
        cmd = f"{setup.command} && {{ {NVM}; node -e {shlex.quote(SET_WINDOW)}; }}"
        return [ExecInput(command=cmd, env=setup.env), run]
