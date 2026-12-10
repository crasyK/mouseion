"""Study Q2 addendum: the coding inventory (mechanisms.csv, 34 entries) plus the specialized entries' extraction
(mechanisms/raw-c.csv, 19 entries), harmonised as mechanisms.py does; counts by set. Leaves the coding outputs alone.
usage: python3 tools/atlas/mechanisms_all.py   (from the mouseion root)
writes tools/atlas/mechanisms_all.csv (with a set column) and tools/atlas/mechanisms_counts_all.csv"""
import csv,collections,statistics as st
PFX={'compaction-trigger':'CT','compaction-cut':'CC','compaction-method':'CM','reminder':'RM','repeat-guard':'RG',
     'end-rule':'ER','reply-retry':'RR','transport-retry':'TR','side-request':'SR','tool-output':'TO','arguments':'AR',
     'prompt-assembly':'PA','other':'OT'}
A='tools/atlas/'
rows=[dict(set='coding',**r) for r in csv.DictReader(open(A+'mechanisms.csv'))]
for r in csv.DictReader(open(A+'mechanisms/raw-c.csv')):
    m=r['mechanism']
    if m.startswith('NEW-'): m=PFX[r['family']]+'-'+m[len('NEW-'+r['family'])+1:]
    rows.append(dict(set='specialized',entry=r['entry'],family=r['family'],mechanism=m,status=r['status'],evidence=r['evidence'],note=r['note']))
best={}
for r in rows:
    k=(r['entry'],r['mechanism'])
    if k not in best or (best[k]['status']=='documented' and r['status']=='exercised'): best[k]=r
rows=sorted(best.values(),key=lambda r:(r['family'],r['mechanism'],r['set'],r['entry']))
w=csv.DictWriter(open(A+'mechanisms_all.csv','w',newline=''),fieldnames=['set','entry','family','mechanism','status','evidence','note']); w.writeheader(); w.writerows(rows)
def summary(rs,label):
    c=collections.defaultdict(set)
    for r in rs: c[r['mechanism']].add(r['entry'])
    n=len(c); k3=sum(len(v)>=3 for v in c.values()); k1=sum(len(v)==1 for v in c.values())
    pe=collections.Counter(r['entry'] for r in rs)
    sh=[sum(len(c[r['mechanism']])>=3 for r in rs if r['entry']==e)/pe[e] for e in pe]
    print(f"{label}: {len(pe)} entries, {n} mechanisms, >=3 harnesses {k3} ({100*k3/n:.1f} %), unique {k1} ({100*k1/n:.1f} %); "
          f"per entry median {st.median(pe.values())}; common share of an entry's mechanisms median {100*st.median(sh):.1f} %")
    return c
spec=[r for r in rows if r['set']=='specialized']; cod=[r for r in rows if r['set']=='coding']
cc=summary(cod,'coding'); cs=summary(spec,'specialized (within the set)'); ca=summary(rows,'all')
summary([r for r in rows if r['status']=='exercised'],'all, exercised only')
summary([r for r in rows if r['family']!='other'],'all, without family other')
# specialized entries' mechanisms judged against the whole pool
pe=collections.Counter(r['entry'] for r in spec)
sh=[sum(len(ca[r['mechanism']])>=3 for r in spec if r['entry']==e)/pe[e] for e in pe]
print(f"specialized entries against all {len({r['entry'] for r in rows})}: common share median {100*st.median(sh):.1f} %")
new=[m for m in cs if m not in cc]; print(f"mechanisms the specialized set adds: {len(new)}; of them in >=3 specialized entries: {sum(len(cs[m])>=3 for m in new)}")
print('  ',sorted(new,key=lambda m:-len(cs[m])))
fam={r['mechanism']:r['family'] for r in rows}
w=csv.writer(open(A+'mechanisms_counts_all.csv','w',newline=''))
w.writerow(['family','mechanism','harnesses_coding','harnesses_specialized','harnesses_all','entries'])
for m in sorted(ca,key=lambda m:(fam[m],-len(ca[m]),m)):
    w.writerow([fam[m],m,len(cc.get(m,())),len(cs.get(m,())),len(ca[m]),' '.join(sorted(ca[m]))])
