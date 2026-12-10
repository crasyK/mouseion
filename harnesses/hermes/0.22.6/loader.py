"""The authoring step between the files and the engine: includes, and the host's values in Hermes's prompt.

**Includes.** An object that is exactly `{$include: <path>}` is replaced by the harness file at that path (relative
to the including file): Fausth 0.7.3 §2's `$include` (read_harness_file), which this loader had done since 0.6. The
resolved harness is one JSON document, so the main file's hash covers the title agent (§13.1).

**Host values in the prompt** (NOTES.md, gap 6). Hermes builds its system prompt from the machine it runs on: date
and zone, model, host OS, home, working directory, a Python toolchain line when the environment is "off", the coding
brief and a git snapshot when the working directory is a code workspace, project context files, a WSL note. Since
Fausth 0.7 the file says so itself (§2.1): `${NAME}`, slots that vanish with their blank line when empty (Hermes
joins the non-empty parts of its prompt with blank lines) and `${if NAME}` … `${end}` blocks, filled by the engine's
`fill_host_values`. This module supplies the values: read from a recorded prompt (replay) or from the machine
(live). Flags (WSL, CODING) are "yes" or "".
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from fausth.harness import read_harness_file

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib.harness import load as load_harness  # noqa: E402

VALUES = ("LONG_DATE", "ZONE_NAME", "TIMEZONE", "MODEL", "HOST", "HOME", "CWD", "WSL", "CODING",
          "PROJECT_CONTEXT_EARLY", "WORKSPACE", "TOOLCHAIN", "PROJECT_CONTEXT")


def read_file(path: str | Path) -> Any:
    """A harness file with its includes resolved (Fausth 0.7.3 §2's `$include`)."""
    return read_harness_file(path)


def load(path: str | Path, values: dict[str, str]) -> dict[str, Any]:
    """The resolved harness with the host's values filled in (spec §2.1), checked (§2)."""
    return load_harness(path, values)


# ---------------------------------------------------------------- host values from a recorded prompt (replay)

_ANCHORS = ("\n\nWorkspace (snapshot at session start", "\n\nPython toolchain: ", "\n\nYou are in a plain terminal (CLI).",
            "\n\n## Skills\n")


def values_from_prompt(text: str) -> dict[str, Any]:
    """The host values a recorded system prompt carries, for replay (the rest of the prompt must then match)."""
    def line(label: str) -> str:
        m = re.search(rf"^{re.escape(label)}(.*)$", text, re.M)
        return m.group(1) if m else ""

    started = re.search(r"^Conversation started: (.*?)(?: \((.*)\))?$", text, re.M)
    zone = (started.group(2) or "") if started else ""
    zone_name, _, offset = zone.partition(", ")  # Hermes: "<%Z>, UTC±HH:MM"; the offset is the standard TIMEZONE
    v: dict[str, Any] = {
        "LONG_DATE": started.group(1) if started else "", "ZONE_NAME": zone_name, "TIMEZONE": offset,
        "MODEL": line("Model: "), "HOST": line("Host: "), "HOME": line("User home directory: "),
        "CWD": line("Current working directory: "),
        "WSL": "yes" if "\n\nYou are running inside WSL (Windows Subsystem for Linux)." in text else "",
        "CODING": "yes" if "\n\nYou are a coding agent pairing with the user inside their codebase." in text else "",
        "WORKSPACE": _paragraph(text, "\n\nWorkspace (snapshot at session start"),
        "TOOLCHAIN": _paragraph(text, "\n\nPython toolchain: "),
    }
    ctx = ""
    start = text.find("\n\n# Project Context\n")
    if start >= 0:
        ends = [i for i in (text.find(a, start + 2) for a in _ANCHORS) if i >= 0]
        ctx = text[start + 2:min(ends)] if ends else text[start + 2:]
    early = bool(v["WORKSPACE"]) and start >= 0 and start < text.find("\n\nWorkspace (snapshot at session start")
    v["PROJECT_CONTEXT_EARLY"], v["PROJECT_CONTEXT"] = (ctx, "") if early else ("", ctx)
    return v


def _paragraph(text: str, head: str) -> str:
    i = text.find(head)
    if i < 0:
        return ""
    end = text.find("\n\n", i + 2)
    return text[i + 2:end if end >= 0 else len(text)]


# ---------------------------------------------------------------- host values on this machine (live; never run here)

def live_values(cwd: str, model: str) -> dict[str, Any]:
    """Best-effort host values for a live run, as Hermes would compute them on this machine. Unverified: the date
    line and runtime block follow agent/system_prompt.py and agent/prompt_builder.py; the coding posture, workspace
    snapshot and project context files are not rebuilt (left empty), the toolchain line is a port of
    tools/env_probe.py."""
    now = time.localtime()
    offset = time.strftime("%z", now)
    wsl = "microsoft" in platform.release().lower()
    host = "WSL (Windows Subsystem for Linux)" if wsl else f"{platform.system()} ({platform.release()})"
    return {"LONG_DATE": time.strftime("%A, %B %d, %Y", now), "ZONE_NAME": time.strftime("%Z", now),
            "TIMEZONE": f"UTC{offset[:3]}:{offset[3:]}", "MODEL": model, "HOST": host,
            "HOME": os.path.expanduser("~"), "CWD": cwd, "WSL": "yes" if wsl else "", "CODING": "",
            "PROJECT_CONTEXT_EARLY": "", "WORKSPACE": "", "TOOLCHAIN": toolchain_line(), "PROJECT_CONTEXT": ""}


def toolchain_line(env: dict[str, str] | None = None) -> str:
    """tools/env_probe.py `_build_probe_line`: "" when python3 has pip, no mismatch, and no PEP 668 without uv.
    `env` is the environment the probes run in (Hermes probes with its own; HOME decides the user site)."""
    def version(exe: str) -> str | None:
        try:
            out = subprocess.run([exe, "-c", "import sys;print('%d.%d.%d'%sys.version_info[:3])"], capture_output=True,
                                 text=True, timeout=5, env=env)
            return out.stdout.strip() if out.returncode == 0 else None
        except OSError:
            return None

    def ok(cmd: list[str]) -> bool:
        try:
            return subprocess.run(cmd, capture_output=True, timeout=10, env=env).returncode == 0
        except OSError:
            return False

    import shutil
    py3, py = version("python3"), version("python")
    has_pip = ok(["python3", "-m", "pip", "--version"]) if py3 else False
    pip_to = None
    try:
        out = subprocess.run(["pip", "--version"], capture_output=True, text=True, timeout=10, env=env).stdout
        m = re.search(r"\(python (\d+\.\d+)\)", out)
        pip_to = m.group(1) if m else None
    except OSError:
        pass
    pep668 = False
    if py3:
        try:
            stdlib = subprocess.run(["python3", "-c", "import sysconfig;print(sysconfig.get_path('stdlib'))"],
                                    capture_output=True, text=True, timeout=5, env=env).stdout.strip()
            pep668 = bool(stdlib) and os.path.exists(os.path.join(stdlib, "EXTERNALLY-MANAGED"))
        except OSError:
            pass
    has_uv = shutil.which("uv") is not None
    mismatch = bool(pip_to and py3 and not py3.startswith(pip_to))
    if py3 is not None and has_pip and not mismatch and (not pep668 or has_uv):
        return ""
    bits = [f"python3={py3}" + ("" if has_pip else " (no pip module)") if py3 else "python3=missing"]
    if py and py != py3:
        bits.append(f"python={py}")
    elif not py and py3:
        bits.append("python=missing (use python3)")
    if pip_to:
        if mismatch:
            bits.append(f"pip→python{pip_to} (mismatch)")
        elif not has_pip:
            bits.append(f"pip→python{pip_to}")
    elif not has_pip:
        bits.append("pip=missing")
    if pep668:
        bits.append("PEP 668=yes (use venv or uv)")
    if has_uv:
        bits.append("uv=installed")
    return "Python toolchain: " + ", ".join(bits) + "."


if __name__ == "__main__":  # print the resolved harness (for a look, or to hash it)
    import json
    print(json.dumps(read_file(sys.argv[1]), ensure_ascii=False, indent=2))
