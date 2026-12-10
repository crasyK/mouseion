import json,sys,glob,os
d=sys.argv[1]; skip_sys = len(sys.argv)>2
for p in sorted(glob.glob(os.path.join(d,'req-*.body'))):
    b=open(p,'rb').read()
    try: j=json.loads(b)
    except Exception: print('=== ',p,'non-json',len(b)); continue
    print('=== %s %d bytes keys=%s'%(os.path.basename(p),len(b),list(j.keys())))
    for k,v in j.items():
        if k not in ('messages','tools'): print('  ',k,json.dumps(v))
    for i,m in enumerate(j.get('messages',[])):
        print('--- [%d] %s keys=%s'%(i,m['role'],list(m.keys())))
        if skip_sys and i<5 and m['role'] in ('system',) : print('   (system, %d chars)'%len(m['content'])); continue
        print(m['content'] if isinstance(m.get('content'),str) else json.dumps(m.get('content')))
