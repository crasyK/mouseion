"""The host values of Mistral Vibe 3.1.5's system prompt (Fausth 0.7.2 §2.1): what the rebuild's prompt template
leaves to the host, read back from a recorded prompt (replay) or collected as Vibe does (live).

| Name | Value |
|---|---|
| `CWD` | `Absolute path: …`, the session's working directory (`/app` under Harbor) |
| `VIBE_HOME` | `$VIBE_HOME` (`/logs/agent/vibe-home` under Harbor), in the bundled plugin's path |
| `GIT_CONTEXT` | vibe/core/system_prompt.py `format_git_context` (current branch, `main`/`master`, `git log --oneline --no-decorate -5`) or `Not a git repository or git not available` |
| `AGENTS_MD` | `"1"` when either AGENTS.md below has text, else `""` (the paragraph block of agents_doc.md) |
| `USER_AGENTS_MD` | `$VIBE_HOME/AGENTS.md`, stripped (`""`: no such section) |
| `PROJECT_AGENTS_MD` | `<cwd>/AGENTS.md`, stripped (`""`: none). Only the working directory's file: `--trust` makes it the trust root, so no parent directory's file is read (get_agents_md_section's project_docs) |

Ported from Mistral Vibe 3.1.5 (Apache-2.0, Copyright 2025 Mistral AI): format_git_context, git_metadata_args,
get_agents_md_section and agents_doc.md; changes: rendered through Fausth's host values.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from fausth.harness import fill_text

GIT_UNAVAILABLE = "Not a git repository or git not available"
GIT_HEAD = ("gitContext: This is Git repository metadata from the start of the conversation. Note that this context "
            "is a snapshot in time, and will not update during the conversation.\n")
AGENTS_HEAD = ("Codebase and user instructions are shown below. Be sure to adhere to these instructions. IMPORTANT: "
               "These instructions OVERRIDE any default behavior and you MUST follow them exactly as written. When "
               "both user-level and project-level instructions are present, project instructions take priority over "
               "user instructions. When multiple project-level AGENTS.md files are present, instructions closer to "
               "the working directory take priority. Each AGENTS.md applies to its own directory and all of its "
               "descendants within the project.")
AGENTS_TAIL = ("IMPORTANT: this context may or may not be relevant to your tasks. You should act on these guidelines "
               "if they are relevant to your task.")
USER_SECTION = "## User instructions\n\nContents of ${VIBE_HOME}/AGENTS.md (user-level instructions):\n\n"
PROJECT_SECTION = "## Project instructions (checked into the codebase)\n\nContents of ${CWD}/AGENTS.md:\n\n"

# The part of the template after the git snapshot: agents_doc.md as a paragraph block with a line block per file.
AGENTS_BLOCK = ("\n\n${if AGENTS_MD}\n" + AGENTS_HEAD + "\n\n"
                "${if USER_AGENTS_MD}\n" + USER_SECTION + "${USER_AGENTS_MD}\n\n${end}\n"
                "${if PROJECT_AGENTS_MD}\n" + PROJECT_SECTION + "${PROJECT_AGENTS_MD}\n\n${end}\n"
                + AGENTS_TAIL + "\n${end}")
PLUGIN_PATH = re.compile(r"<path>(.*)/logs/session/plugins/packages/")


def fill(template: str, values: dict[str, str]) -> str:
    return fill_text(template, lambda name: values[name])


def template_of(prompt: str, values: dict[str, str]) -> str:
    """The prompt template from a prompt rendered without a repository or AGENTS.md (scenarios/text.json)."""
    if values["GIT_CONTEXT"] != GIT_UNAVAILABLE or values["AGENTS_MD"]:
        raise ValueError("build the template from a prompt without git or AGENTS.md")
    if "${" in prompt:
        raise ValueError("the prompt holds `${`; escape it as `$${`")
    marker = GIT_HEAD + GIT_UNAVAILABLE + "\n\n"
    if prompt.count(marker) != 1:
        raise ValueError("no single git snapshot in the prompt")
    head, tail = prompt.split(marker)
    t = head + GIT_HEAD + "${GIT_CONTEXT}" + AGENTS_BLOCK + "\n\n" + tail
    t = t.replace(values["VIBE_HOME"] + "/", "${VIBE_HOME}/")
    return t.replace("Absolute path: " + values["CWD"] + "\n", "Absolute path: ${CWD}\n")


def from_prompt(prompt: str, cwd: str | None = None) -> dict[str, str]:
    """The values a recorded prompt was rendered with."""
    m = re.search(r"\nAbsolute path: (.*)\n\n" + re.escape(GIT_HEAD), prompt)
    if not m:
        raise ValueError("no `Absolute path:` line before the git snapshot")
    values = {"CWD": cwd or m.group(1)}
    if values["CWD"] != m.group(1):
        raise ValueError(f"the prompt's working directory is {m.group(1)!r}, not {cwd!r}")
    p = PLUGIN_PATH.search(prompt)
    if not p:
        raise ValueError("no plugin path under $VIBE_HOME in the prompt")
    values["VIBE_HOME"] = p.group(1)
    rest = prompt[m.end():]
    end = rest.find("\n\n")
    values["GIT_CONTEXT"] = rest[:end]
    rest = rest[end + 2:]
    user = project = ""
    if rest.startswith(AGENTS_HEAD + "\n\n"):
        body = rest[len(AGENTS_HEAD) + 2:rest.index("\n\n" + AGENTS_TAIL + "\n\n")]
        u = USER_SECTION.replace("${VIBE_HOME}", values["VIBE_HOME"])
        pj = "\n\n" + PROJECT_SECTION.replace("${CWD}", values["CWD"])
        if body.startswith(u):
            body = body[len(u):]
            if pj in body:
                user, project = body.split(pj, 1)
            else:
                user = body
        elif body.startswith(pj[2:]):
            project = body[len(pj) - 2:]
        else:
            raise ValueError("an AGENTS.md section the rebuild doesn't know (a parent directory's file?)")
    values["USER_AGENTS_MD"], values["PROJECT_AGENTS_MD"] = user, project
    values["AGENTS_MD"] = "1" if (user or project) else ""
    return values


def _git(cwd: str, *args: str) -> str:
    return subprocess.run(["git", "-c", "core.fsmonitor=", "--no-optional-locks", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10).stdout


def git_context(cwd: str) -> str:
    """vibe/core/system_prompt.py _fetch_git_status (5 commits, the config's default_commit_count)."""
    try:
        branch = _git(cwd, "branch", "--show-current").strip()
        try:
            refs: str | None = _git(cwd, "for-each-ref", "--format=%(refname)", "refs/heads/main",
                                    "refs/remotes/origin/main", "refs/heads/master", "refs/remotes/origin/master")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            refs = None
        log = _git(cwd, "log", "--oneline", "--no-decorate", "--no-show-signature", "-5")
    except subprocess.TimeoutExpired:
        return "Git operations timed out (large repository)"
    except (subprocess.CalledProcessError, OSError):
        return GIT_UNAVAILABLE
    parts = [f"Current branch: {branch}"]
    names = {line.strip() for line in (refs or "").splitlines()}
    main = next((c for c in ("main", "master") if f"refs/heads/{c}" in names or f"refs/remotes/origin/{c}" in names),
                None) if refs is not None else None
    if main is not None:
        parts.append(f"Main branch (you will usually use this for PRs): {main}")
    commits = [line for raw in log.strip().split("\n") if (line := raw.strip())]
    if commits:
        parts.append("Recent commits:")
        parts.extend(commits)
    return "\n".join(parts)


def live_values(cwd: str, vibe_home: str) -> dict[str, str]:
    def doc(p: Path) -> str:
        try:
            return p.read_text("utf-8").strip()
        except OSError:
            return ""
    user, project = doc(Path(vibe_home) / "AGENTS.md"), doc(Path(cwd) / "AGENTS.md")
    return {"CWD": cwd, "VIBE_HOME": vibe_home, "GIT_CONTEXT": git_context(cwd),
            "AGENTS_MD": "1" if user or project else "", "USER_AGENTS_MD": user, "PROJECT_AGENTS_MD": project}
