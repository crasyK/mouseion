"""Q5 of the cross-harness study (docs/study/q4-q5.md): count the source lines of each original's repository.

Reads the checked-out sources in research/study-sources/<name>/ as data (never imports, builds or runs them) and
writes one row per counted file: name, path, language, non-empty lines, and why a file is left out (if it is).
Run with `python3 -I tools/atlas/q5_count.py <sources-dir> <out.tsv>`.

What counts (the rules in q4-q5.md §2.1):
- code: Python, TypeScript/JavaScript (not .d.ts, not minified), Rust, Go, Zig, Kotlin, Java, Swift, C/C++,
  C#, shell, Svelte/Vue/Astro; non-empty lines, comments included (as the anatomy counted).
- text assets that are model-facing in the source tree (prompt and template files: .md/.txt/.j2/.jinja/.tmpl/.prompt
  and .yaml/.yml whose path names a prompt, template, agent, skill or instruction) count as "text".
- left out: tests (test dirs and test-named files, Rust `#[cfg(test)]` modules), vendored code, generated files,
  docs/website/examples, benchmarks and evals, lockfiles, data (JSON etc.), CSS/HTML (reported separately).
"""
import os
import re
import subprocess
import sys

CODE = {
    ".py": "py", ".pyi": None, ".ts": "ts", ".tsx": "ts", ".mts": "ts", ".cts": "ts", ".js": "js", ".jsx": "js",
    ".mjs": "js", ".cjs": "js", ".rs": "rs", ".go": "go", ".zig": "zig", ".kt": "kt", ".kts": "kt", ".java": "java",
    ".swift": "swift", ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".hpp": "c", ".m": "c", ".cs": "cs",
    ".sh": "sh", ".bash": "sh", ".ps1": "sh", ".svelte": "ts", ".vue": "ts", ".astro": "ts", ".lua": "lua",
    ".rb": "rb", ".dart": "dart",
}
STYLE = {".css", ".scss", ".less", ".html", ".htm"}
TEXT = {".md", ".txt", ".j2", ".jinja", ".jinja2", ".tmpl", ".tpl", ".gotmpl", ".prompt", ".yaml", ".yml", ".mdx", ".hbs"}
TEXT_MODEL = re.compile(r"prompt|template|instruction|system|agents?/|skills?/|persona|tool[-_]?desc|/tools?/", re.I)
YAML_PROMPT = re.compile(r"^\s*(system_template|instance_template|next_step_template|format_error_template|"
                         r"system_prompt|prompt_template|[a-z_]*_template)\s*:", re.M)
DATA_TEXT = re.compile(r"\.json\.txt$|glyph|/references?/|wordlist|dictionary|/locales?/|/i18n/|plugin-catalog", re.I)
TEXT_NOT = re.compile(r"(^|/)(readme|changelog|license|contributing|code_of_conduct|security|authors|notice|"
                      r"claude|agents|gemini|copilot-instructions|pull_request_template|issue_template)\.(md|txt|mdx)$", re.I)

TEST_DIR = re.compile(r"(^|/)(tests?|__tests__|__test__|spec|specs|e2e|integration[-_]tests?|testdata|test[-_]?data|"
                      r"fixtures?|__fixtures__|__mocks__|mocks?|__snapshots__|snapshots|testing|test[-_]utils|test[-_]support|[\w-]+_tests|"
                      r"test[-_]?helpers|conformance|qa|smoke)(/|$)", re.I)
TEST_FILE = re.compile(r"(_test\.go|\.test\.[cm]?[jt]sx?|\.spec\.[cm]?[jt]sx?|(^|/)test_[^/]*\.py|_test\.py|"
                       r"(^|/)conftest\.py|_tests?\.rs|(^|/)tests?\.rs|\.stories\.[jt]sx?|\.vitest\.[jt]sx?|\.bench\.[jt]s|"
                       r"(^|/)testutil[^/]*|(^|/)mock[^/]*\.(go|ts|py|rs)|_tests?\.(zig|ts|py|go)|(^|/)tests?_[^/]*\.(zig|rs)|[-_.]test[-_.]?(support|utils?|helpers?|harness)[^/]*|(^|/)test[-_]?(support|utils?|helpers?|harness)[^/]*)$", re.I)
VENDOR = re.compile(r"(^|/)(vendor|vendored|third[-_]party|node_modules|external|\.venv|deps)(/|$)", re.I)
GEN_PATH = re.compile(r"(\.generated\.|\.gen\.|_pb2(_grpc)?\.py|\.pb\.go|\.pb\.ts|(^|/)(gen|generated|__generated__|"
                      r"codegen-out)/|\.min\.js|\.d\.ts$|(^|/)dist/|(^|/)build/|bindings\.ts$|schema\.generated)", re.I)
GEN_MARK = re.compile(r"@generated|Code generated .* DO NOT EDIT|auto-?generated|do not edit (this|manually)", re.I)
DOCS = re.compile(r"(^|/)(docs?|documentation|website|site|www|examples?|cookbook|demos?|samples?|tutorials?|"
                  r"blog|landing|\.github|\.vscode|\.idea|\.devcontainer|\.changeset|\.husky|"
                  r"contributors|translations)(/|$)", re.I)
BENCH = re.compile(r"(^|/)(bench(es|marks?)?|evals?|evaluation|swe[-_]?bench|harbor|terminal[-_]bench)(/|$)", re.I)
AGENT_META = re.compile(r"^\.[^/]+/|(^|/)\.(agents|claude|cursor|opencode|kilo|codex|gemini|qwen|kimi|crush|goose|cline|"
                        r"clinerules|windsurf)(/|$)", re.I)


def strip_rust_tests(text):
    """Drop `#[cfg(test)]` items (usually `mod tests { ... }`) by brace matching; good enough for counting."""
    out, i, lines = [], 0, text.split("\n")
    while i < len(lines):
        if lines[i].strip().startswith("#[cfg(test)]"):
            j, depth, opened = i + 1, 0, False
            while j < len(lines):
                depth += lines[j].count("{") - lines[j].count("}")
                if "{" in lines[j]:
                    opened = True
                if (opened and depth <= 0) or (not opened and lines[j].rstrip().endswith(";")):
                    break
                j += 1
            i = j + 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def classify(path, head):
    if VENDOR.search(path):
        return "vendored"
    if AGENT_META.search(path):
        return "agent-meta"
    if TEST_DIR.search(path) or TEST_FILE.search(path):
        return "test"
    if BENCH.search(path):
        return "bench"
    if DOCS.search(path):
        return "docs"
    if GEN_PATH.search(path) or GEN_MARK.search(head):
        return "generated"
    return ""


def main(src, out):
    with open(out, "w") as f:
        f.write("name\tpath\tlang\tlines\texcluded\n")
        for name in sorted(os.listdir(src)):
            d = os.path.join(src, name)
            if not os.path.isdir(os.path.join(d, ".git")):
                continue
            files = subprocess.run(["git", "-C", d, "ls-files", "-z"], capture_output=True, text=True).stdout
            for p in files.split("\0"):
                if not p:
                    continue
                ext = os.path.splitext(p)[1].lower()
                if ext in CODE and CODE[ext]:
                    lang = CODE[ext]
                elif ext in STYLE:
                    lang = "style"
                elif ext in TEXT and TEXT_MODEL.search("/" + p) and not TEXT_NOT.search(p) and not DATA_TEXT.search(p):
                    lang = "text"
                elif ext == ".toml" and re.search(r"(^|/)prompts?/", p):
                    lang = "text"
                elif ext in (".yaml", ".yml") and not TEXT_NOT.search(p):
                    lang = "yaml?"  # kept only if it holds prompt templates (checked below)
                else:
                    continue
                fp = os.path.join(d, p)
                if os.path.islink(fp) or not os.path.isfile(fp):
                    continue
                try:
                    text = open(fp, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                if lang == "yaml?":
                    if not YAML_PROMPT.search(text):
                        continue
                    lang = "text"
                if lang == "rs":
                    text = strip_rust_tests(text)
                lines = [l for l in text.split("\n") if l.strip()]
                if lang in ("js", "ts") and lines and max(len(l) for l in lines) > 2000:
                    ex = "generated"  # minified or bundled
                else:
                    ex = classify(p, "\n".join(lines[:5]))
                if lang == "style" and not ex:
                    ex = "style"
                f.write(f"{name}\t{p}\t{lang}\t{len(lines)}\t{ex}\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
