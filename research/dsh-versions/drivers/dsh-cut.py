# usage: dsh-cut.py <session.jsonl> <k> <out.jsonl> : keep lines through the end of step k-1 (k>=2)
import json,sys
src,k,out=sys.argv[1],int(sys.argv[2]),sys.argv[3]
L=open(src).read().splitlines()
n=0;keep=[]
for l in L:
    keep.append(l)
    d=json.loads(l)
    if d['type']=='step/end':
        n+=1
        if n==k-1: break
open(out,'w').write('\n'.join(keep)+'\n')
print(len(keep),'lines; last',json.loads(keep[-1])['type'])
