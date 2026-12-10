"""Aider 0.86.2's own logic that the rebuild's host runs: what it does with a reply's text (there are no tools).

Ported from Aider 0.86.2 (Apache-2.0, Copyright Paul Gauthier), changed only to work on a dict of file contents
instead of the disk: `coders/wholefile_coder.py` (WholeFileCoder.get_edits), `coders/base_coder.py` (choose_fence,
get_files_content, get_file_mentions, check_for_urls' pattern, get_context_from_history), `repo.py`
(get_commit_message's user text), `history.py` (ChatSummary.summarize_all's user text), `reasoning_tags.py`
(remove_reasoning_content). Pure functions; nothing here touches the disk, the network or a shell.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

REASONING_TAG = "thinking-content-" + "7bbeb8e1441453ad999a0bbba8a46d4b"

# base_coder.all_fences, in Aider's order of preference
FENCES = [("`" * 3, "`" * 3), ("`" * 4, "`" * 4), ("<source>", "</source>"), ("<code>", "</code>"),
          ("<pre>", "</pre>"), ("<codeblock>", "</codeblock>"), ("<sourcecode>", "</sourcecode>")]

URL = re.compile(r'(https?://[^\s/$.?#].[^\s"]*[^\s,.])')  # Coder.check_for_urls


class EditFormatError(ValueError):
    """WholeFileCoder.get_edits' ValueError: its text is the reflection."""


def remove_reasoning_content(res: str, tag: str = REASONING_TAG) -> str:
    """reasoning_tags.remove_reasoning_content: drop <tag>…</tag>, strip, drop everything before a lone closing tag."""
    if not tag:
        return res
    res = re.sub(f"<{tag}>.*?</{tag}>", "", res, flags=re.DOTALL).strip()
    closing = f"</{tag}>"
    if closing in res:
        parts = res.split(closing, 1)
        res = parts[1].strip() if len(parts) > 1 else res
    return res


def choose_fence(contents: list[str]) -> tuple[str, str]:
    """Coder.choose_fence: the first fence no line of the files in the chat starts with (else the first)."""
    all_content = "".join(c + "\n" for c in contents)
    lines = all_content.splitlines()
    for fence_open, fence_close in FENCES:
        if any(line.startswith(fence_open) or line.startswith(fence_close) for line in lines):
            continue
        return fence_open, fence_close
    return FENCES[0]


def files_content(files: list[tuple[str, str]], fence: tuple[str, str]) -> str:
    """Coder.get_files_content for (relative path, content) in the chat's order."""
    prompt = ""
    for rel, content in files:
        prompt += "\n" + rel + f"\n{fence[0]}\n" + content + f"{fence[1]}\n"
    return prompt


def parse_files_content(text: str, names: set[str], fence: tuple[str, str]) -> list[tuple[str, str]]:
    """The inverse of files_content for a recorded message (replay reads the files' contents and order there): the
    names must be the chat's; a file's content ends at the first closing fence that is followed by the next file's
    header or the end of the text."""
    out, i = [], 0
    while i < len(text):
        m = re.compile(r"\n([^\n]+)\n" + re.escape(fence[0]) + r"\n").match(text, i)
        if not m or m.group(1) not in names:
            raise ValueError(f"no file header at offset {i}")
        rel, start = m.group(1), m.end()
        j = start
        while True:
            j = text.find(fence[1] + "\n", j)
            if j < 0:
                raise ValueError(f"no closing fence for {rel}")
            after = j + len(fence[1]) + 1
            nxt = re.compile(r"\n([^\n]+)\n" + re.escape(fence[0]) + r"\n").match(text, after)
            if after == len(text) or (nxt and nxt.group(1) in names and nxt.group(1) != rel):
                break
            j += 1
        out.append((rel, text[start:j]))
        i = after
    return out


def get_edits(content: str, chat_files: list[str], fence: tuple[str, str]) -> list[tuple[str, str, str]]:
    """WholeFileCoder.get_edits(mode="update"): (file name, source, new text) per listing, most reliable name first.
    `chat_files` are the relative paths in the chat, sorted (get_inchat_relative_files)."""
    lines = content.splitlines(keepends=True)
    edits: list[tuple[str, str, list[str]]] = []
    saw_fname = fname = fname_source = None
    new_lines: list[str] = []
    for i, line in enumerate(lines):
        if line.startswith(fence[0]) or line.startswith(fence[1]):
            if fname is not None:
                saw_fname = None
                edits.append((fname, fname_source, new_lines))
                fname = fname_source = None
                new_lines = []
                continue
            if i > 0:
                fname_source = "block"
                fname = lines[i - 1].strip()
                fname = fname.strip("*")
                fname = fname.rstrip(":")
                fname = fname.strip("`")
                fname = fname.lstrip("#")
                fname = fname.strip()
                if len(fname) > 250:
                    fname = ""
                if fname and fname not in chat_files and PurePosixPath(fname).name in chat_files:
                    fname = PurePosixPath(fname).name
            if not fname:
                if saw_fname:
                    fname, fname_source = saw_fname, "saw"
                elif len(chat_files) == 1:
                    fname, fname_source = chat_files[0], "chat"
                else:
                    raise EditFormatError(f"No filename provided before {fence[0]} in file listing")
        elif fname is not None:
            new_lines.append(line)
        else:
            for word in line.strip().split():
                word = word.rstrip(".:,;!")
                for chat_file in chat_files:
                    if word == f"`{chat_file}`":
                        saw_fname = chat_file
    if fname:
        edits.append((fname, fname_source, new_lines))
    seen: set[str] = set()
    refined = []
    for source in ("block", "saw", "chat"):
        for f, src, nl in edits:
            if src != source or f in seen:
                continue
            seen.add(f)
            refined.append((f, src, "".join(nl)))
    return refined


def file_mentions(content: str, addable: set[str], existing_basenames: set[str]) -> set[str]:
    """Coder.get_file_mentions(content) for the repo files not in the chat (`addable`)."""
    words = set(word for word in content.split())
    words = set(word.rstrip(",.!;:?") for word in words)
    words = set(word.strip("\"'`*_") for word in words)
    mentioned: set[str] = set()
    by_name: dict[str, list[str]] = {}
    normalized_words = set(word.replace("\\", "/") for word in words)
    for rel in addable:
        if rel.replace("\\", "/") in normalized_words:
            mentioned.add(rel)
        name = rel.replace("\\", "/").split("/")[-1]
        if "/" in name or "\\" in name or "." in name or "_" in name or "-" in name:
            by_name.setdefault(name, []).append(rel)
    for name, rels in by_name.items():
        if name in existing_basenames:
            continue
        if len(rels) == 1 and name in words:
            mentioned.add(rels[0])
    return mentioned


def find_urls(text: str) -> list[str]:
    """The URLs check_for_urls offers, each `.rstrip(".',\\"")`; Aider iterates a set (order: host value)."""
    return [u.rstrip(".',\"") for u in dict.fromkeys(URL.findall(text))]


def context_from_history(history: list[dict[str, str]]) -> str:
    """Coder.get_context_from_history: the commit request's context."""
    return "".join("\n" + m["role"].upper() + ": " + m["content"] + "\n" for m in history)


def commit_user(context: str, diffs: str) -> str:
    """GitRepo.get_commit_message: the user message."""
    content = ""
    if context:
        content += context + "\n"
    return content + "# Diffs:\n" + diffs


def summary_user(messages: list[dict[str, str]]) -> str:
    """ChatSummary.summarize_all: the user message."""
    content = ""
    for m in messages:
        role = m["role"].upper()
        if role not in ("USER", "ASSISTANT"):
            continue
        content += f"# {role}\n" + m["content"]
        if not content.endswith("\n"):
            content += "\n"
    return content


def commit_message(answer: str | None) -> str | None:
    """GitRepo.get_commit_message's clean-up of the answer (None when there is none)."""
    if not answer:
        return None
    answer = answer.strip()
    if answer and answer[0] == '"' and answer[-1] == '"':
        answer = answer[1:-1].strip()
    return answer
