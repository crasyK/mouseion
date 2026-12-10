import json,sys
R=sys.argv[1]
for l in open(R+'/capture.jsonl'):
    d=json.loads(l)
    if d['kind']!='fetch': print(d); continue
    b=d['body'].replace(R+'/app','/app').replace(R+'/home','/root')
    j=json.loads(b)
    print(d['url'], len(b.encode()), list(j.keys()), {k:j[k] for k in j if k not in('messages','tools')}, len(j.get('tools',[])), [m['role'] for m in j['messages']])
    print('  headers', json.dumps(d['headers'])[:600])
