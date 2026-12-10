"""Write harness.yaml, commit.yaml and summary.yaml from Aider 0.86.2's own prompt sources.

    python3 -I checks/build_yaml.py <site-packages/aider of the pinned wheel> [--check]

The texts are read from Aider's source files with `ast` (no Aider code runs): `coders/wholefile_prompts.py`,
`coders/base_prompts.py`, `prompts.py`; the few texts Aider writes inline (in `coders/base_coder.py`, `commands.py`)
are written here and checked to occur in those files verbatim. Aider's `str.format` fields become Fausth host
values (`{fence[0]}` → `${FENCE_OPEN}`, `{fence[1]}` → `${FENCE_CLOSE}`, `{final_reminders}` → `${FINAL_REMINDERS}`,
`{language_instruction}` → `${COMMIT_LANGUAGE}`) and `{{`/`}}` become `{`/`}`, as `format` writes them. Templates
the host fills per use (`{hash}`, `{message}`, `{fnames}`, `{url}`) stay in Aider's form. With --check the files on
disk must equal what this writes (exit 1 otherwise). The files are the record; this script says where every text
came from.

Aider 0.86.2 is Apache-2.0 (Copyright Paul Gauthier); the texts are copied unchanged apart from the placeholders.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
SRC = Path(sys.argv[1])
CHECK = "--check" in sys.argv[2:]


def module(rel: str) -> ast.Module:
    return ast.parse((SRC / rel).read_text("utf-8"))


def value(node: ast.AST) -> object:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
        return {k.arg: value(k.value) for k in node.keywords}
    if isinstance(node, ast.List):
        return [value(x) for x in node.elts]
    return ast.literal_eval(node)


def assigns(body: list[ast.stmt]) -> dict[str, object]:
    out = {}
    for st in body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            try:
                out[st.targets[0].id] = value(st.value)
            except ValueError:
                pass
    return out


def klass(rel: str, name: str) -> dict[str, object]:
    cls = next(n for n in module(rel).body if isinstance(n, ast.ClassDef) and n.name == name)
    return assigns(cls.body)


BASE = klass("coders/base_prompts.py", "CoderPrompts")
WHOLE = {**BASE, **klass("coders/wholefile_prompts.py", "WholeFilePrompts")}
PROMPTS = assigns(module("prompts.py").body)
BASE_CODER = (SRC / "coders/base_coder.py").read_text("utf-8")
COMMANDS = (SRC / "commands.py").read_text("utf-8")
REPO = (SRC / "repo.py").read_text("utf-8")

FIELDS = {"{fence[0]}": "${FENCE_OPEN}", "{fence[1]}": "${FENCE_CLOSE}", "{final_reminders}": "${FINAL_REMINDERS}",
          "{language_instruction}": "${COMMIT_LANGUAGE}"}


def fausth(text: str) -> str:
    """An Aider format template as a Fausth text: its fields as host values, `{{`/`}}` as `format` writes them."""
    assert "${" not in text
    out = re.sub(r"\{fence\[0\]\}|\{fence\[1\]\}|\{final_reminders\}|\{language_instruction\}|\{\{|\}\}",
                 lambda m: FIELDS.get(m.group(0), m.group(0)[0]), text)
    left = [f for f in re.findall(r"\{[^{}]*\}", text.replace("{{", "").replace("}}", "")) if f not in FIELDS]
    assert not left, left
    return out


def inline(text: str, where: str) -> str:
    """A text Aider writes inline: it must occur in the source as a literal (possibly split over adjacent literals)."""
    src = {"base_coder": BASE_CODER, "commands": COMMANDS, "repo": REPO}[where]
    lits = [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert text in lits or text in src or text.replace("\n", "\\n") in src, f"not in {where}: {text!r}"
    return text


EX_USER, EX_ASSISTANT = WHOLE["example_messages"]
assert EX_USER["role"] == "user" and EX_ASSISTANT["role"] == "assistant"
SYSTEM = fausth(WHOLE["main_system"]) + "\n" + fausth(WHOLE["system_reminder"])

# ------------------------------------------------------------------ YAML writer (block scalars, exact chomping)


def scalar(s: object, indent: int) -> str:
    if not isinstance(s, str):
        return json.dumps(s)
    if "\n" not in s:
        return json.dumps(s, ensure_ascii=False)
    body = s[:-1] if s.endswith("\n") else s
    if s.endswith("\n\n") or (s.endswith("\n") and body.endswith("\n")):
        chomp, lines = "+", s[:-1].split("\n")
    elif s.endswith("\n"):
        chomp, lines = "", body.split("\n")
    else:
        chomp, lines = "-", s.split("\n")
    ind = " " * indent
    lead = "2" if lines and lines[0].startswith(" ") else ""  # content sits 2 spaces in from its key
    return f"|{lead}{chomp}\n" + "\n".join((ind + line) if line else "" for line in lines)


def entry(key: str, v: object, indent: int) -> str:
    pad = " " * indent
    if isinstance(v, dict):
        if not v:
            return f"{pad}{key}: {{}}"
        return f"{pad}{key}:\n" + "\n".join(entry(k, x, indent + 2) for k, x in v.items())
    return f"{pad}{key}: {scalar(v, indent + 2)}"


HEAD = """\
# Aider 0.86.2 (https://github.com/Aider-AI/aider, tag v0.86.2, wheel sha256 64f6a0c6…2416e), Apache-2.0,
# Copyright Paul Gauthier. Written by checks/build_yaml.py from Aider's own prompt sources (texts unchanged; Aider's
# format fields as Fausth host values). Mouseion rebuild: NOTES.md.
"""

MAIN = HEAD + """#
# What Harbor 0.27.0 runs: `aider --yes --model openai/<id> --message <task>` with an unknown model, so the `whole`
# edit format (WholeFileCoder): no tools; the model answers with whole file listings, which Aider parses and writes
# after the reply. Every request is rendered anew (Coder.format_chat_chunks): the system message below, a one-shot
# example conversation, the repo map, the finished history, the files in the chat, the current turn with the reminder
# appended to its last user message. The `chunks` hook does that rendering on every request (replace_context with
# `system` and a `messages` list); the host supplies the repo map, the files' contents and the history (NOTES.md,
# gaps 2-4). The `reply` hook is Aider's handling of a reply: file mentions, edits, the commit (commit.yaml), the
# chat-history summary (summary.yaml), lint; a reflection goes back as a user message of its own (`continue`,
# wrap: false), at most 3 per run.
#
# Host values: FINAL_REMINDERS ("Reply in <Language>.\\n" when Aider finds a language in the locale, else ""),
# FENCE_OPEN/FENCE_CLOSE (``` unless a file in the chat has a line starting with it: ````, then <source>…).
"""


def main_harness() -> dict:
    files_no_map_reply = WHOLE["files_no_full_files_with_repo_map_reply"]
    return {
        "spec": "harness/0.7.7",
        "name": "aider-0.86.2-whole",
        "host_values": ["FINAL_REMINDERS", "FENCE_OPEN", "FENCE_CLOSE"],
        "prompt": SYSTEM,
        "handlers": {
            "aider_message": {"description": (
                "Aider's preprocessing of the user's message (Coder.preproc_user_input): adds the repo files the "
                "message names to the chat, then appends each URL's scraped page (check_for_urls, cmd_web) after "
                "`url_header`; answers replace when a page was added, else allow.")},
            "aider_render": {"description": (
                "Coder.format_chat_chunks: answers replace_context with `system` and the whole `messages` list, "
                "rendered from the host's state of the chat (history, files in the chat, current turn) and the "
                "texts in `with`.")},
            "aider_reply": {"description": (
                "Coder.send_message after the reply: the file-mention reflection, the whole-file edits, the commit "
                "(launches `commit`), the move of the turn into the history (may launch `summary`), the lint "
                "reflection; answers continue (wrap: false) with a reflection, else allow.")},
        },
        "hooks": [
            {"id": "message", "on": "user_prompt", "run": "aider_message",
             "with": {"url_header": inline("Here is the content of {url}:\n\n", "commands")}},
            {"id": "chunks", "on": "pre_request", "run": "aider_render", "with": {
                "system": SYSTEM,
                "example_user": EX_USER["content"],
                "example_assistant": fausth(EX_ASSISTANT["content"]),
                "switched_user": inline("I switched to a new code base. Please don't consider the above files"
                                        " or try to edit them any longer.", "base_coder"),
                "switched_reply": "Ok.",
                "repo_content_prefix": WHOLE["repo_content_prefix"],
                "repo_reply": inline("Ok, I won't try and edit those files without asking first.", "base_coder"),
                "files_content_prefix": WHOLE["files_content_prefix"],
                "files_content_reply": WHOLE["files_content_assistant_reply"],
                "files_no_full_files_with_repo_map": WHOLE["files_no_full_files_with_repo_map"],
                "files_no_full_files_with_repo_map_reply": files_no_map_reply,
                "files_no_full_files": WHOLE["files_no_full_files"],
                "files_no_full_files_reply": "Ok.",
                "reminder": fausth(WHOLE["system_reminder"]),
            }},
            {"id": "reply", "on": "stop", "run": "aider_reply", "with": {
                "added_files": PROMPTS["added_files"],
                "committed": WHOLE["files_content_gpt_edits"],
                "no_edits": WHOLE["files_content_gpt_no_edits"],
                "no_repo": WHOLE["files_content_gpt_edits_no_repo"],
                "note_reply": "Ok.",
                "exhausted_reply": inline("FinishReasonLength exception: you sent too many tokens", "base_coder"),
                "no_commit_message": inline("(no commit message provided)", "repo"),
                "summary_prefix": PROMPTS["summary_prefix"],
                "summary_reply": "Ok.",
                "max_reflections": 3,
                "commit": {"$include": "commit.yaml"},
                "summary": {"$include": "summary.yaml"},
            }},
        ],
        "limits": {"max_continues": 3},
    }


COMMIT_HEAD = HEAD + """#
# The commit-message request (GitRepo.get_commit_message, prompts.commit_system), launched by the `reply` hook after
# every applied edit (spec §13.1). Its only user message is the turn as text (`\\nUSER: …\\n` per message of the
# current turn) + "\\n" + "# Diffs:\\n" + `git diff HEAD -- <files>` (the host's). Not streamed. COMMIT_LANGUAGE is
# "\\n- Is written in <Language>." when Aider finds a language, else "". Aider asks the weak model, then the main
# one if the answer is empty: here the same model, so a second identical request.
"""

SUMMARY_HEAD = HEAD + """#
# The chat-history summary (ChatSummary.summarize_all, prompts.summarize), launched from Aider's summarizer thread
# after a commit when the history is over 1,024 tokens. Its only user message is the messages summarised, as
# "# USER\\n<text>\\n# ASSISTANT\\n<text>\\n…". Not streamed. The answer becomes a user message
# summary_prefix + answer and an assistant "Ok." (kept only if the history did not change meanwhile, NOTES.md gap 6).
"""


def commit_harness() -> dict:
    return {"spec": "harness/0.7.7", "name": "aider-0.86.2-commit-message", "host_values": ["COMMIT_LANGUAGE"],
            "prompt": fausth(PROMPTS["commit_system"]), "limits": {"max_steps": 1, "max_continues": 0}}


def summary_harness() -> dict:
    return {"spec": "harness/0.7.7", "name": "aider-0.86.2-summary", "prompt": PROMPTS["summarize"],
            "limits": {"max_steps": 1, "max_continues": 0}}


def hooks_yaml(hooks: list[dict]) -> str:
    out = ["hooks:"]
    for h in hooks:
        out.append(f"  - id: {h['id']}")
        out.append(f"    on: {h['on']}")
        out.append(f"    run: {h['run']}")
        out.append("    with:")
        for k, v in h["with"].items():
            if isinstance(v, dict) and "$include" in v:
                out.append(f"      {k}: {{ $include: {v['$include']} }}")
            else:
                out.append(entry(k, v, 6))
    return "\n".join(out)


def doc(head: str, h: dict) -> str:
    parts = [head.rstrip("\n")]
    for k, v in h.items():
        if k == "hooks":
            parts.append(hooks_yaml(v))
        elif k == "host_values":
            parts.append(f"host_values: [{', '.join(v)}]")
        elif k == "limits":
            parts.append("limits: { " + ", ".join(f"{a}: {b}" for a, b in v.items()) + " }")
        elif k == "handlers":
            parts.append("handlers:\n" + "\n".join(f"  {i}:\n    description: {json.dumps(d['description'])}"
                                                    for i, d in v.items()))
        else:
            parts.append(entry(k, v, 0))
    return "\n".join(parts) + "\n"


def main() -> int:
    sys.path.insert(0, str(ENTRY))
    from fausth.harness import read_harness  # noqa: E402

    out = {"harness.yaml": (MAIN, main_harness()), "commit.yaml": (COMMIT_HEAD, commit_harness()),
           "summary.yaml": (SUMMARY_HEAD, summary_harness())}
    bad = 0
    for name, (head, h) in out.items():
        text = doc(head, h)
        back = read_harness(text)
        if back != h:  # the YAML must read back as exactly the strings above
            print(f"{name}: the YAML does not read back as written")
            return 1
        path = ENTRY / name
        if CHECK:
            if path.read_text("utf-8") != text:
                print(f"{name}: differs from what build_yaml.py writes")
                bad += 1
            else:
                print(f"{name}: as build_yaml.py writes it")
        else:
            path.write_text(text, "utf-8")
            print(f"wrote {path}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
