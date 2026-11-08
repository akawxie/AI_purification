"""Generate reproducible synthetic API/result/decision fixtures; no public experimental claim."""
import json,sys,csv,hashlib,datetime
from pathlib import Path
R=Path(__file__).resolve().parent;APP=R.parents[1]
sys.path.insert(0,str(APP/'backend/tests'))
from test_m3 import setup_case
from test_m2 import props,STABLE
from purification.instrument_a import SCENARIOS,synthetic_result,RunRequest
from purification.m3 import decide
records=[]
for scenario in SCENARIOS:
    c,s,r=setup_case();r['request_id']='60000000-0000-4000-8000-000000000001';r['scenario']=scenario
    RunRequest(**r)
    if scenario not in ['instrument_failure','cancelled']:
        result=synthetic_result(r,'A-FIXTURE-'+scenario);verdict=decide(result,s,c,props(acid=4),STABLE,[])
    else:result=None;verdict={'action':'escalate','rule':'I-001' if scenario=='instrument_failure' else 'I-CANCELLED'}
    records.append({'case':scenario,'request':r,'result':result,'verdict':verdict,'synthetic':True})
(R/'fixtures.json').write_text(json.dumps(records,indent=2))
(R/'request-example.json').write_text(json.dumps(records[0]['request'],indent=2))
with (R/'cases.csv').open('w') as f:
    w=csv.writer(f);w.writerow(['case','action','rule','evidence']);w.writerows((r['case'],r['verdict']['action'],r['verdict']['rule'],'synthetic contract fixture') for r in records)
files=[*APP.glob('backend/purification/*.py'),*APP.glob('backend/tests/test_m3.py'),*APP.glob('frontend/*'),APP/'config/m1.json',Path(__file__)]
(R/'manifest.json').write_text(json.dumps({'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'version':'0.3.0','evidence':'synthetic only','sha256':{str(p.relative_to(APP)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2))
