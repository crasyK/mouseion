"""Cluster the entries by the primitives they use (study Q1). Run from the mouseion root:
python3 tools/atlas/cluster.py -> tools/atlas/primitives_clusters.csv, and the merge order on stdout.
Binary features (used / not used) from primitives.csv, leaving out what every or nearly every entry has
(columns used by 32 or more entries) and plain counts; Jaccard distance; average linkage; cut at 0.6."""
import csv,itertools
rows=list(csv.DictReader(open('tools/atlas/primitives.csv')))
skip={'entry','files','handlers','hooks','tools','texts_n','run_binding','includes'}
cols=[c for c in rows[0] if c not in skip and 1<=sum(r[c] not in('0','') for r in rows)<=31]
X={r['entry']:{c for c in cols if r[c] not in('0','')} for r in rows}
def d(a,b):
    u=a|b; return 1-len(a&b)/len(u) if u else 0
cl={(e,):X[e] for e in X}; members={(e,):[e] for e in X}
dist=lambda A,B: sum(d(X[a],X[b]) for a in A for b in B)/(len(A)*len(B))
CUT=0.6; merges=[]
groups=[(e,) for e in X]
while len(groups)>1:
    (i,j),best=min((((i,j),dist(groups[i],groups[j])) for i,j in itertools.combinations(range(len(groups)),2)),key=lambda x:x[1])
    merges.append((round(best,3),groups[i],groups[j]))
    if best>CUT: break
    g=groups[i]+groups[j]; groups=[x for k,x in enumerate(groups) if k not in(i,j)]+[g]
for m in merges: print(m[0],' + '.join(sorted(m[1])),'|',' + '.join(sorted(m[2])))
w=csv.writer(open('tools/atlas/primitives_clusters.csv','w')); w.writerow(['cluster','entry','features'])
groups.sort(key=lambda g:-len(g))
for k,g in enumerate(groups,1):
    for e in sorted(g): w.writerow([k,e,' '.join(sorted(X[e]))])
print('features',len(cols),cols)
for k,g in enumerate(groups,1):
    common=set.intersection(*[X[e] for e in g]); print(k,len(g),sorted(g),'| shared:',sorted(common))
