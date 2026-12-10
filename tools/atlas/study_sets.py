"""Cross-harness study addendum: each question's figure for the coding set (34 entries, 26 open-source originals),
the specialized set (19 entries, 19 originals) and all (53, 45). Reads only tools/atlas/*.csv.
usage (from the mouseion root): python3 tools/atlas/study_sets.py"""
import csv, collections, os, statistics as st
A = 'tools/atlas/'
def rows(f): return list(csv.DictReader(open(A + f)))
def med(xs): return st.median(xs) if xs else float('nan')
def pct(x): return f"{100*x:.1f} %"
S = ('coding', 'specialized', 'all')
def pick(rs, s, key='set'): return rs if s == 'all' else [r for r in rs if r[key] == s]

print('Q1 own code: share_b = own behaviour / (Fausth file + own behaviour)')
q1 = rows('q1_shares_all.csv')
for s in S:
    x = [float(r['share_b']) for r in pick(q1, s)]
    print(f"  {s}: n {len(x)}, median {pct(med(x))}, range {pct(min(x))}–{pct(max(x))}")

print('Q5 loop share of the original (product scope, base reading); bar: median under 20 % supports')
cod = [dict(set='coding', **r) for r in rows('loop_share.csv') if r['scope'] == 'product']
spe = [r for r in rows('loop_share_specialized.csv') if r['scope'] == 'product']
q5 = cod + spe
for s in S:
    p = pick(q5, s); x = [float(r['share_base']) for r in p]
    rd = {k: pct(med([float(r[k]) for r in p])) for k in ('share_rules', 'share_least', 'share_most')}
    print(f"  {s}: n {len(x)}, median {pct(med(x))}, under 20 %: {sum(v < .2 for v in x)}; rules {rd['share_rules']}, least {rd['share_least']}, most {rd['share_most']}")
cr = [dict(set='coding', **r) for r in rows('loop_share.csv') if r['scope'] == 'repo'] + [r for r in rows('loop_share_specialized.csv') if r['scope'] == 'repo']
for s in S:
    x = [float(r['share_base']) for r in pick(cr, s)]
    print(f"  repository scope {s}: median {pct(med(x))}, under 20 %: {sum(v < .2 for v in x)} of {len(x)}")
G = {'ui':'ui','ide':'integrations','connector':'integrations','cloud':'integrations','server':'integrations','auth':'integrations',
     'config':'config','pack':'config','telemetry':'config','util':'util','tool':'tools','sandbox':'tools',
     'prompt':'loop','tooldef':'loop','agent':'loop','context':'loop','provider':'loop','side':'loop',
     'storage':'storage','skill':'skill','perm':'perm','core':'core','other':'util'}
cats = [dict(set='coding', **r) for r in rows('loop_share_categories.csv')] + rows('loop_share_specialized_categories.csv')
cats = [r for r in cats if r['scope'] == 'product']
print('  where the rest goes (median share per group, rules):')
for s in S:
    tot = collections.Counter(); grp = collections.defaultdict(collections.Counter)
    for r in pick(cats, s):
        tot[r['entry']] += int(r['lines']); grp[r['entry']][G.get(r['category'], 'util')] += int(r['lines'])
    gs = ['ui', 'integrations', 'loop', 'config', 'util', 'tools', 'storage', 'skill', 'perm', 'core']
    print(f"    {s}: " + ', '.join(f"{g} {pct(med([grp[e][g]/tot[e] for e in tot]))}" for g in gs))

print('Q2 mechanisms in >= 3 harnesses; bar: over 50 % for "few distinct ideas"')
m = rows('mechanisms_all.csv')
def q2(rs):
    c = collections.defaultdict(set)
    for r in rs: c[r['mechanism']].add(r['entry'])
    n = len(c); pe = collections.Counter(r['entry'] for r in rs)
    sh = [sum(len(c[r['mechanism']]) >= 3 for r in rs if r['entry'] == e) / pe[e] for e in pe]
    return n, sum(len(v) >= 3 for v in c.values()), sum(len(v) == 1 for v in c.values()), med(list(pe.values())), med(sh)
for s in S:
    n, k3, k1, pe, sh = q2(pick(m, s))
    print(f"  {s}: {n} mechanisms, >=3 {k3} ({pct(k3/n)}), unique {k1} ({pct(k1/n)}), per entry {pe}, an entry's common share median {pct(sh)}")

print('Q3 prompts and tools')
pr = rows('q3_pairs_all.csv')
for a, b in (('coding', 'coding'), ('specialized', 'specialized'), ('coding', 'specialized')):
    p = [r for r in pr if {r['set_a'], r['set_b']} == {a, b} and (a != b or r['set_a'] == r['set_b'] == a)]
    j = [float(r['prompt_jaccard_pct']) for r in p]; t = [float(r['tool_name_jaccard_pct']) for r in p]
    print(f"  pairs {a}-{b}: n {len(p)}, prompt Jaccard median {med(j):.1f} % (max {max(j):.1f}), pairs with any overlap {sum(v > 0 for v in j)}, tool-name Jaccard median {med(t):.1f} %")
j = [float(r['prompt_jaccard_pct']) for r in pr]; print(f"  pairs all: n {len(pr)}, prompt Jaccard median {med(j):.1f} %, tool-name Jaccard median {med([float(r['tool_name_jaccard_pct']) for r in pr]):.1f} %")
en = rows('q3_entries_all.csv')
for s in S:
    p = pick(en, s); c = collections.Counter(k for r in p for k in r['capabilities'].split(';') if k)
    with_tools = sum(int(r['tools']) > 0 for r in p)
    print(f"  {s}: n {len(p)}, offer tools {with_tools}; found-in-any-other median {med([float(r['found_in_any_other_pct']) for r in p]):.1f} %; capabilities " +
          ', '.join(f"{k} {v}" for k, v in c.most_common(12)))

if os.path.exists(A + 'release_churn_summary_all.csv'):
    print('Q4 churn over the 12 months to the entry version (monthly points)')
    # code-puppy-plugins is part of code-puppy's entry (Q4's 26 harnesses, 221 intervals): left out of the counts, as there
    q4 = [r for r in rows('release_churn_summary_all.csv') if r['entry'] != 'code-puppy-plugins']
    for s, minint in [(s, 1) for s in S] + [(s, 3) for s in ('specialized', 'all')]:
        p = [r for r in pick(q4, s) if r['intervals'] and int(r['intervals']) >= minint]
        if minint > 1: s = f"{s} (entries with >= {minint} intervals)"
        n = sum(int(r['intervals']) for r in p)
        f = lambda k: sum(int(r[k]) for r in p)
        mf = [float(r['model_facing_share']) for r in p if r['model_facing_share']]
        pr_rel = [float(r['prompt_total_rel_now']) for r in p if r['prompt_total_rel_now']]
        lo_rel = [float(r['loop_total_rel_now']) for r in p if r['loop_total_rel_now']]
        print(f"  {s}: {len(p)} entries, {n} intervals; prompt changed {f('intervals_prompt_changed')} ({pct(f('intervals_prompt_changed')/n)}), "
              f"tool schema {f('intervals_toolschema_changed')} ({pct(f('intervals_toolschema_changed')/n)}), loop {f('intervals_loop_changed')} ({pct(f('intervals_loop_changed')/n)}); "
              f"model-facing share of churn median {pct(med(mf))}; prompt churn / prompt now median {med(pr_rel):.2f}; loop churn / loop now {med(lo_rel):.2f}")
