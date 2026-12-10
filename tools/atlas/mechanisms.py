"""Study Q2: merge the two per-entry mechanism extractions into tools/atlas/mechanisms.csv and count.
Inputs: the extraction CSVs (entry,family,mechanism,status,evidence,note), written against the vocabulary in
docs/study/q2-vocabulary.md. Harmonisation (applied here, listed in docs/study/q1-q3.md):
NEW- ids renamed to their family prefix; the two halves' synonyms merged; end and repeat rules split by effect.
usage: python3 tools/atlas/mechanisms.py tools/atlas/mechanisms/raw-a.csv tools/atlas/mechanisms/raw-b.csv"""
# The private collection's entries are left out of this public copy; the full-set version is private/tools/atlas/mechanisms.py.full-set.
import csv,sys,collections,statistics as st
PFX={'compaction-trigger':'CT','compaction-cut':'CC','compaction-method':'CM','reminder':'RM','repeat-guard':'RG',
     'end-rule':'ER','reply-retry':'RR','transport-retry':'TR','side-request':'SR','tool-output':'TO','arguments':'AR',
     'prompt-assembly':'PA','other':'OT'}
SYN={'NEW-side-request-fetch-extract':'SR-fetch-summary','NEW-side-request-fetch-summary':'SR-fetch-summary',
     'NEW-reminder-nested-instructions':'RM-scoped-instructions','NEW-reminder-scoped-rules':'RM-scoped-instructions',
     'NEW-end-rule-malformed-call':'ER-format-error-streak','NEW-end-rule-length-cutoff':'ER-length-cutoff',
     'NEW-repeat-guard-text-repetition-nudge':'RG-text-repeat-nudge','NEW-repeat-guard-text-repetition-resend':'RG-text-repeat-resend'}
CUTOFF_ENDS={'mistral-vibe'}             # ER-format-error-streak rows that count cut-off replies
TEXT_LOOP={'mimo-code':'RG-text-repeat-nudge','omp':'RG-text-repeat-nudge','qwen-code':'RG-text-repeat-end'}
rows=[]
for f in sys.argv[1:]: rows+=list(csv.DictReader(open(f)))
out=[]
for r in rows:
    m,fam,e=r['mechanism'],r['family'],r['entry']
    if m in SYN: m=SYN[m]
    elif m=='ER-format-error-streak' and e in CUTOFF_ENDS: m='ER-length-cutoff'
    elif m=='NEW-repeat-guard-text-loop': m=TEXT_LOOP[e]
    elif m=='RG-failed-streak':
        n=r['note'].lower(); m='RG-failed-streak-nudge' if ('nudge' in n or 'stuck message' in n) and 'end' not in n.split(';')[-1] else 'RG-failed-streak-end'
    elif m.startswith('NEW-'):
        m=PFX[fam]+'-'+m[len('NEW-'+fam)+1:]
    out.append(dict(entry=e,family=fam,mechanism=m,status=r['status'],evidence=r['evidence'],note=r['note']))
# one row per (entry, mechanism): keep 'exercised' over 'documented'
best={}
for r in out:
    k=(r['entry'],r['mechanism'])
    if k not in best or (best[k]['status']=='documented' and r['status']=='exercised'): best[k]=r
out=sorted(best.values(),key=lambda r:(r['family'],r['mechanism'],r['entry']))
w=csv.DictWriter(open('tools/atlas/mechanisms.csv','w',newline=''),fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
def summary(rs,label):
    c=collections.defaultdict(set); fam={}
    for r in rs: c[r['mechanism']].add(r['entry']); fam[r['mechanism']]=r['family']
    n=len(c); k3=sum(len(v)>=3 for v in c.values()); k1=sum(len(v)==1 for v in c.values())
    print(f"{label}: {n} mechanisms, >=3 harnesses {k3} ({100*k3/n:.1f} %), 2: {sum(len(v)==2 for v in c.values())}, unique {k1} ({100*k1/n:.1f} %); median harnesses per mechanism {st.median(len(v) for v in c.values())}")
    return c,fam
c,fam=summary(out,'all')
summary([r for r in out if r['status']=='exercised'],'exercised only')
summary([r for r in out if r['family']!='other'],'without family other')
w=csv.writer(open('tools/atlas/mechanisms_counts.csv','w',newline='')); w.writerow(['family','mechanism','harnesses','entries'])
for m in sorted(c,key=lambda m:(fam[m],-len(c[m]),m)): w.writerow([fam[m],m,len(c[m]),' '.join(sorted(c[m]))])
print('per family:')
for f in PFX:
    ms=[m for m in c if fam[m]==f]; print(f"  {f}: {len(ms)} mechanisms, >=3: {sum(len(c[m])>=3 for m in ms)}, unique: {sum(len(c[m])==1 for m in ms)}")
pe=collections.Counter(r['entry'] for r in out); print('per entry median',st.median(pe.values()),min(pe.values()),max(pe.values()))
ue=collections.Counter(next(iter(c[m])) for m in c if len(c[m])==1); print('unique per entry',sorted(ue.items(),key=lambda x:-x[1]))
# share of an entry's mechanisms that are common (>=3)
sh=[sum(len(c[r['mechanism']])>=3 for r in out if r['entry']==e)/pe[e] for e in pe]; print('share of an entry\'s mechanisms that are common: median',round(st.median(sh),3))
