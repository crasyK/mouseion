# Prospero 0.24.0 under Harbor (Terminal-Bench)

No adapter exists (Harbor 0.27.0 has none; Prospero ships none). Ours: `runs/2026-12-10-prospero-rec1/
mouseion_prospero.py`, a `BaseInstalledAgent` with Mouseion's mixin, after dsh's.

- Install: the release tarball uploaded from the PC (sha-checked twice), unpacked to `/opt`, linked as
  `/usr/local/bin/prospero`. All ten task images have glibc ≥ 2.34 (Debian bookworm 2.36, Ubuntu 24.04 2.39).
- Config: `~/.config/prospero/prospero.ini` with `[endpoint proxy]` (url = the trial's proxy URL, `key =
  env:MOUSEION_PROXY_KEY`) and `[model z-ai/glm-5.3-flash] effort = high, effort_as = reasoning.effort`.
- Run: `prospero run <task>` in the task's working directory; stdout (JSON lines) and stderr to /logs/agent.
- Saved: `~/.local/state/prospero` and `~/.config/prospero` as home.tgz; `make_world.py` turns it into
  `recordings/openrouter/<trial>.world.jsonl`.
- GUI: not used. `prospero run` is the batch mode; no Xvfb needed.
