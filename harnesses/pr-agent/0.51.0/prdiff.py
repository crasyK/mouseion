"""PR-Agent 0.51.0's way from the local git provider's raw answers (GitPython's, in the world log) to the texts its
prompts carry: the PR's files, languages, title, description and the diff, for /review (and /improve), /describe and
/ask. Ported from pr_agent/git_providers/local_git_provider.py, git_provider.py, algo/file_filter.py,
algo/language_handler.py, algo/git_patch_processing.py, algo/pr_processing.py, algo/token_budget.py (clip_tokens)
and commands/pr_reviewer.py (_append_review_file_notices), with the recording run's settings
(research/pr-agent-versions/diff-assembly.md).

Covered: the full-diff path of get_pr_diff (the PR fits the token budget; proven here with a byte bound, since an
o200k token is at least one byte), extended hunks with dynamic context, the line-numbered review form and the plain
form, deleted files, files the language filter omits. Not covered (`NotCovered`, the replay says so): the compressed
and multi-call paths of a PR over the budget, non-UTF-8 files, submodules, renames' similarity edge cases beyond
GitPython's own answer, repository context files (AGENTS.md found on the target branch), descriptions that PR-Agent
reads as its own (generated) or that carry a File Walkthrough table, ignore rules other than the default
`vendor/**`.

MIT License, Copyright (c) 2026 The PR Agent (full notice in NOTES.md).
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import o200k  # noqa: E402

LANG = yaml.safe_load((HERE / "languages.yaml").read_text("utf-8"))

# The recording run's settings (runs/2026-12-10-pr-agent-rec1/mouseion_pra.py; PR-Agent's defaults otherwise)
PATCH_EXTRA_LINES_BEFORE = 5
PATCH_EXTRA_LINES_AFTER = 1
MAX_EXTRA_LINES_BEFORE_DYNAMIC = 10
ALLOW_DYNAMIC_CONTEXT = True
PATCH_EXTENSION_SKIP_TYPES = [".md", ".txt"]
MAX_DESCRIPTION_TOKENS = 500
COLLAPSIBLE_FILE_LIST_THRESHOLD = 6
CONTEXT_TOKENS = 256_000          # min(custom_model_max_tokens 1,048,576, max_model_tokens 256,000)
FIT_BYTES = 250_000               # below the budget minus the output reserve: the whole request fits for sure

ADDED, DELETED, MODIFIED, RENAMED = "added", "deleted", "modified", "renamed"
FILTERED_FILES_ = "Files changed but omitted from the diff by file-type filtering:\n"
DELETED_FILES_ = "Deleted files:\n"
MAX_FILTERED_FILES_TO_PROMPT = 50
AUTO_GENERATED_FILES_EXACT = frozenset({
    'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml', 'composer.lock', 'Gemfile.lock',
    'poetry.lock', 'go.sum', '.terraform.lock.hcl', 'uv.lock',
    'Cargo.lock', 'Pipfile.lock', 'mix.lock', 'pubspec.lock', 'bun.lockb',
    'packages.lock.json', 'Package.resolved',
})
SUBMODULE_MODE = 0o160000
RE_HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[ ]?(.*)")
NO_NEWLINE_AT_EOF_MARKER = r'\ No newline at end of file'


class NotCovered(Exception):
    """A case PR-Agent handles that this port doesn't."""


@dataclass
class File:
    base_file: str
    head_file: str
    patch: str
    filename: str
    edit_type: str
    old_filename: str | None = None
    num_plus_lines: int = 0
    num_minus_lines: int = 0
    tokens: int = -1


def _tok() -> Any:
    t = o200k.shared("tiktoken")
    if t is None:
        raise NotCovered("lib/data/o200k_base.tiktoken is missing (needed for a description over 500 bytes)")
    return t


def count_tokens(text: str) -> int:
    """tiktoken's o200k_base count with disallowed_special=() (TokenEncoder: models without "gpt" in the name)."""
    return _tok().count(text)


# ---------------------------------------------------------------- the provider (local_git_provider.py)

def blob_text(b: dict[str, Any] | None) -> str:
    """read_diff_side: a gitlink (submodule) or no blob is ""; non-UTF-8 isn't covered."""
    if b is None or int(b.get("mode") or 0) == SUBMODULE_MODE:
        return ""
    if "text" not in b:
        raise NotCovered("a non-UTF-8 file in the diff (PR-Agent keeps it as an unreadable-file notice)")
    return b["text"]


def count_patch_lines(patch: str) -> tuple[int, int]:
    return patch.count("\n+") + patch.startswith("+"), patch.count("\n-") + patch.startswith("-")


def diff_files_raw(items: list[dict[str, Any]]) -> list[File]:
    out = []
    for d in items:
        filename = d["b_path"] or d["a_path"]
        old = None if d["a_path"] == d["b_path"] else d["a_path"]
        et = MODIFIED
        if d["new_file"]:
            et = ADDED
        elif d["deleted_file"]:
            et = DELETED
        elif d["renamed_file"]:
            et = RENAMED
        base, head = blob_text(d["a_blob"]), blob_text(d["b_blob"])
        if d.get("diff") is None or "text" not in d["diff"]:
            raise NotCovered(f"{filename}: a patch that isn't UTF-8 text")
        patch = d["diff"]["text"]
        plus, minus = count_patch_lines(patch)
        out.append(File(base, head, patch, filename, et, old, plus, minus))
    return out


def filter_ignored(files: list[File]) -> list[File]:
    """file_filter.filter_ignored_with_status for platform 'local' with the default rules (ignore.toml: the glob
    `vendor/**`, no regex, no ignore_language_framework)."""
    if LANG["ignore"] != {"glob": ["vendor/**"], "regex": []}:
        raise NotCovered("ignore rules other than PR-Agent's default")
    for f in files:
        if f.filename.startswith("vendor/") or f.filename == "vendor":
            raise NotCovered(f"{f.filename}: a file under vendor/ (the glob's translation isn't ported)")
    return [f for f in files if f.filename]


def _is_valid_file(filename: str, excluded: set[str]) -> bool:
    if not filename:
        return False
    if filename.replace('\\', '/').split('/')[-1] in AUTO_GENERATED_FILES_EXACT:
        return False
    if filename.lower().endswith(('.min.js', '.min.css', '.js.map', '.ts.map', '.css.map')):
        return False
    return filename.split('.')[-1].lower() not in excluded


def partition_by_language_filter(files: list[File]) -> tuple[list[File], list[str]]:
    excluded = {str(e).lower() for e in LANG["bad_extensions"]}
    valid, names = [], []
    for f in files:
        if f.filename is not None and _is_valid_file(f.filename, excluded):
            valid.append(f)
        elif f.filename:
            names.append(f.filename)
    return valid, names


def language_matcher():
    exact: dict[str, str] = {}
    folded: dict[str, set[str]] = {}
    for language, extensions in LANG["language_extension_map_org"].items():
        for ext in extensions if isinstance(extensions, list) else [extensions]:
            token = str(ext).lstrip("*")
            exact.setdefault(token, language)
            folded.setdefault(token.casefold(), set()).add(language)
    depth = max((t.count(".") for t in exact if t.startswith(".")), default=0)

    def get_language(filename: str) -> str | None:
        name = filename.replace("\\", "/").rsplit("/", 1)[-1]
        parts = name.split(".")
        candidates = [name] + ["." + ".".join(parts[i:]) for i in range(max(1, len(parts) - depth), len(parts))]
        for c in candidates:
            if exact.get(c):
                return exact[c]
            ls = folded.get(c.casefold(), set())
            if len(ls) == 1:
                return next(iter(ls))
        return None
    return get_language


def language_percentages(paths: list[str]) -> dict[str, float]:
    get_language = language_matcher()
    counts: Counter = Counter()
    for p in paths:
        if not p:
            continue
        lang = get_language(p)
        if lang:
            counts[lang] += 1
    total = sum(counts.values()) or 1
    return {lang: c / total * 100 for lang, c in counts.items()}


def main_language(languages: dict[str, float], filenames: list[str]) -> str:
    """git_provider.get_main_pr_language."""
    if not languages or not filenames:
        return ""
    top = max(languages, key=languages.get).lower()
    get_language = language_matcher()
    lst = [lang.lower() for f in filenames if f and (lang := get_language(f))]
    if not lst:
        return ""
    in_diff = dict.fromkeys(lst)
    common = max(in_diff, key=lambda lang: lst.count(lang))
    return top if common == top else common


def sort_files_by_main_languages(languages: dict[str, float], files: list[File]) -> list[dict[str, Any]]:
    ordered = [k for k, v in sorted(languages.items(), key=lambda kv: kv[1], reverse=True)]
    org = LANG["language_extension_map_org"]
    configured = {lang.lower(): lang for lang in org}
    selected = {configured[lang.lower()]: lang for lang in ordered if lang.lower() in configured}
    get_language = language_matcher()
    files_filtered = partition_by_language_filter(files)[0]
    if not languages:
        return [{"language": "Other", "files": list(files_filtered)}]
    by_lang: dict[str, list[File]] = {lang: [] for lang in ordered}
    rest: dict[str, File] = {}
    for f in files_filtered:
        sel = selected.get(get_language(f.filename))
        if sel:
            by_lang[sel].append(f)
        else:
            rest.setdefault(f.filename, f)
    out = [{"language": lang, "files": by_lang[lang]} for lang in ordered if by_lang[lang]]
    out.append({"language": "Other", "files": list(rest.values())})
    return out


# ---------------------------------------------------------------- the description

def clip_tokens(text: str, max_tokens: int) -> str:
    if not text:
        return text
    if len(text.encode("utf-8")) <= max_tokens:   # tokens <= bytes: no count needed
        return text
    n = count_tokens(text)
    if n <= max_tokens:
        return text
    num_output_chars = int(0.9 * (len(text) / n) * max_tokens)
    return text[:num_output_chars] + "\n...(truncated)" if num_output_chars > 0 else ""


def _guard_description(text: str) -> None:
    low = text.lower()
    if "<!-- pr-agent-generated -->" in low or re.search(r"(?m)^### (\*\*(user description|pr type|pr description|"
                                                         r"pr labels|type|description|labels)\*\*|🤖 generated by)",
                                                         low):
        raise NotCovered("a PR description PR-Agent may read as its own (get_user_description's header search)")
    if "File Walkthrough" in text:
        raise NotCovered("a PR description with a File Walkthrough table (process_description)")


def description(messages: list[str], command: str) -> str:
    """The `description` variable: /review get_pr_description(split_changes_walkthrough=True) (the commit messages
    joined by a space, stripped), /describe get_pr_description(full=False) (get_user_description: stripped), /ask
    get_pr_description() (not stripped); each clipped to max_description_tokens."""
    full = " ".join(messages)
    _guard_description(full)
    if command == "ask":
        return clip_tokens(full, MAX_DESCRIPTION_TOKENS)
    return clip_tokens(full.strip(), MAX_DESCRIPTION_TOKENS)


# ---------------------------------------------------------------- patches (git_patch_processing.py)

def split_diff_lines(text: str) -> list[str]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def quote_diff_filename(filename: str) -> str:
    if filename.isprintable():
        return f"'{filename}'"
    encoded = json.dumps(filename, ensure_ascii=False)
    return "".join(c if c.isprintable() else json.dumps(c)[1:-1] for c in encoded)


def should_skip_patch(filename: str) -> bool:
    return bool(filename) and any(filename.lower().endswith(t.lower()) for t in PATCH_EXTENSION_SKIP_TYPES)


def extract_hunk_headers(m: re.Match) -> tuple[str, int, int, int, int]:
    r = list(m.groups())
    start1 = int(r[0]) if r[0] is not None else 0
    size1 = int(r[1]) if r[1] is not None else 1
    start2 = int(r[2]) if r[2] is not None else 0
    size2 = int(r[3]) if r[3] is not None else 1
    return (r[4] if r[4] is not None else ""), size1, size2, start1, start2


def check_hunk_matches(i: int, original: list[str], patch_lines: list[str], start1: int) -> bool:
    try:
        if i + 1 < len(patch_lines) and patch_lines[i + 1][0] == ' ':
            if patch_lines[i + 1].strip() != original[start1 - 1].strip():
                line = original[start1 - 1].strip()
                for enc in ['iso-8859-1', 'latin-1', 'ascii', 'utf-16']:
                    try:
                        if line.encode(enc).decode().strip() == patch_lines[i + 1].strip():
                            return False
                    except (UnicodeError, LookupError):
                        pass
                return False
    except Exception:  # noqa: BLE001
        return False
    return True


def extend_patch(original: str, patch: str, before: int, after: int, filename: str, new: str) -> str:
    if not patch or (before == 0 and after == 0) or not original:
        return patch
    if should_skip_patch(filename):
        return patch
    try:
        return process_patch_lines(patch, original, before, after, new)
    except Exception:  # noqa: BLE001
        return patch


def process_patch_lines(patch_str: str, original_file_str: str, before: int, after: int, new_file_str: str) -> str:
    file_original_lines = split_diff_lines(original_file_str)
    n_orig = len(file_original_lines)
    patch_lines = split_diff_lines(patch_str)
    head_prefix_lines = max((max(0, int(m.group(3)) - 1 + (m.group(4) == "0"))
                             for line in patch_lines if (m := RE_HUNK_HEADER.match(line))), default=0)
    file_new_lines: list[str] = []
    if new_file_str and head_prefix_lines:
        end = 0
        for _ in range(head_prefix_lines):
            nxt = new_file_str.find('\n', end)
            if nxt < 0:
                end = len(new_file_str)
                break
            end = nxt + 1
        file_new_lines = split_diff_lines(new_file_str[:end])
    out: list[str] = []
    hunk_starts = [(i, int(m.group(1))) for i, line in enumerate(patch_lines) if (m := RE_HUNK_HEADER.match(line))]
    next_hunk_start = {c[0]: f[1] for c, f in zip(hunk_starts, hunk_starts[1:])}
    is_valid_hunk = True
    start1, size1, start2, size2 = -1, -1, -1, -1
    extra_after = 0
    last_extended_old_line = 0
    try:
        for i, line in enumerate(patch_lines):
            if line.startswith('@@'):
                m = RE_HUNK_HEADER.match(line)
                if m:
                    if is_valid_hunk and (start1 != -1 and extra_after > 0):
                        out.extend(f' {x}' for x in file_original_lines[start1 + size1 - 1:start1 + size1 - 1 + extra_after])
                    section_header, size1, size2, start1, start2 = extract_hunk_headers(m)
                    header_start1, header_start2 = start1, start2
                    if size1 == 0:
                        start1 += 1
                    if size2 == 0:
                        start2 += 1
                    extra_after = min(after, max(0, next_hunk_start.get(i, n_orig + 1) - start1 - size1))
                    is_valid_hunk = check_hunk_matches(i, file_original_lines, patch_lines, start1)
                    if is_valid_hunk and (before > 0 or after > 0):
                        def limits(lines_b, start1=start1, size1=size1, start2=start2, size2=size2,
                                   extra_after=extra_after, last=last_extended_old_line):
                            lb = max(0, min(lines_b, start1 - 1, start2 - 1, start1 - last - 1))
                            es1, ez1 = start1 - lb, size1 + lb + extra_after
                            es2, ez2 = start2 - lb, size2 + lb + extra_after
                            if es1 - 1 + ez1 > n_orig:
                                cap = es1 - 1 + ez1 - n_orig
                                ez1 = max(ez1 - cap, size1)
                                ez2 = max(ez2 - cap, size2)
                            return es1, ez1, es2, ez2

                        if ALLOW_DYNAMIC_CONTEXT and file_new_lines and section_header.strip():
                            es1, ez1, es2, ez2 = limits(MAX_EXTRA_LINES_BEFORE_DYNAMIC)
                            lbo = file_original_lines[es1 - 1:start1 - 1]
                            lbn = file_new_lines[es2 - 1:start2 - 1]
                            found = False
                            for j, l2 in enumerate(lbo):
                                if section_header in l2:
                                    es1, es2 = es1 + j, es2 + j
                                    ez1, ez2 = ez1 - j, ez2 - j
                                    if lbo[j:] == lbn[j:]:
                                        found = True
                                        section_header = ''
                                    break
                            if not found:
                                es1, ez1, es2, ez2 = limits(before)
                        else:
                            es1, ez1, es2, ez2 = limits(before)
                        delta = [f' {x}' for x in file_original_lines[es1 - 1:start1 - 1]]
                        if file_new_lines:
                            delta_new = [f' {x}' for x in file_new_lines[es2 - 1:start2 - 1]]
                            if delta != delta_new:
                                mini = False
                                for j in range(len(delta)):
                                    if delta[j:] == delta_new[j:]:
                                        delta = delta[j:]
                                        es1 += j
                                        ez1 -= j
                                        es2 += j
                                        ez2 -= j
                                        mini = True
                                        break
                                if not mini:
                                    es1, ez1, es2, ez2 = limits(0)
                                    delta = []
                        if section_header and not ALLOW_DYNAMIC_CONTEXT:
                            for x in delta:
                                if section_header in x:
                                    section_header = ''
                                    break
                    else:
                        es1, ez1, es2, ez2 = start1, size1, start2, size2
                        delta = []
                    if ez1 == 0:
                        es1 = header_start1
                    if ez2 == 0:
                        es2 = header_start2
                    out.append('')
                    out.append(f'@@ -{es1},{ez1} +{es2},{ez2} @@ {section_header}')
                    out.extend(delta)
                    last_extended_old_line = es1 + ez1 - 1
                    continue
            out.append(line)
    except Exception:  # noqa: BLE001
        return patch_str
    if start1 != -1 and extra_after > 0 and is_valid_hunk:
        out.extend(f' {x}' for x in file_original_lines[start1 + size1 - 1:start1 + size1 - 1 + extra_after])
    return '\n'.join(out)


def decouple_with_line_numbers(patch: str, file: File) -> str:
    """decouple_and_convert_to_hunks_with_lines_numbers."""
    if file.edit_type == DELETED:
        return f"\n\n## File {quote_diff_filename(file.filename)} was deleted\n"
    rendered = [f"\n\n## File: {quote_diff_filename(file.filename)}\n"]
    patch_lines = split_diff_lines(patch)
    new_lines: list[str] = []
    old_lines: list[str] = []
    header_line = None
    start2 = 0
    skip = False
    m = None
    for li, line in enumerate(chain(patch_lines, (None,))):
        if line == NO_NEWLINE_AT_EOF_MARKER:
            continue
        if line is None or line.startswith('@@'):
            if line is not None:
                m = RE_HUNK_HEADER.match(line)
                if not m:
                    skip = True
                    continue
            if header_line is not None and (new_lines or old_lines):
                s = f'\n{header_line}\n'
                plus = any(x.startswith('+') for x in new_lines)
                minus = any(x.startswith('-') for x in old_lines)
                if plus or minus:
                    s = s.rstrip('\r\n') + '\n__new hunk__\n'
                    for k, x in enumerate(new_lines):
                        s += f"{start2 + k} {x}\n"
                if minus:
                    s = s.rstrip('\r\n') + '\n__old hunk__\n'
                    for x in old_lines:
                        s += f"{x}\n"
                rendered.append(s)
            if line is None:
                break
            skip = False
            header_line = line
            start2 = extract_hunk_headers(m)[4]
            new_lines, old_lines = [], []
        elif skip or header_line is None:
            continue
        elif line.startswith('+'):
            new_lines.append(line)
        elif line.startswith('-'):
            old_lines.append(line)
        else:
            if not line and li:
                if li + 1 < len(patch_lines) and patch_lines[li + 1].startswith('@@'):
                    continue
                elif li + 1 == len(patch_lines):
                    continue
            new_lines.append(line)
            old_lines.append(line)
    return "".join(rendered).rstrip('\r\n')


# ---------------------------------------------------------------- the PR as one command sees it

@dataclass
class PR:
    """What one PR-Agent command reads from the provider (the world log of that command)."""
    head: str
    files: list[File]                       # get_diff_files: after filter_ignored
    filtered_names: list[str]               # get_filtered_diff_file_names (language filter)
    languages: dict[str, float]
    messages: list[str]
    notes: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.head

    @property
    def language(self) -> str:
        return main_language(self.languages, [f.filename for f in self.files])


def pr_from_world(cmd: dict[str, Any], entries: list[dict[str, Any]]) -> PR:
    diffs = [e for e in entries if e["kind"] == "diff"]
    trees = [e for e in entries if e["kind"] == "tree"]
    commits = [e for e in entries if e["kind"] == "commits"]
    for e in entries:
        if e["kind"] == "lookup" and e.get("found"):
            raise NotCovered(f"repository context: {e['path']} exists on the target branch (build_repo_context)")
    if not diffs:
        raise NotCovered("the world log has no diff for this command")
    head = cmd["head"] if cmd.get("head") else cmd["head_sha"][:7]
    files = filter_ignored(diff_files_raw(diffs[0]["items"]))
    names = partition_by_language_filter(files)[1]
    paths = [Path(p).name for p, t in (trees[0]["items"] if trees else []) if t == "blob"]
    msgs = commits[0]["messages"] if commits else []
    return PR(head, files, names, language_percentages(paths), msgs)


def _filtered_entries(names: list[str]) -> list[str]:
    entries = sorted(names, key=lambda n: n.replace('\\', '/').rsplit('/', 1)[-1] not in AUTO_GENERATED_FILES_EXACT)
    entries = entries[:MAX_FILTERED_FILES_TO_PROMPT]
    if len(names) > MAX_FILTERED_FILES_TO_PROMPT:
        entries.append(f"... and {len(names) - MAX_FILTERED_FILES_TO_PROMPT} more")
    return entries


def pr_diff(pr: PR, *, line_numbers: bool) -> tuple[str, list[str]]:
    """get_pr_diff's full-diff path. /review: add_line_numbers_to_hunks, defer_file_notices (deleted files leave
    the source packing and come back as notices); /describe and /ask: the plain form with the filtered-files section.
    Returns the diff and, for /review, the deleted files to notice."""
    langs = sort_files_by_main_languages(pr.languages, pr.files)
    deleted: list[str] = []
    if line_numbers:
        notice = [f for lang in langs for f in lang["files"] if f.edit_type == DELETED and (line_numbers or not f.patch)]
        if notice:
            ids = {id(f) for f in notice}
            deleted = [f.filename for f in filter_ignored(notice)]
            langs = [{**lang, "files": [f for f in lang["files"] if id(f) not in ids]} for lang in langs]
    patches = []
    for lang in langs:
        for f in lang["files"]:
            if not f.patch:
                continue
            ext = extend_patch(f.base_file, f.patch, PATCH_EXTRA_LINES_BEFORE, PATCH_EXTRA_LINES_AFTER, f.filename,
                               f.head_file)
            if not ext:
                continue
            if line_numbers:
                patches.append(decouple_with_line_numbers(ext, f))
            else:
                ext = ext.replace('\n@@ ', '\n\n@@ ')
                patches.append(f"\n\n## File: {quote_diff_filename(f.filename)}\n\n{ext.strip(chr(13) + chr(10))}\n")
    if not patches:
        raise NotCovered("no file produced a patch (PR-Agent skips the command)")
    full = "\n".join(patches)
    if pr.filtered_names and not line_numbers:
        full = full + "\n\n" + FILTERED_FILES_ + "\n" + "\n".join(_filtered_entries(pr.filtered_names))
    return full, deleted


def review_notices(diff: str, pr: PR, deleted: list[str]) -> str:
    """_append_review_file_notices, when the whole request fits (checked by the caller)."""
    if pr.filtered_names:
        diff += "\n\n" + FILTERED_FILES_ + "\n" + "\n".join(_filtered_entries(pr.filtered_names))
    if deleted:
        diff += "\n\n" + DELETED_FILES_ + "\n" + "\n".join(deleted)
    return diff


def check_fits(*texts: str) -> None:
    n = sum(len(t.encode("utf-8")) for t in texts)
    if n > FIT_BYTES:
        raise NotCovered(f"the request has {n} bytes: it may not fit PR-Agent's budget (compressed diff not ported)")
