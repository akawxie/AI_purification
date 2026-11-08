import os,json
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-edges')
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.models import Registration
rows=json.loads((R/'results/smrt-edge-examples.json').read_text());results=[]
# Additional explicit unsupported chemistry probes: constructed fixtures, not SMRT observations.
rows += [{'row':'synthetic-permanent-charge','input_inchi':'C[N+](C)(C)C','outcome':'E02_REVIEW_REQUIRED'},{'row':'synthetic-metal','input_inchi':'C[Mg]Br','outcome':'E02_REVIEW_REQUIRED'},{'row':'synthetic-large','input_inchi':'C'*501,'outcome':'E01_BLOCKED'}]
with TestClient(create_app(Store(R/'results/edge-api.sqlite3'))) as c:
 for x in rows:
  p={'task_name':f"SMRT-03 edge {x['row']}",'salt_form':'source unspecified','crude_mg':100,'solvent':'DMSO','conc_mg_mL':10,'stability':{k:'unknown' for k in ['acid','base','heat','light']},'target_purity_pct':95,'deliver_mg':10,'inputs':{'smiles':x['input_inchi']},'notes':'Automated workflow simulation in disposable evaluation DB. Reviewer label is a test actor, not an actual chemical confirmation.'}
  s=c.post('/api/samples',json=p).json();s=c.post(f"/api/samples/{s['id']}/resolve",json={'expected_revision':s['revision']}).json()
  out={'case':'SMRT-03','source_row':x['row'],'sample_id':s['id'],'checks':s['resolution']['checks'],'expected':x['outcome'],'simulated_review_only':True}
  body={'expected_revision':s['revision'],'resolution_id':s['resolution']['id'],'confirmed_by':'AUTOMATED TEST ACTOR - NOT HUMAN REVIEW','reviewed_structure':True}
  res=c.post(f"/api/samples/{s['id']}/confirm",json=body);out['confirm_status']=res.status_code
  if x['outcome']=='E01_BLOCKED':out['pass']=res.status_code==409
  else:
   assert res.status_code==200,res.text;s=res.json();out['properties']=s['properties'];out['persisted_e02']=any(d['error_code']=='E02' for d in s['decisions']);out['pass']=not s['properties']['ready_for_m2']
   if x['outcome']=='E02_REVIEW_REQUIRED':
    body['expected_revision']=s['revision'];res=c.post(f"/api/samples/{s['id']}/properties/accept",json=body);out['accept_status']=res.status_code;out['pass'] &= res.status_code==409 and out['persisted_e02']
  results.append(out)
(R/'results/edge-api.json').write_text(json.dumps(results,indent=2));print(sum(x['pass'] for x in results),'/',len(results))
