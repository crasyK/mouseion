"""Split every entry runner into blocks (anatomy method). usage: blocks.py ROOT OUT.json
ROOT holds harnesses/<entry>/<version>/. Same file scope as tools/atlas/sizes.py."""
import ast,glob,json,os,re,subprocess,sys,hashlib
ROOT,OUT=sys.argv[1],sys.argv[2]
HERE=os.path.dirname(os.path.abspath(__file__))
def py_blocks(src):
    t=ast.parse(src); L=src.split('\n'); out=[]
    def start(n):
        s=n.lineno
        if getattr(n,'decorator_list',None): s=min(d.lineno for d in n.decorator_list)
        while s>1 and L[s-2].strip().startswith('#'): s-=1
        return s
    def ne(a,b): return sum(1 for i in range(a-1,b) if L[i].strip())
    def emit(n,prefix,depth):
        s,e=start(n),n.end_lineno
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)): name=n.name
        elif isinstance(n,(ast.Assign,ast.AnnAssign)):
            tg=n.targets[0] if isinstance(n,ast.Assign) else n.target; name='='+(ast.unparse(tg)[:30])
        elif isinstance(n,(ast.Import,ast.ImportFrom)): name='import'
        elif isinstance(n,ast.If) and 'main' in ast.unparse(n.test): name='__main__'
        else: name=type(n).__name__+':'+ast.unparse(n)[:25].replace('\n',' ')
        name=prefix+name; ln=ne(s,e)
        if isinstance(n,ast.ClassDef) and ln>40 and depth<2 and n.body:
            out.append((name,s,start(n.body[0])-1)); [emit(m,name+'.',depth+1) for m in n.body]; return
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and ln>80 and depth<3 and n.body:
            out.append((name,s,start(n.body[0])-1)); [emit(m,name+'.',depth+1) for m in n.body]; return
        out.append((name,s,e))
    for n in t.body: emit(n,'',0)
    return out
def ts_blocks(path):
    j=json.loads(subprocess.check_output(['node',os.path.join(HERE,'tsblocks.js'),path]))
    return [(b['name'],b['start'],b['end']) for b in j]
ITEM=re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?(?:fn|struct|enum|impl|trait|mod|const|static|type|use|macro_rules!)\b\s*(?:<[^{]*?>\s*)?([A-Za-z_][\w:]*)?')
def rs_blocks(src):
    L=src.split('\n'); out=[]
    def scan(a,b,prefix,depth):
        # blocks of items in lines a..b (0-based inclusive), brace scanner
        i=a
        while i<=b:
            if not L[i].strip(): i+=1; continue
            s=i
            while i<=b and (L[i].strip().startswith('//') or L[i].strip().startswith('#[') or L[i].strip().startswith('#!')): i+=1
            if i>b: out.append((prefix+'comment',s+1,b+1)); break
            m=ITEM.match(L[i]); kw=re.findall(r'\b(fn|struct|enum|impl|trait|mod|const|static|type|use)\b',L[i][:60])
            name=(kw[0] if kw else 'stmt')+' '+((m.group(1) or '') if m else L[i].strip()[:25])
            # find end: balance braces/parens until depth 0 and line ends with } or ;
            d=0; j=i; started=False
            while j<=b:
                line=re.sub(r'"(?:\\.|[^"\\])*"','""',L[j]); line=re.sub(r"'(?:\\.|[^'\\])'","''",line); line=line.split('//')[0]
                for ch in line:
                    if ch in '{([': d+=1; started=True
                    elif ch in '})]': d-=1
                if d<=0 and (started or line.rstrip().endswith(';') or line.rstrip().endswith(',')) and (line.rstrip().endswith('}') or line.rstrip().endswith(';') or line.rstrip().endswith(',') or line.rstrip().endswith(')')):
                    break
                j+=1
            j=min(j,b); ln=sum(1 for k in range(s,j+1) if L[k].strip())
            name=prefix+name.strip()
            body_open=None
            if depth<2 and ((kw and kw[0] in('impl','mod','trait') and ln>40) or (kw and kw[0]=='fn' and ln>80)):
                for k in range(i,j+1):
                    if '{' in L[k].split('//')[0]: body_open=k; break
            if body_open is not None and body_open<j:
                out.append((name,s+1,body_open+1)); scan(body_open+1,j-1,name+'.',depth+1); out.append((name+'}',j+1,j+1))
            else: out.append((name,s+1,j+1))
            i=j+1
    scan(0,len(L)-1,'',0); return out
res=[]
for d in sorted(glob.glob(os.path.join(ROOT,'harnesses/*/*/'))):
    entry=d.rstrip('/').split('/')[-2]
    rs=glob.glob(d+'src/*.rs'); ts=[f for f in glob.glob(d+'*.ts') if not f.endswith('.d.ts')]; py=glob.glob(d+'*.py')
    files=rs or ts or py
    for f in sorted(files):
        src=open(f,errors='ignore').read(); L=src.split('\n')
        bl=rs_blocks(src) if f.endswith('.rs') else ts_blocks(f) if f.endswith('.ts') else py_blocks(src)
        owner=[None]*(len(L)+2)
        for k,(n,s,e) in enumerate(bl):
            for x in range(max(1,s),min(len(L),e)+1):
                if owner[x] is None: owner[x]=k
        lines={}
        for x in range(1,len(L)+1):
            if L[x-1].strip():
                k=owner[x] if owner[x] is not None else -1
                lines.setdefault(k,[]).append(L[x-1].strip())
        rel=os.path.relpath(f,d)
        for k,txt in lines.items():
            n=bl[k][0] if k>=0 else '(tail)'
            res.append(dict(entry=entry,file=rel,name=n,start=bl[k][1] if k>=0 else 0,lines=len(txt),
                hash=hashlib.sha1('\n'.join(txt).encode()).hexdigest()[:12],head='\n'.join(txt[:4])[:300]))
json.dump(res,open(OUT,'w'))
import collections; c=collections.Counter(); [c.__setitem__(r['entry'],c[r['entry']]+r['lines']) for r in res]
print(len(res),sum(c.values()))
