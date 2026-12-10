"""Q5 of the cross-harness study: loop share of each open-source original's code (docs/study/q4-q5.md).

    python3 -I tools/atlas/q5_count.py research/study-sources /tmp/files.tsv
    python3 -I tools/atlas/q5_share.py /tmp/files.tsv tools/atlas/q5_sample.tsv tools/atlas/loop_share.csv

Reads the per-file counts (q5_count.py), classifies each file (q5_rules.py) and applies the hand check
(q5_sample.tsv: 208 files drawn line-weighted, 4 from the loop-classified and 4 from the other files of each original,
each judged by reading it). Readings per original, all as a share of the counted lines:

- rules:   loop-classified lines as the rules give them;
- base:    corrected by the hand check (loop lines x (1 - p) + other lines x q, p and q pooled over all originals),
           plus TOOL_MODEL_SIDE of the tool files (their schemas, descriptions, argument handling, result formatting);
- least:   p at the top and q at the bottom of their 95 % Wilson intervals, no tool-file lines, no borderline;
- most:    p at the bottom and q at the top of their intervals, all tool-file lines and all borderline lines
           (permission policy, bundled skills, shared message types) counted as loop.
"""
import csv
import collections
import math
import statistics
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import q5_rules as R  # noqa: E402

MERGE = {"code-puppy-plugins": "code-puppy"}
TOOL_MODEL_SIDE = 0.2  # judged: keyword lines alone are 12 % of tool-file lines (q4-q5.md §2.4); strings add more
THRESHOLD = 0.20       # the user's (decision 30): a median under 20 % supports the hypothesis


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def main(files, sample, out):
    s = list(csv.DictReader(open(sample), delimiter="\t"))
    nl = [r for r in s if r["stratum"] == "loop"]
    nr = [r for r in s if r["stratum"] == "rest"]
    fp = sum(r["judged"] != "loop" for r in nl)
    fn = sum(r["judged"] == "loop" for r in nr)
    p, q = fp / len(nl), fn / len(nr)
    p_lo, p_hi = wilson(fp, len(nl))
    q_lo, q_hi = wilson(fn, len(nr))
    print(f"hand check: {fp}/{len(nl)} loop-classified lines not loop (p {p:.3f}, 95% {p_lo:.3f}-{p_hi:.3f}); "
          f"{fn}/{len(nr)} other lines loop (q {q:.3f}, 95% {q_lo:.3f}-{q_hi:.3f})")

    rows = [x for x in csv.DictReader(open(files), delimiter="\t") if not x["excluded"]]
    acc = {sc: collections.defaultdict(collections.Counter) for sc in ("product", "repo")}
    for x in rows:
        cat = R.category(x["name"], x["path"])[0]
        n = MERGE.get(x["name"], x["name"])
        acc["repo"][n][cat] += int(x["lines"])
        if R.in_product(x["name"], x["path"]):
            acc["product"][n][cat] += int(x["lines"])

    def readings(c):
        t = sum(c.values())
        L = sum(c[k] for k in R.LOOP)
        T = c["tool"]
        B = sum(c[k] for k in ("perm", "skill", "core"))
        N = t - L
        return {
            "total": t, "loop": L, "tool": T, "border": B,
            "rules": L / t,
            "base": (L * (1 - p) + N * q + TOOL_MODEL_SIDE * T) / t,
            "least": (L * (1 - p_hi) + N * q_lo) / t,
            "most": (L * (1 - p_lo) + N * q_hi + T + B) / t,
        }

    res = {n: {sc: readings(acc[sc][n]) for sc in acc} for n in acc["product"]}
    cols = ["entry", "scope", "lines", "loop_lines_rules", "tool_lines", "borderline_lines",
            "share_rules", "share_base", "share_least", "share_most"]
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for n in sorted(res, key=lambda n: res[n]["product"]["base"]):
            for sc in ("product", "repo"):
                r = res[n][sc]
                w.writerow([n, sc, r["total"], r["loop"], r["tool"], r["border"]] +
                           [round(r[k], 4) for k in ("rules", "base", "least", "most")])
    with open(out.replace(".csv", "_categories.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["entry", "scope", "category", "group", "lines"])
        for n in sorted(acc["product"]):
            for sc in ("product", "repo"):
                for cat, v in sorted(acc[sc][n].items()):
                    grp = "loop" if cat in R.LOOP else "borderline" if cat in R.BORDER else "other"
                    w.writerow([n, sc, cat, grp, v])
    for sc in ("product", "repo"):
        med = {k: statistics.median(res[n][sc][k] for n in res) for k in ("rules", "base", "least", "most")}
        print(sc, "median", {k: round(100 * v, 1) for k, v in med.items()},
              "| originals under 20 % (base):", sum(res[n][sc]["base"] < THRESHOLD for n in res), "of", len(res))
    for n in sorted(res, key=lambda n: res[n]["product"]["base"]):
        r = res[n]["product"]
        print(f"{n:15s} {r['total']:8d} rules {100*r['rules']:5.1f} base {100*r['base']:5.1f} "
              f"[{100*r['least']:5.1f}, {100*r['most']:5.1f}]  repo base {100*res[n]['repo']['base']:5.1f}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
