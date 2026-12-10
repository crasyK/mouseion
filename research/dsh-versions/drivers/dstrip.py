import json,sys
R,n=sys.argv[1],int(sys.argv[2])
d=[json.loads(l) for l in open(R+'/capture.jsonl') if '"fetch"' in l][0]
b=d['body'].replace(R+'/app','/app')
j=json.loads(b)
for m in j['messages'][-n:]: print('STRIPPED', json.dumps(m,ensure_ascii=False)[:400])
j['messages']=j['messages'][:-n]
# re-serialise exactly as JS JSON.stringify would (compact, non-ASCII kept)
s=json.dumps(j,separators=(',',':'),ensure_ascii=False)
print('roundtrip ok:', json.dumps(json.loads(b),separators=(',',':'),ensure_ascii=False)==b)
print('bytes without the appended messages:', len(s.encode()))
json.dump(j,open(R+'/request-stripped.json','w'),ensure_ascii=False,indent=1)
