"""Q4 of the cross-harness study (docs/study-design.md): how often and how much each open-source harness's
model-facing behaviour changed across releases over the 12 months up to the Mouseion entry's version.

Reads the clones in research/study-sources/<name>/ as data (git plumbing only; never imports, builds or runs them).
Run with `python3 -I tools/atlas/q4_churn.py [--sources DIR] [--out DIR] [--only a,b] [--no-hits]`.

Method
- Window: the entry's version date minus 365 days up to that date. Releases: the entry's own release tags (one
  pattern per entry, stable releases only, version not above the entry's; dsh has only -rc tags, which count).
  `releases_in_window` is how many of them are dated in the window (tag date). swe-agent and trae-agent have no
  release tags in the window: their points are commits on the ref's first-parent history and `releases_in_window`
  counts those commits (unit "commit").
- Sampling: the last release (highest version) of each of the 12 calendar months before the entry's month, plus the
  entry's version: up to 13 points, consecutive pairs are the intervals. Months without a release are skipped, so
  an interval can span more than one month (`months` column). Quirks in OPTS: hermes renumbered its tags (ordered by
  date), omp's pre-v3 tags are pi's (dropped). The first cold run fetches blobs into the blobless clones (~40 min);
  reruns take a few minutes.
- Files: the same counting rules as Q5 (`q5_count`: languages, text assets, exclusions of tests, vendored, generated,
  docs, benchmarks; `q5_rules.in_product`: the product scope, plus OLD_SCOPE: the directories an entry's product
  lived in before a restructure) and the same categories (`q5_rules.category`), applied
  to each changed file's path at the later point (the earlier path for deletions). Rename detection on (-M), so a
  pure move counts only its edited lines. Rust `#[cfg(test)]` blocks are dropped line by line (-U0 hunks).
- Measures per interval, lines added + deleted (`git diff --numstat`, non-binary counted files):
  prompt = category prompt (prompt text assets included); toolschema = category tooldef, plus, in category tool,
  the changed lines of its text assets (.md/.txt description files) plus, in its code files, only changed lines
  matching SCHEMA_RX (approximate: descriptions, parameters, JSON-schema keys, zod `z.`, pydantic `Field(`,
  docstring quotes); loop = categories agent, context, provider, side; total = all counted files.
  `*_lines_now` are the non-empty lines of those files at the entry's version (the checked-out tree), the same for
  every row of an entry: churn relative to today's size.
- Loop-rule hits: every commit subject (no merges, product paths only) between consecutive releases in the window,
  and every CHANGELOG.md bullet of a release in the window, matched against KINDS; written to loop_rule_hits.csv
  for reading by hand (the curated list is loop_rule_changes.csv, not written by this script).
- Cross-check: where research/<entry>-versions keeps the rendered system prompt and tools at two versions (hermes,
  pi, swe-agent), their text diff next to the source churn for the same pair (release_churn_crosscheck.csv).
Outputs (in --out): release_churn.csv, release_churn_summary.csv, loop_rule_hits.csv, release_churn_crosscheck.csv
(a run with --only writes *-partial.csv files and skips the cross-check).
"""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/q4_churn.py.full-set.
import argparse
import csv
import datetime as dt
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import q5_count as C  # noqa: E402
import q5_rules as R  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))

# name, repo, ref, tag pattern (group 1 = version); None = monthly commits. OPTS: per-entry release quirks.
OPTS = {
    # hermes switched from calendar tags (v2026.9.24) to v0.21.6 in 2026-10: order its releases by date
    "hermes": {"order": "date"},
    # omp is a fork of pi: its tags before v3 (2025) are pi's own releases, inherited with the history
    "omp": {"min": (3, 0, 0)},
}
# Older layouts of the same product, outside today's product scope (q5_rules.PRODUCT is the entry version's): the
# directories that held the product's code at earlier points in the window. Without them, intervals before a
# restructure would count almost nothing.
OLD_SCOPE = {
    "opencode": ["packages/opencode/"],          # before the split into packages/core, packages/cli (2026)
    "mimo-code": ["packages/opencode/"],         # opencode fork, renamed to packages/cli
    "kimi-code": ["packages/agent-core/"],       # v1 agent core, replaced by agent-core-v2
    "prime-agent": ["packages/coding-agent/", "packages/ai/", "packages/agent/", "packages/tui/"],  # TS before Rust
}
ENTRIES = [
    ("aider", "Aider-AI/aider", "v0.86.2", r"^v(\d+\.\d+\.\d+)$"),
    ("cline", "cline/cline", "cli-v3.0.75", r"^cli-v(\d+\.\d+\.\d+)$"),
    ("code-puppy", "mpfaffenberger/code_puppy", "v0.0.971", r"^v(\d+\.\d+\.\d+)$"),
    ("code-puppy-plugins", "mpfaffenberger/code_puppy_core_plugins", "v0.0.110", r"^v(\d+\.\d+\.\d+)$"),
    ("codex", "openai/codex", "rust-v0.162.1", r"^rust-v(\d+\.\d+\.\d+)$"),
    ("continue-cli", "continuedev/continue", "d3f60ba9dd3fb5bfd3c91d6fbb41ce1aa768db45", r"^v(1\.\d+\.\d+)$"),
    ("dsh", "deepseek-ai/deepseek-harness", "dsh-v0.2.2-rc.1", r"^dsh-v(\d+\.\d+\.\d+-rc\.\d+)$"),
    ("fx", "vercel-labs/fx", "v0.0.16", r"^v(\d+\.\d+\.\d+)$"),
    ("gemini-cli", "google-gemini/gemini-cli", "v0.71.1", r"^v(\d+\.\d+\.\d+)$"),
    ("goose", "aaif-goose/goose", "v1.61.1", r"^v(\d+\.\d+\.\d+)$"),
    ("hermes", "NousResearch/hermes-agent", "v0.22.6", r"^v(\d+\.\d+\.\d+)$"),
    ("kilo", "Kilo-Org/kilocode", "v7.8.32", r"^v(\d+\.\d+\.\d+)$"),
    ("kimi-code", "MoonshotAI/kimi-code", "@moonshot-ai/kimi-code@2.2.0", r"^@moonshot-ai/kimi-code@(\d+\.\d+\.\d+)$"),
    ("mimo-code", "XiaomiMiMo/MiMo-Code", "v0.1.17", r"^v(\d+\.\d+\.\d+)$"),
    ("minimax-code", "MiniMax-AI/minimax-code", "v0.7.2", r"^v(\d+\.\d+\.\d+)$"),
    ("mini-swe-agent", "SWE-agent/mini-swe-agent", "v2.4.6", r"^v(\d+\.\d+\.\d+)$"),
    ("mistral-vibe", "mistralai/mistral-vibe", "v3.1.5", r"^v(\d+\.\d+\.\d+)$"),
    ("omp", "can1357/oh-my-pi", "v19.2.1", r"^v(\d+\.\d+\.\d+)$"),
    ("openclaw", "openclaw/openclaw", "v2026.11.1", r"^v(\d+\.\d+\.\d+)$"),
    ("opencode", "anomalyco/opencode", "v2.2.7", r"^v(\d+\.\d+\.\d+)$"),
    ("openhands-sdk", "OpenHands/software-agent-sdk", "v1.64.1", r"^v(\d+\.\d+\.\d+)$"),
    ("pi", "earendil-works/pi", "v1.5.2", r"^v(\d+\.\d+\.\d+)$"),
    ("prime-agent", "PrimeIntellect-ai/prime-agent", "v0.10.5", r"^v(\d+\.\d+\.\d+)$"),
    ("qwen-code", "QwenLM/qwen-code", "v0.25.2", r"^v(\d+\.\d+\.\d+)$"),
    ("swe-agent", "SWE-agent/SWE-agent", "3ea751c087f32b16e039a2233dd6eefecef325d5", None),
    ("trae-agent", "bytedance/trae-agent", "e839e559ac61bdd0e057c375dd1dee391fee797d", None),
]

PROMPT = {"prompt"}
TOOLDEF = {"tooldef"}
LOOP = {"agent", "context", "provider", "side"}
# Changed lines in a `tool` file that look like the model-facing schema/description (approximate).
SCHEMA_RX = re.compile(
    r"description|parameters|properties|\brequired\b|input_?schema|json_?schema|schema|\bz\.[a-z]|Field\(|"
    r"[\"']type[\"']\s*:|\btype:\s*[\"'](string|object|integer|number|boolean|array)|\benum\b|\bitems\b|"
    r"\"\"\"|'''|#\[schemars|JsonSchema|Annotated\[|\bdocstring|usage:|<parameter|when to use|inputSchema", re.I)

KINDS = [
    ("compaction", r"compact|summari[sz]|condens|context[- ]window|context overflow|context limit|prune|pruning"),
    ("retry", r"\bretr(y|ies|ied)|backoff|rate[- ]?limit|\b429\b|overloaded|transient error"),
    ("guard", r"loop detect|doom[- ]?loop|repeat(ed)? (tool|call)|stuck|max[-_ ]?(turns|steps|iterations)|"
              r"(step|turn|iteration) limit|runaway|guard|infinite loop"),
    ("reminder", r"reminder|nudge"),
    ("truncation", r"truncat|output limit|max(imum)? output|tool (output|result)s? (size|limit|cap)|spill"),
    ("side", r"\btitles?\b|session name|auto[- ]?name|side (call|request)|small model|summary model"),
    ("prompt", r"system prompt|\bprompts?\b|instructions?\b"),
    ("tooldesc", r"tool descriptions?|tool schemas?|tool definitions?|parameter (schema|description)|"
                 r"descriptions? (of|for) (the )?\w+ tool"),
]
KINDS = [(k, re.compile(rx, re.I)) for k, rx in KINDS]
NOISE = re.compile(r"^(docs?|test|tests|ci|build|chore\(deps|chore\(release|release|bump|deps)[:(]|"
                   r"^(bump|release|update dependency|merge)\b|^v?\d+\.\d+\.\d+$", re.I)


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, errors="replace")
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args[:3])} in {repo}: {r.stderr[:300]}")
    return r.stdout


def vkey(v):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?$", v)
    a, b, c, rc = m.groups()
    return (int(a), int(b), int(c), int(rc) if rc else 10**6)


def ref_info(repo, ref):
    sha = git(repo, "rev-parse", ref + "^{commit}").strip()
    out = git(repo, "for-each-ref", "--format=%(creatordate:iso-strict)", "refs/tags/" + ref, check=False).strip()
    if not out:
        out = git(repo, "log", "-1", "--format=%cI", sha).strip()
    return sha, dt.datetime.fromisoformat(out)


def releases(repo, pattern):
    rx = re.compile(pattern)
    out = git(repo, "for-each-ref", "--format=%(refname:short)\t%(creatordate:iso-strict)", "refs/tags")
    rel = []
    for line in out.splitlines():
        t, d = line.split("\t")
        m = rx.match(t)
        if m:
            rel.append((vkey(m.group(1)), t, dt.datetime.fromisoformat(d)))
    return rel


def month_key(d, back):
    y, m = d.year, d.month - back
    while m <= 0:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}"


def points_for(name, repo, ref, pattern):
    """Returns (points [(label, sha, date)], releases_in_window, unit, all releases in window sorted)."""
    sha, date = ref_info(repo, ref)
    start = date - dt.timedelta(days=365)
    months = [month_key(date, k) for k in range(12, 0, -1)]
    if pattern is None:
        out = git(repo, "log", "--first-parent", "--format=%H\t%cI", sha)
        commits = [(dt.datetime.fromisoformat(d), h) for h, d in (l.split("\t") for l in out.splitlines())]
        inwin = sorted(c for c in commits if start < c[0] <= date)
        pts = []
        for mk in months:
            cs = [c for c in inwin if c[0].strftime("%Y-%m") == mk]
            if cs:
                pts.append((cs[-1][1][:9], cs[-1][1], cs[-1][0]))
        pts.append((ref[:9], sha, date))
        return pts, len(inwin), "commit", [(c[1][:9], c[1], c[0]) for c in inwin]
    opt = OPTS.get(name, {})
    rel = releases(repo, pattern)
    rel = [r for r in rel if r[0] >= opt.get("min", (0,))]
    m = re.match(pattern, ref)
    ev = vkey(m.group(1)) if m else None
    if ev is None or opt.get("order") == "date":  # a commit ref (continue-cli), or renumbered: by date
        rel = [r for r in rel if r[2] < date and r[1] != ref]
        rel = [((r[2],) + r[0], r[1], r[2]) for r in rel]  # order key = date first
    else:
        rel = [r for r in rel if r[0] < ev]
    inwin = sorted((r for r in rel if start < r[2] <= date), key=lambda r: r[0])
    pts, last = [], None
    for mk in months:
        rs = [r for r in rel if r[2].strftime("%Y-%m") == mk]
        if rs:
            r = max(rs, key=lambda r: r[0])
            if last is None or r[0] > last:
                pts.append((r[1], r[1], r[2]))
                last = r[0]
    pts.append((ref, sha, date))
    n_in = len(inwin) + 1  # the entry's own release
    return pts, n_in, "release", [(r[1], r[1], r[2]) for r in inwin] + [(ref, sha, date)]


# ---- file selection (mirrors q5_count.main) ----

def file_lang(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in C.CODE and C.CODE[ext]:
        return C.CODE[ext]
    if ext in C.STYLE:
        return None
    if ext in C.TEXT and C.TEXT_MODEL.search("/" + path) and not C.TEXT_NOT.search(path) and \
            not C.DATA_TEXT.search(path):
        return "text"
    if ext in (".yaml", ".yml") and not C.TEXT_NOT.search(path):
        return "yaml?"
    return None


def keep(name, path, text):
    """(lang, category) if the file is counted, else None."""
    if not R.in_product(name, path) and not any(path.startswith(p) for p in OLD_SCOPE.get(name, [])):
        return None
    lang = file_lang(path)
    if lang is None:
        return None
    if text is None:
        return None
    if lang == "yaml?":
        if not C.YAML_PROMPT.search(text):
            return None
        lang = "text"
    lines = [l for l in text.split("\n") if l.strip()]
    if lang in ("js", "ts") and lines and max(len(l) for l in lines) > 2000:
        return None
    if C.classify(path, "\n".join(lines[:5])):
        return None
    return lang, R.category(name, path)[0]


def rust_test_lines(text):
    """1-based line numbers inside `#[cfg(test)]` items (same brace matching as q5_count.strip_rust_tests)."""
    lines, out, i = text.split("\n"), set(), 0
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
            out.update(range(i + 1, j + 2))
            i = j + 1
            continue
        i += 1
    return out


class Blobs:
    """`git cat-file --batch` reader; a blob the promisor remote cannot serve reads as missing (None)."""

    def __init__(self, repo):
        self.repo = repo
        self.p = None
        self.failed = 0

    def _start(self):
        self.p = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def get(self, rev, path):
        if self.p is None:
            self._start()
        try:
            self.p.stdin.write(f"{rev}:{path}\n".encode())
            self.p.stdin.flush()
            hdr = self.p.stdout.readline().decode()
            if not hdr:
                raise BrokenPipeError
            if hdr.rstrip().endswith("missing") or " " not in hdr:
                return None
            size = int(hdr.split()[2])
            data = self.p.stdout.read(size)
            self.p.stdout.read(1)
            return data.decode("utf-8", errors="replace")
        except (BrokenPipeError, ValueError):
            self.failed += 1
            self.close()
            return None

    def close(self):
        if self.p is not None:
            try:
                self.p.stdin.close()
            except BrokenPipeError:
                pass
            self.p.wait()
            self.p = None


def numstat(repo, a, b):
    """[(added, deleted, old_path, new_path)] for non-binary files, renames resolved."""
    out = git(repo, "-c", "diff.renameLimit=20000", "diff", "--numstat", "-z", "-M", a, b)
    toks, res, i = out.split("\0"), [], 0
    while i < len(toks):
        t = toks[i]
        if not t.strip():
            i += 1
            continue
        ad, de, p = t.split("\t", 2)
        if p == "":  # rename: next two tokens are old, new
            old, new = toks[i + 1], toks[i + 2]
            i += 3
        else:
            old = new = p
            i += 1
        if ad == "-":
            continue
        res.append((int(ad), int(de), old, new))
    return res


def hunks(repo, a, b, paths):
    """{new_path: [(sign, old_lineno|new_lineno, text)]} from `git diff -U0 -M` limited to paths."""
    res = {}
    paths = sorted(set(paths))
    for k in range(0, len(paths), 400):
        out = git(repo, "-c", "diff.renameLimit=20000", "diff", "-U0", "-M", "--no-color", a, b, "--",
                  *paths[k:k + 400])
        cur, ol, nl, last_old = None, 0, 0, None
        for line in out.split("\n"):
            if line.startswith("diff --git"):
                cur = None
            elif line.startswith("--- "):
                o = line[4:]
                last_old = o[2:] if o.startswith("a/") else None
            elif line.startswith("+++ "):
                p = line[4:]
                cur = p[2:] if p.startswith("b/") else last_old
                if cur is not None:
                    res.setdefault(cur, [])
            elif line.startswith("@@"):
                m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
                ol, nl = int(m.group(1)), int(m.group(2))
            elif cur is not None and line.startswith("+"):
                res[cur].append(("+", nl, line[1:]))
                nl += 1
            elif cur is not None and line.startswith("-"):
                res[cur].append(("-", ol, line[1:]))
                ol += 1
    return res


def interval(name, repo, a, b, blobs):
    rows = numstat(repo, a, b)
    files = []  # (added, deleted, old, new, lang, cat)
    for ad, de, old, new in rows:
        side, path = (b, new)
        text = blobs.get(b, new)
        if text is None:  # deleted
            side, path = (a, old)
            text = blobs.get(a, old)
        k = keep(name, path, text)
        if k is None:
            continue
        files.append([ad, de, old, new, k[0], k[1]])
    # line-level passes: Rust test blocks, tool files' schema lines
    # a tool's text asset (.md/.txt description file) is all description: counted whole, no regex
    tool_schema = sum(f[0] + f[1] for f in files if f[5] == "tool" and f[4] == "text")
    need = [f for f in files if f[4] == "rs" or (f[5] == "tool" and f[4] != "text")]
    if need:
        hk = hunks(repo, a, b, [p for f in need for p in {f[2], f[3]}])
        for f in need:
            h = hk.get(f[3])
            if h is None:
                continue
            if f[4] == "rs":
                tn = rust_test_lines(blobs.get(b, f[3]) or "")
                to = rust_test_lines(blobs.get(a, f[2]) or "")
                h = [x for x in h if not ((x[0] == "+" and x[1] in tn) or (x[0] == "-" and x[1] in to))]
                f[0] = sum(1 for x in h if x[0] == "+")
                f[1] = sum(1 for x in h if x[0] == "-")
            if f[5] == "tool" and f[4] != "text":
                tool_schema += sum(1 for x in h if SCHEMA_RX.search(x[2]))
    agg = {"prompt": 0, "tooldef": 0, "loop": 0, "tool": 0, "total": 0, "files": 0}
    pfiles = []
    for ad, de, old, new, lang, cat in files:
        n = ad + de
        if n == 0:
            continue
        agg["total"] += n
        agg["files"] += 1
        if cat in PROMPT:
            agg["prompt"] += n
            pfiles.append(new)
        elif cat in TOOLDEF:
            agg["tooldef"] += n
        elif cat in LOOP:
            agg["loop"] += n
        elif cat == "tool":
            agg["tool"] += n
    agg["toolschema"] = agg["tooldef"] + tool_schema
    agg["tool_schema_lines"] = tool_schema
    agg["prompt_files"] = len(pfiles)
    return agg


def sizes_now(name, repo):
    """Non-empty lines at the checked-out entry version, by measure."""
    s = {"prompt": 0, "toolschema": 0, "tooldef": 0, "tool": 0, "loop": 0, "total": 0}
    for p in git(repo, "ls-files", "-z").split("\0"):
        if not p or file_lang(p) is None:
            continue
        fp = os.path.join(repo, p)
        if os.path.islink(fp) or not os.path.isfile(fp):
            continue
        try:
            text = open(fp, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        k = keep(name, p, text)
        if k is None:
            continue
        if k[0] == "rs":
            text = C.strip_rust_tests(text)
        n = sum(1 for l in text.split("\n") if l.strip())
        s["total"] += n
        cat = k[1]
        if cat in PROMPT:
            s["prompt"] += n
        elif cat in TOOLDEF:
            s["tooldef"] += n
        elif cat in LOOP:
            s["loop"] += n
        elif cat == "tool":
            s["tool"] += n
    s["toolschema"] = s["tooldef"]  # tool files' schema share is not measured at rest
    return s


# ---- loop-rule keyword hits ----

def product_pathspec(name):
    scope = R.PRODUCT.get(name)
    if not scope:
        return []
    inc = [p for p in scope if not p.startswith("!")]
    exc = [":(exclude)" + p[1:] for p in scope if p.startswith("!")]
    return (inc or ["."]) + exc


def kinds_of(text):
    return [k for k, rx in KINDS if rx.search(text)]


def changelog_sections(text):
    """{version: [bullet lines]} from a Keep-a-Changelog style file (## [x.y.z] / ## x.y.z / # vX)."""
    secs, cur = {}, None
    for line in text.split("\n"):
        m = re.match(r"^#{1,3}\s*\[?v?(\d+\.\d+\.\d+)\]?", line)
        if m:
            cur = m.group(1)
            secs.setdefault(cur, [])
            continue
        if cur and re.match(r"^\s*[-*]\s+", line):
            secs[cur].append(re.sub(r"^\s*[-*]\s+", "", line).strip())
    return secs


def hits(name, repo, ref, allrel):
    rows = []
    spec = product_pathspec(name)
    prev = None
    for label, sha, date in allrel:
        if prev is not None:
            out = git(repo, "log", "--no-merges", "--format=%h\t%s", f"{prev}..{sha}", "--", *spec, check=False)
            for line in out.split("\n"):
                if "\t" not in line:
                    continue
                h, s = line.split("\t", 1)
                if NOISE.search(s):
                    continue
                for k in kinds_of(s):
                    rows.append((name, label, date.date().isoformat(), k, s[:200], f"commit {h}"))
        prev = sha
    vers = {}
    for label, sha, date in allrel:
        m = re.search(r"(\d+\.\d+\.\d+)", label)
        if m:
            vers[m.group(1)] = (label, date)
    cls = [p for p in git(repo, "ls-files").splitlines()
           if os.path.basename(p) == "CHANGELOG.md" and (p == "CHANGELOG.md" or R.in_product(name, p))
           and not C.classify(p, "")]
    for cl in cls:
        fp = os.path.join(repo, cl)
        if not os.path.isfile(fp):
            continue
        secs = changelog_sections(open(fp, encoding="utf-8", errors="replace").read())
        for v, bullets in secs.items():
            if v not in vers:
                continue
            for bl in bullets:
                for k in kinds_of(bl):
                    rows.append((name, vers[v][0], vers[v][1].date().isoformat(), k, bl[:200], f"{cl} {v}"))
    return rows


# Rendered prompts/tools kept in research/<entry>-versions at two versions, against source churn for the same pair.
CROSS = [
    ("hermes", "v0.22.1", "v0.22.6", "hermes-versions", "0.22.1", "0.22.6"),
    ("pi", "v1.2.0", "v1.5.2", "pi-versions", "1.2.0", "1.5.2"),
    ("swe-agent", "v1.1.0", "3ea751c087f32b16e039a2233dd6eefecef325d5", "swe-agent-versions", "1.1.0", "main-3ea751c"),
]


def text_delta(x, y):
    import difflib
    lx, ly = x.split("\n"), y.split("\n")
    lines = sum(1 for d in difflib.ndiff(lx, ly) if d[:1] in "+-")
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    chars = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
    return lines, chars


def tools_delta(a, b):
    import json
    ta = {t["function"]["name"]: t["function"] for t in json.load(open(a))}
    tb = {t["function"]["name"]: t["function"] for t in json.load(open(b))}
    both = set(ta) & set(tb)
    desc = sum(1 for n in both if ta[n].get("description") != tb[n].get("description"))
    par = sum(1 for n in both if ta[n].get("parameters") != tb[n].get("parameters"))
    ja = json.dumps([ta[n] for n in sorted(ta)], indent=1, sort_keys=True)
    jb = json.dumps([tb[n] for n in sorted(tb)], indent=1, sort_keys=True)
    return len(ta), len(tb), len(set(tb) - set(ta)), len(set(ta) - set(tb)), desc, par, text_delta(ja, jb)


def crosscheck(sources):
    rows = []
    for name, a, b, d, va, vb in CROSS:
        repo = os.path.join(sources, name)
        rd = os.path.join(ROOT, "research", d)
        bl = Blobs(repo)
        g = interval(name, repo, a, b, bl)
        bl.close()
        row = {"entry": name, "from_ref": a, "to_ref": b, "src_prompt_lines_changed": g["prompt"],
               "src_toolschema_lines_changed": g["toolschema"], "src_loop_lines_changed": g["loop"]}
        pa, pb = (os.path.join(rd, f"system-prompt-{v}.txt") for v in (va, vb))
        if os.path.isfile(pa) and os.path.isfile(pb):
            x, y = open(pa).read(), open(pb).read()
            row["rendered_prompt_chars"] = f"{len(x)}->{len(y)}"
            row.update(zip(("rendered_prompt_lines_changed", "rendered_prompt_chars_changed"), text_delta(x, y)))
        ta, tb = (os.path.join(rd, f"tools-{v}.json") for v in (va, vb))
        if os.path.isfile(ta) and os.path.isfile(tb):
            na, nb, add, rem, desc, par, (jl, jc) = tools_delta(ta, tb)
            row.update(tools=f"{na}->{nb}", tools_added=add, tools_removed=rem, tools_desc_changed=desc,
                       tools_params_changed=par, rendered_tools_json_lines_changed=jl,
                       rendered_tools_json_chars_changed=jc)
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=os.path.join(ROOT, "research", "study-sources"))
    ap.add_argument("--out", default=HERE)
    ap.add_argument("--only", default="")
    ap.add_argument("--no-hits", action="store_true")
    args = ap.parse_args()
    only = set(filter(None, args.only.split(",")))
    det, summ, hitrows = [], [], []
    for name, repo_id, ref, pattern in ENTRIES:
        if only and name not in only:
            continue
        repo = os.path.join(args.sources, name)
        pts, n_rel, unit, allrel = points_for(name, repo, ref, pattern)
        now = sizes_now(name, repo)
        blobs = Blobs(repo)
        rows = []
        for (la, a, da), (lb, b, db) in zip(pts, pts[1:]):
            g = interval(name, repo, a, b, blobs)
            months = (db.year - da.year) * 12 + db.month - da.month
            rows.append({
                "entry": name, "from_ref": la, "to_ref": lb, "from_date": da.date().isoformat(),
                "to_date": db.date().isoformat(), "months": months,
                "prompt_lines_changed": g["prompt"], "prompt_lines_now": now["prompt"],
                "prompt_files_changed": g["prompt_files"],
                "toolschema_lines_changed": g["toolschema"], "tooldef_lines_changed": g["tooldef"],
                "tool_file_schema_lines_changed": g["tool_schema_lines"], "tooldef_lines_now": now["tooldef"],
                "tool_file_lines_changed": g["tool"], "tool_lines_now": now["tool"],
                "loop_lines_changed": g["loop"], "loop_lines_now": now["loop"],
                "total_lines_changed": g["total"], "total_lines_now": now["total"], "files_changed": g["files"],
            })
            print(f"{name} {la}..{lb}: prompt {g['prompt']} toolschema {g['toolschema']} loop {g['loop']} "
                  f"total {g['total']}", file=sys.stderr, flush=True)
        blobs.close()
        det += rows
        h = [] if args.no_hits else hits(name, repo, ref, allrel)
        hitrows += h

        def col(k):
            return [r[k] for r in rows]

        def med(xs):
            return statistics.median(xs) if xs else ""

        tot = sum(col("total_lines_changed"))
        mf = sum(col("prompt_lines_changed")) + sum(col("toolschema_lines_changed")) + sum(col("loop_lines_changed"))
        summ.append({
            "entry": name, "repo": repo_id, "entry_ref": ref, "entry_date": pts[-1][2].date().isoformat(),
            "first_point": pts[0][0], "first_date": pts[0][2].date().isoformat(), "unit": unit,
            "releases_in_window": n_rel, "intervals": len(rows),
            "intervals_prompt_changed": sum(1 for x in col("prompt_lines_changed") if x),
            "intervals_toolschema_changed": sum(1 for x in col("toolschema_lines_changed") if x),
            "intervals_loop_changed": sum(1 for x in col("loop_lines_changed") if x),
            "prompt_median": med(col("prompt_lines_changed")), "prompt_total": sum(col("prompt_lines_changed")),
            "prompt_lines_now": now["prompt"],
            "toolschema_median": med(col("toolschema_lines_changed")),
            "toolschema_total": sum(col("toolschema_lines_changed")), "tooldef_lines_now": now["tooldef"],
            "tool_lines_now": now["tool"],
            "loop_median": med(col("loop_lines_changed")), "loop_total": sum(col("loop_lines_changed")),
            "loop_lines_now": now["loop"],
            "total_median": med(col("total_lines_changed")), "total_total": tot, "total_lines_now": now["total"],
            "model_facing_share": round(mf / tot, 4) if tot else "",
            "prompt_total_rel_now": round(sum(col("prompt_lines_changed")) / now["prompt"], 3) if now["prompt"] else "",
            "loop_total_rel_now": round(sum(col("loop_lines_changed")) / now["loop"], 3) if now["loop"] else "",
            "keyword_hits": len(h),
            **{f"hits_{k}": sum(1 for x in h if x[3] == k) for k, _ in KINDS},
        })
    os.makedirs(args.out, exist_ok=True)
    sfx = "" if not only else "-partial"
    for fn, rows in (("release_churn", det), ("release_churn_summary", summ)):
        if rows:
            with open(os.path.join(args.out, fn + sfx + ".csv"), "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    if not only:
        cc = crosscheck(args.sources)
        keys = []
        for r in cc:
            keys += [k for k in r if k not in keys]
        with open(os.path.join(args.out, "release_churn_crosscheck.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(cc)
    if not args.no_hits:
        with open(os.path.join(args.out, "loop_rule_hits" + sfx + ".csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["entry", "release", "date", "kind", "text", "source"])
            w.writerows(hitrows)


if __name__ == "__main__":
    main()
