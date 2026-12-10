import json,sys
for l in open(sys.argv[1]):
    e=json.loads(l)
    print(e['seq'], e['method'], e.get('url') or e['url_path'], e['status'], len(e['req_text']))
    if e['url_path'] in('/v1/chat/completions','/v1/responses'):
        b=json.loads(e['req_text'])
        print('   keys', list(b.keys()))
        print('   msgs', [(m['role'], len(m['content']) if isinstance(m.get('content'),str) else (m.get('content') if m.get('content') is None else 'list%d'%len(m['content']))) for m in b['messages']][:14])
        print('   tools', len(b.get('tools',[])), 'params', {k:v for k,v in b.items() if k not in ('messages','tools')})
