"""Mouseion's shared Harbor 0.27.0 wrapper behaviour (plan-automation.md §3 step 2).

A harness's wrapper subclasses Harbor's own adapter and this mixin, mixin first:

    class MouseionX(MouseionAgent, X):
        HOME_DIRS = ("/tmp/x-home",)            # what to save after the run (absolute paths in the container)
        INSTALL_RECORD = "x --version"          # shell command whose output identifies what was installed
        POST_EXIT_WAIT = "..."                  # optional: shell to run after the harness exits (see below)

What every Mouseion recording run needs, and nothing else:
1. **One recording id per trial.** `__TRIAL__` anywhere in a command or its environment (the base URL given to
   `harbor run --base-url http://<proxy>/r/__TRIAL__/v1`) becomes the trial's folder name, so each trial records
   into the proxy's `recordings/<trial>.jsonl`. A subclass whose adapter writes the base URL into a config file
   in Python (not through a command) calls `self.trial_url(url)` there.
2. **What was installed:** after the run, the output of `INSTALL_RECORD` goes to `/logs/agent/install.txt`.
3. **The harness's home after the run:** `HOME_DIRS` are saved as `/logs/agent/home.tgz` (sessions, logs, state).
4. **Side requests after the last reply** (titles, summaries): `POST_EXIT_WAIT`, if set, runs after the harness's
   own command exits and before Harbor tears the container down. Prefer a wait on a condition (e.g. poll the
   harness's session store until a title is written, up to a few minutes) over a fixed sleep: Hermes's fixed 20 s
   lost the title's pricing lookup in 5 of 10 trials on 2026-11-25 (KIT answered the title in up to 85 s).

Each wrapper keeps its own module docstring listing every change it makes against Harbor's adapter.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

PLACEHOLDER = "__TRIAL__"


class MouseionAgent:
    HOME_DIRS: tuple[str, ...] = ()
    INSTALL_RECORD: str = ""
    POST_EXIT_WAIT: str = ""
    RUN_MARK: str = ""  # a substring that identifies the harness's main command (where POST_EXIT_WAIT is appended)

    def trial_name(self) -> str:
        # Harbor's host logs_dir is <trial dir>/agent; the trial dir is named after the trial.
        return Path(self.logs_dir).parent.name  # type: ignore[attr-defined]

    def trial_url(self, text: str) -> str:
        return text.replace(PLACEHOLDER, self.trial_name())

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        command = self.trial_url(command)
        if env:
            env = {k: self.trial_url(v) for k, v in env.items()}
        command = self.edit_command(command)
        if self.POST_EXIT_WAIT and self.RUN_MARK and self.RUN_MARK in command:
            command = f"{command}; {self.POST_EXIT_WAIT}"
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd,  # type: ignore[misc]
                                           timeout_sec=timeout_sec)

    def edit_command(self, command: str) -> str:
        """Hook for a harness's own command fixes (flags, version commands). Default: unchanged."""
        return command

    async def run(self, instruction: str, environment, context) -> None:
        try:
            await super().run(instruction, environment, context)  # type: ignore[misc]
        finally:
            await self.save_artefacts(environment)

    async def save_artefacts(self, environment) -> None:
        parts = []
        if self.INSTALL_RECORD:
            parts.append(f"({self.INSTALL_RECORD}) > /logs/agent/install.txt 2>&1")
        if self.HOME_DIRS:
            dirs = " ".join(self.HOME_DIRS)
            parts.append(f"tar -czf /logs/agent/home.tgz {dirs} 2>/dev/null")
        if not parts:
            return
        try:
            # the adapter's own exec, without this mixin's command edits
            await super().exec_as_agent(environment, command="; ".join(parts) + "; true",  # type: ignore[misc]
                                        timeout_sec=180)
        except Exception:
            pass
