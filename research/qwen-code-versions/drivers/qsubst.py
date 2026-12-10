import json,sys,re,datetime
def subst(run_dir, body, date_to=None):
    app=f'{run_dir}/app'; home=f'{run_dir}/home'
    projdir=re.sub(r'[^A-Za-z0-9]','-',app)
    b=body.replace(projdir,'-app').replace(app,'/app').replace(home,'/root')
    if date_to:
        today=datetime.date.today()
        d=f"{today:%A}, {today:%B} {today.day}, {today.year}"
        b=b.replace(d,date_to)
    return b
def first_http(run_dir):
    recs=[json.loads(l) for l in open(f'{run_dir}/capture.jsonl')]
    return [x for x in recs if x['kind']=='http']
