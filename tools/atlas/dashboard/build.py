"""The atlas page's study datasets (q5_loop_share, q5_code_groups, q1_own_code, q2_mechanisms, q4_release_churn) from the
study files, with display names and a `set` column (coding, specialized). Run from tools/atlas/: python3 dashboard/build.py
Coding rows as before (2026-12-09); specialized rows (2026-12-10, docs/study/specialized.md) from the addendum's files.
Proprietary originals have no Q4/Q5 rows; Skyvern, R&D-Agent and DB-GPT have no Q4 rows (sources without history)."""
import csv, statistics as st, collections, sys
import os
OUT=os.path.dirname(os.path.abspath(__file__))+'/'  # run from tools/atlas/
H=list(csv.DictReader(open('harnesses.csv')))
name={h['harness'].lower().replace(' ','-'):h['harness'] for h in H}
name.update({'rd-agent':'R&D-Agent','dbgpt':'DB-GPT','dr-tulu2':'DR Tulu 2'})  # slugs that aren't the display name lowered
assert all(v in {h['harness'] for h in H} for v in name.values())
# research agents (the Q4/Q5 charts' second colour): the coding set's four; in the specialized set the lab and research
# projects (docs/study/specialized.md: "research and lab code")
RESEARCH={'mini-swe-agent','swe-agent','trae-agent','aider','aide','agentlab','open-deep-research','storm','dr-tulu2','rd-agent'}
def kind(e): return 'research agent' if e in RESEARCH else 'product'
def w(fn,rows,cols):
    with open(OUT+fn,'w',newline='') as f:
        x=csv.DictWriter(f,cols); x.writeheader(); [x.writerow({c:r[c] for c in cols}) for r in rows]
def both(coding,specialized):
    """rows of a coding file (no set column) and of its specialized twin (with one)"""
    return [dict(set='coding',**r) for r in csv.DictReader(open(coding))]+list(csv.DictReader(open(specialized)))
def meds(rows,f):
    for s in ('coding','specialized',None):
        x=[f(r) for r in rows if s is None or r['set']==s]
        print(f"  {s or 'all'}: n {len(x)}, median {st.median(x):.4f}")
# Q5 share
G={'ui':'ui','ide':'integrations','connector':'integrations','cloud':'integrations','server':'integrations','auth':'integrations',
 'config':'config','pack':'config','telemetry':'config','util':'util','tool':'tools','sandbox':'tools',
 'prompt':'loop','tooldef':'loop','agent':'loop','context':'loop','provider':'loop','side':'loop',
 'storage':'storage','skill':'borderline','perm':'borderline','core':'borderline','other':'util'}
rows=[]
for r in both('loop_share.csv','loop_share_specialized.csv'):
    if r['scope']!='product': continue
    rows.append(dict(set=r['set'],harness=name[r['entry']],kind=kind(r['entry']),lines=r['lines'],
      share_rules=r['share_rules'],share_base=r['share_base'],share_least=r['share_least'],share_most=r['share_most']))
w('q5_loop_share.csv',rows,list(rows[0]))
print('q5 base'); meds(rows,lambda r: float(r['share_base']))
agg=collections.defaultdict(lambda: collections.Counter()); sets={}
for r in both('loop_share_categories.csv','loop_share_specialized_categories.csv'):
    if r['scope']!='product': continue
    agg[r['entry']][G[r['category']]]+=int(r['lines']); sets[r['entry']]=r['set']
rows2=[]
for e,c in agg.items():
    for g,v in c.items(): rows2.append(dict(set=sets[e],harness=name[e],group=g,lines=v))
w('q5_code_groups.csv',rows2,['set','harness','group','lines'])
for g in ['ui','integrations','loop','config','util','tools','storage','borderline']:
    print(g, *(round(100*st.median(c[g]/sum(c.values()) for e,c in agg.items() if s in (None,sets[e])),1) for s in ('coding','specialized',None)))
# Q1
an=collections.defaultdict(collections.Counter)
for f in ('anatomy-0.7.5.csv','anatomy-specialized.csv'):
    for r in csv.DictReader(open(f)):
        if r['kind']=='harness' and r['destination']=='entry':
            an[r['entry']]['ws' if r['category'] in ('wire','stream') else 'pol']+=int(r['lines'])
rows3=[]
for r in both('q1_shares.csv','q1_shares_specialized.csv'):
    a=an[r['entry']]; assert a['ws']+a['pol']==int(r['own_behaviour_b']),r['entry']
    rows3.append(dict(set=r['set'],harness=r['entry'],fausth_lines=r['fausth_lines'],fausth_structure_lines=r['fausth_structure_lines'],own_wire_stream=a['ws'],own_policy=a['pol'],spec_bound=r['harness_spec'],library_bound=r['harness_library'],mechanics=r['mechanics_c']))
assert all(r['harness'] in {h['harness'] for h in H} for r in rows3)
w('q1_own_code.csv',rows3,list(rows3[0]))
print('q1 own share'); meds(rows3,lambda r: (r['own_wire_stream']+r['own_policy'])/(int(r['fausth_lines'])+r['own_wire_stream']+r['own_policy']))
# Q2
rows4=[dict(set=r['set'],harness=name[r['entry']],family=r['family'],mechanism=r['mechanism'],status=r['status']) for r in csv.DictReader(open('mechanisms_all.csv'))]
w('q2_mechanisms.csv',rows4,list(rows4[0]))
for s in ('coding','specialized',None):
    cnt=collections.defaultdict(set)
    for r in rows4:
        if s is None or r['set']==s: cnt[r['mechanism']].add(r['harness'])
    print('mech',s or 'all',len(cnt), round(sum(len(v)>=3 for v in cnt.values())/len(cnt),3))
# Q4
rows5=[]
for r in both('release_churn.csv','release_churn_specialized.csv'):
    if r['entry'] not in name: print('skip',r['entry']); continue
    rows5.append(dict(set=r['set'],harness=name[r['entry']],kind=kind(r['entry']),from_ref=r['from_ref'],to_ref=r['to_ref'],to_date=r['to_date'],months=r['months'],
      prompt=r['prompt_lines_changed'],tool_schema=r['toolschema_lines_changed'],loop=r['loop_lines_changed'],all_code=r['total_lines_changed'],
      prompt_now=r['prompt_lines_now'],loop_now=r['loop_lines_now'],all_now=r['total_lines_now']))
w('q4_release_churn.csv',rows5,list(rows5[0]))
print('q4',len(rows5), len({r['harness'] for r in rows5}), collections.Counter(r['set'] for r in rows5))
