"""Q4 addendum: q4_churn.py's method, unchanged, on the specialized entries (15, plus DeerFlow of round S3) (q5_rules_specialized's product
scopes and rules). Entries without release tags (open-deep-research, dr-tulu2) use monthly commits on the ref's
first-parent history, as swe-agent and trae-agent. stagehand and storm sit on a commit (the clone's) after their
last tag; their releases are the product's own tags up to it. Q5's count corrections (little-coder's
.pi/extensions, PR-Agent's and ChatDev's prompt files, Prospero's test programs) apply here too.
usage (from the mouseion root): python3 -I tools/atlas/q4_specialized.py [--no-hits]
writes tools/atlas/release_churn_specialized.csv, release_churn_summary_specialized.csv,
loop_rule_hits_specialized.csv (each with a set column) and release_churn_summary_all.csv (coding + specialized)."""
import csv, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import q5_rules_specialized  # noqa: E402,F401  (patches q5_rules' PRODUCT and rules)
import q4_churn as Q  # noqa: E402
V = r"^v(\d+\.\d+\.\d+)$"
Q.ENTRIES = [
    ("aide", "WecoAI/aideml", "v0.2.2", V),
    ("browser-use", "browser-use/browser-use", "1.0.12", r"^(\d+\.\d+\.\d+)$"),
    ("pine", "pine-agent/pine", "v0.85.0", V),
    ("open-deep-research", "langchain-ai/open_deep_research", "1b7d2e80", None),
    ("nod", "nod", "nod-v0.10.11", r"^nod-v(\d+\.\d+\.\d+)$"),
    ("pr-agent", "qodo-ai/pr-agent", "v0.51.0", V),
    ("little-coder", "little-coder", "v1.20.0", V),
    ("vanna", "vanna-ai/vanna", "v2.0.2", V),
    ("agentlab", "ServiceNow/AgentLab", "v0.4.2", V),
    ("stagehand", "browserbase/stagehand", "a64ed2a87f4128a918f8ab2dca6f59f0c5aed1a7", r"^@browserbasehq/stagehand@(\d+\.\d+\.\d+)$"),
    ("gpt-researcher", "assafelovic/gpt-researcher", "v3.8.0", V),
    ("storm", "stanford-oval/storm", "e999204097175863689b4dcb66e2870f2086bf9b", V),
    ("dr-tulu2", "dr-tulu2", "9ef5fd0d", None),
    ("chatdev", "OpenBMB/ChatDev", "v2.2.0", V),
    ("prospero", "prospero", "v0.24.0", V),
    # round S3: only DeerFlow's source copy carries its history; Skyvern's is a depth-1 clone, DB-GPT's and R&D-Agent's
    # are release archives (no network for this addendum), so they have no Q4 rows
    ("deerflow", "bytedance/deer-flow", "v2.2.0", V),
]
# repo ids: from research/study-sources/<name>.clone.log where the short name above is a placeholder
for i, (n, r, ref, p) in enumerate(Q.ENTRIES):
    log = os.path.join(Q.ROOT, "research", "study-sources", n + ".clone.log")
    if os.path.exists(log):
        Q.ENTRIES[i] = (n, open(log).readline().split()[1], ref, p)
# Q5's count corrections for the specialized originals (q5_specialized.py), applied to every file Q4 counts
from q5_specialized import PROSPERO_TESTS, EXTRA_TEXT  # noqa: E402
C, R = Q.C, Q.R
_keep = Q.keep
def keep(name, path, text):
    if name == "prospero" and PROSPERO_TESTS.search(path):
        return None
    if name in EXTRA_TEXT and EXTRA_TEXT[name].search(path):
        return ("text", R.category(name, path)[0]) if text is not None and R.in_product(name, path) else None
    if name == "little-coder" and path.startswith(".pi/extensions/") and text is not None and R.in_product(name, path):
        lang = Q.file_lang(path)
        lines = [l for l in text.split("\n") if l.strip()]
        if lang and lang != "yaml?" and C.classify(path, "\n".join(lines[:5])) == "agent-meta" and not (
                C.TEST_DIR.search(path) or C.TEST_FILE.search(path) or C.BENCH.search(path) or C.DOCS.search(path)):
            return lang, R.category(name, path)[0]
    return _keep(name, path, text)
Q.keep = keep
out = tempfile.mkdtemp()
sys.argv = [sys.argv[0], "--out", out, "--only", ",".join(e[0] for e in Q.ENTRIES)] + sys.argv[1:]
Q.main()
for src, dst in [("release_churn", "release_churn_specialized"), ("release_churn_summary", "release_churn_summary_specialized"),
                 ("loop_rule_hits", "loop_rule_hits_specialized")]:
    p = os.path.join(out, src + "-partial.csv")
    if not os.path.exists(p): continue
    rows = list(csv.DictReader(open(p)))
    if not rows: continue
    with open(os.path.join(HERE, dst + ".csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["set"] + list(rows[0])); w.writeheader()
        for r in rows: w.writerow({"set": "specialized", **r})
a = [{"set": "coding", **r} for r in csv.DictReader(open(os.path.join(HERE, "release_churn_summary.csv")))]
b = list(csv.DictReader(open(os.path.join(HERE, "release_churn_summary_specialized.csv"))))
with open(os.path.join(HERE, "release_churn_summary_all.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(a[0])); w.writeheader(); w.writerows(a + [{k: r.get(k, "") for k in a[0]} for r in b])
