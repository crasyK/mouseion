"""Q5 for the 19 specialized originals (cross-harness study addendum, 2026-12-10; docs/study/specialized.md; the
four of round S3 added the same day, their sources local copies in research/study-sources/, see the clone logs).

    python3 -I tools/atlas/q5_count.py <dir with the 15 checkouts> /tmp/files15.tsv
    python3 -I tools/atlas/q5_specialized.py /tmp/files15.tsv <sources-dir> draw      # the hand-check draw (once)
    python3 -I tools/atlas/q5_specialized.py /tmp/files15.tsv <sources-dir> share     # loop_share_specialized.csv

Same counting, scopes, categories and readings as the coding study (q5_count, q5_rules, q5_share), with the rules of
q5_rules_specialized and four count corrections found by listing each original's largest left-out files:
 1. little-coder's product code sits in `.pi/extensions/` (package.json `files`), which q5_count leaves out as a
    repository's own agent folder: counted, with its tests still left out;
 2. prompt files in formats q5_count doesn't list: PR-Agent's `pr_agent/settings/*prompts*.toml`, ChatDev's
    workflow files `yaml_instance/*.yaml` (role prompts);
 3. Prospero's test programs in src/ (main_test, main_fuzz, selftest, ...) left out as tests;
 4. (sensitivity only, both sets) hand-written TypeScript that q5_count takes for minified because one line passes
    2,000 characters (a long prompt string): Nod 9 files, pine 1.
The hand check is its own: 4 loop-classified and 4 other files per original, line-weighted, seed fixed
(q5_sample_specialized.tsv; the draw over all 19 reproduces the first 15's 118 rows, the four of round S3 add 32);
the base reading uses its pooled rates, and the coding check's rates as a sensitivity."""
import csv, collections, math, os, random, re, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import q5_count as C  # noqa: E402
import q5_rules_specialized as Q  # noqa: E402
from q5_share import wilson, TOOL_MODEL_SIDE, THRESHOLD  # noqa: E402
HERE = os.path.dirname(os.path.abspath(__file__))
PROSPERO_TESTS = re.compile(r"^src/(main_test|main_fuzz|main_edgetest|main_fonttest|selftest\w*|arenacheck|memreport)\.cpp$")
EXTRA_TEXT = {"pr-agent": re.compile(r"^pr_agent/settings/[^/]*prompts[^/]*\.toml$"), "chatdev": re.compile(r"^yaml_instance/[^/]+\.ya?ml$")}

def loc(p):
    return sum(1 for l in open(p, encoding="utf-8", errors="replace") if l.strip())

def rows(files, src, longline=False):
    out = []
    for r in csv.DictReader(open(files), delimiter="\t"):
        n, p, ex = r["name"], r["path"], r["excluded"]
        if n == "little-coder" and ex == "agent-meta" and p.startswith(".pi/extensions/"):
            ex = ""
            if C.TEST_DIR.search(p) or C.TEST_FILE.search(p): ex = "test"
            elif C.BENCH.search(p): ex = "bench"
            elif C.DOCS.search(p): ex = "docs"
        if n == "prospero" and PROSPERO_TESTS.search(p): ex = "test"
        if longline and ex == "generated" and r["lang"] in ("ts", "js"):
            L = [l for l in open(os.path.join(src, n, p), encoding="utf-8", errors="replace").read().split("\n") if l.strip()]
            if L and not C.GEN_PATH.search(p) and not C.GEN_MARK.search("\n".join(L[:5])) and sum(len(l) > 2000 for l in L) / len(L) < 0.02:
                ex = C.classify(p, "\n".join(L[:5]))
        out.append(dict(name=n, path=p, lang=r["lang"], lines=int(r["lines"]), excluded=ex))
    for n, rx in EXTRA_TEXT.items():
        d = os.path.join(src, n)
        if not os.path.isdir(d): continue
        for root, _, fs in os.walk(d):
            for f in fs:
                p = os.path.relpath(os.path.join(root, f), d)
                if rx.search(p): out.append(dict(name=n, path=p, lang="text", lines=loc(os.path.join(d, p)), excluded=""))
    return out

def product(rs):
    return [x for x in rs if not x["excluded"] and x["name"] in Q.SPECIALIZED and Q.in_product(x["name"], x["path"])]

def draw(files, src, out):
    rng = random.Random(20261210)
    rs = product(rows(files, src))
    w = csv.writer(open(out, "w"), delimiter="\t"); w.writerow(["id", "entry", "stratum", "rule_category", "lines", "path", "judged", "note"])
    i = 0
    for n in Q.SPECIALIZED:
        mine = [(x, Q.category(n, x["path"])[0]) for x in rs if x["name"] == n]
        for stratum in ("loop", "rest"):
            pool = [(x, c) for x, c in mine if (c in Q.LOOP) == (stratum == "loop")]
            got = []
            for _ in range(4):
                left = [t for t in pool if t not in got]
                if not left: break
                got.append(rng.choices(left, weights=[x["lines"] for x, _ in left])[0])
            for x, c in got:
                w.writerow([i, n, stratum, c, x["lines"], f"{n}:{x['path']}", "", ""]); i += 1

def rates(path):
    s = list(csv.DictReader(open(path), delimiter="\t"))
    nl = [r for r in s if r["stratum"] == "loop"]; nr = [r for r in s if r["stratum"] == "rest"]
    fp = sum(r["judged"] != "loop" for r in nl); fn = sum(r["judged"] == "loop" for r in nr)
    return dict(fp=fp, nl=len(nl), fn=fn, nr=len(nr), p=fp / len(nl), q=fn / len(nr), pi=wilson(fp, len(nl)), qi=wilson(fn, len(nr)))

def readings(c, k):
    t = sum(c.values()); L = sum(c[x] for x in Q.LOOP); T = c["tool"]; B = sum(c[x] for x in ("perm", "skill", "core")); N = t - L
    return {"total": t, "loop": L, "tool": T, "border": B, "rules": L / t,
            "base": (L * (1 - k["p"]) + N * k["q"] + TOOL_MODEL_SIDE * T) / t,
            "least": (L * (1 - k["pi"][1]) + N * k["qi"][0]) / t,
            "most": (L * (1 - k["pi"][0]) + N * k["qi"][1] + T + B) / t}

def share(files, src):
    ks = rates(os.path.join(HERE, "q5_sample_specialized.tsv")); kc = rates(os.path.join(HERE, "q5_sample.tsv"))
    print("hand check (specialized): {fp}/{nl} loop-classified not loop (p {p:.3f}); {fn}/{nr} other loop (q {q:.3f})".format(**ks))
    print("hand check (coding):      {fp}/{nl} (p {p:.3f}); {fn}/{nr} (q {q:.3f})".format(**kc))
    res = {}
    for variant, longline in (("base", False), ("longline", True)):
        rs = [x for x in rows(files, src, longline) if not x["excluded"] and x["name"] in Q.SPECIALIZED]
        acc = {sc: collections.defaultdict(collections.Counter) for sc in ("product", "repo")}
        for x in rs:
            cat = Q.category(x["name"], x["path"])[0]
            acc["repo"][x["name"]][cat] += x["lines"]
            if Q.in_product(x["name"], x["path"]): acc["product"][x["name"]][cat] += x["lines"]
        res[variant] = (acc, {n: {sc: readings(acc[sc][n], ks) for sc in acc} for n in Q.SPECIALIZED},
                        {n: readings(acc["product"][n], kc) for n in Q.SPECIALIZED})
    acc, R0, RC = res["base"]; _, RL, _ = res["longline"]
    cols = ["set", "entry", "scope", "lines", "loop_lines_rules", "tool_lines", "borderline_lines", "share_rules", "share_base",
            "share_least", "share_most", "share_base_coding_rates", "share_base_longline_fix"]
    with open(os.path.join(HERE, "loop_share_specialized.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(cols)
        for n in sorted(Q.SPECIALIZED, key=lambda n: R0[n]["product"]["base"]):
            for sc in ("product", "repo"):
                r = R0[n][sc]
                w.writerow(["specialized", n, sc, r["total"], r["loop"], r["tool"], r["border"]] + [round(r[k], 4) for k in ("rules", "base", "least", "most")]
                           + ([round(RC[n]["base"], 4), round(RL[n]["product"]["base"], 4)] if sc == "product" else ["", ""]))
    with open(os.path.join(HERE, "loop_share_specialized_categories.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["set", "entry", "scope", "category", "group", "lines"])
        for n in Q.SPECIALIZED:
            for sc in ("product", "repo"):
                for cat, v in sorted(acc[sc][n].items()):
                    w.writerow(["specialized", n, sc, cat, "loop" if cat in Q.LOOP else "borderline" if cat in Q.BORDER else "other", v])
    for sc in ("product", "repo"):
        med = {k: statistics.median(R0[n][sc][k] for n in Q.SPECIALIZED) for k in ("rules", "base", "least", "most")}
        print(sc, "median", {k: round(100 * v, 1) for k, v in med.items()}, "| under 20 % (base):",
              sum(R0[n][sc]["base"] < THRESHOLD for n in Q.SPECIALIZED), "of", len(Q.SPECIALIZED))
    print("median base with the coding check's rates:", round(100 * statistics.median(RC[n]["base"] for n in RC), 1),
          "| with the long-line fix:", round(100 * statistics.median(RL[n]["product"]["base"] for n in RL), 1))
    for n in sorted(Q.SPECIALIZED, key=lambda n: R0[n]["product"]["base"]):
        r = R0[n]["product"]
        print(f"{n:20s} {r['total']:8d} rules {100*r['rules']:5.1f} base {100*r['base']:5.1f} [{100*r['least']:5.1f}, {100*r['most']:5.1f}]"
              f"  repo {100*R0[n]['repo']['base']:5.1f}  coding-rates {100*RC[n]['base']:5.1f}  longline {100*RL[n]['product']['base']:5.1f}")

if __name__ == "__main__":
    files, src, what = sys.argv[1:4]
    draw(files, src, os.path.join(HERE, "q5_sample_specialized.tsv")) if what == "draw" else share(files, src)
