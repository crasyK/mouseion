"""Lines per entry: Fausth file(s), entry-specific runner, shared library modules it imports (non-empty lines).
Run from the mouseion root: python3 tools/atlas/sizes.py > tools/atlas/sizes.csv"""
import glob,os,re,csv,sys
def loc(p):
    try: return sum(1 for l in open(p,errors='ignore') if l.strip())
    except Exception: return 0
LIB={'py':'lib/py/mouseion_lib/{}.py','ts':'lib/ts/src/{}.ts','rs':'lib/rs/src/{}.rs'}
w=csv.writer(sys.stdout); w.writerow(['entry','language','fausth_lines','runner_lines','library_lines','library_modules'])
for d in sorted(glob.glob('harnesses/*/*/')):
    yl=sum(loc(f) for f in glob.glob(d+'*.yaml')+glob.glob(d+'*.yml'))
    rs=glob.glob(d+'src/*.rs'); ts=[f for f in glob.glob(d+'*.ts') if not f.endswith('.d.ts')]; py=glob.glob(d+'*.py')
    lang='rs' if rs else 'ts' if ts else 'py'
    files={'rs':rs,'ts':ts,'py':py}[lang]
    src=''.join(open(f,errors='ignore').read() for f in files)
    mods=set()
    if lang=='py':
        for m in re.findall(r'mouseion_lib\.([a-z_]+)',src): mods.add(m)
        for g in re.findall(r'from mouseion_lib import ([a-z_, ]+(?: as [a-z_]+)?(?:, [a-z_]+(?: as [a-z_]+)?)*)',src):
            for x in g.split(','): mods.add(x.strip().split(' ')[0])
    elif lang=='ts': mods=set(re.findall(r'lib/ts/src/([a-z_]+)',src))
    else: mods=set(re.findall(r'mouseion_lib::([a-z_]+)',src))
    mods={m for m in mods if os.path.exists(LIB[lang].format(m))}
    lib=sum(loc(LIB[lang].format(m)) for m in mods)
    w.writerow([d.split('/')[1],{'py':'Python','ts':'TypeScript','rs':'Rust'}[lang],yl,sum(loc(f) for f in files),lib,' '.join(sorted(mods))])
