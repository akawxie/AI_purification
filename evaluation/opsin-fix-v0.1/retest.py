"""Small live retest; preserves the catalog run and real user data."""
import os,json,time,hashlib,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parent; APP=ROOT.parents[1]
os.environ['PURIFICATION_DATA_DIR']=str(ROOT/'runtime')
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from rdkit import Chem
cases=[{'id':'basic-ethanol','name':'ethanol','expected':'CCO'},
       {'id':'basic-pyridine','name':'pyridine','expected':'c1ccncc1'},
       {'id':'basic-benzoic-acid','name':'benzoic acid','expected':'O=C(O)c1ccccc1'}]
mc={x['id']:x for x in json.loads((ROOT.parent/'catalog-v0.1/fixtures/mc.json').read_text())}
old={x['source_id']:x for x in map(json.loads,(ROOT.parent/'catalog-v0.1/results/identity-final.jsonl').read_text().splitlines()) if x['case']=='MC-02'}
for i in ['1','28','50','61','177']:
 cases.append({'id':'MC-02-'+i,'name':mc[i]['iupac'],'reference_inchi':mc[i]['inchi'],'baseline_consistent':old[i]['consistent'],'baseline_source':old[i]['source']})
cases += [{'id':'gate-agree','name':'ethanol','extra':{'smiles':'CCO','molecular_weight':46.069},'expect_consistent':True},
          {'id':'gate-structure-conflict','name':'ethanol','extra':{'smiles':'CCN'},'expect_consistent':False},
          {'id':'gate-mass-conflict','name':'ethanol','extra':{'smiles':'CCO','molecular_weight':180.16},'expect_consistent':False}]
(ROOT/'cases.json').write_text(json.dumps(cases,indent=2));results=[]
with TestClient(create_app(Store(ROOT/'retest.sqlite3'))) as client:
 for case in cases:
  start=time.perf_counter();p={'task_name':'OPSIN retest '+case['id'],'salt_form':'unspecified','crude_mg':100,'solvent':'DMSO','conc_mg_mL':10,'stability':{k:'unknown' for k in ['acid','base','heat','light']},'target_purity_pct':95,'deliver_mg':10,'inputs':{'name':case['name'],**case.get('extra',{})},'notes':'Automated test only; synthetic registration fields, no human confirmation.'}
  reg=client.post('/api/samples',json=p);assert reg.status_code==201,reg.text;s=reg.json();res=client.post(f"/api/samples/{s['id']}/resolve",json={'expected_revision':s['revision']});assert res.status_code==200,res.text;s=res.json();v=s['resolution'];out={**case,'sample_id':s['id'],'consistent':v['consistent'],'state':s['state'],'checks':v['checks'],'parent_smiles':v['parent_smiles'],'canonical_smiles':v['canonical_smiles'],'name_source':next((e['source'] for e in v['evidence'] if e['type']=='name'),None),'warnings':v['warnings']}
  if v['consistent']:
   key=Chem.MolToInchiKey(Chem.MolFromSmiles(v['canonical_smiles']));reference=Chem.InchiToInchiKey(case['reference_inchi']) if 'reference_inchi' in case else Chem.MolToInchiKey(Chem.MolFromSmiles(case.get('expected','CCO')))
   out.update(resolved_key=key,reference_key=reference,identity_match=key==reference)
  if case.get('expect_consistent') is False:
   reject=client.post(f"/api/samples/{s['id']}/confirm",json={'expected_revision':s['revision'],'resolution_id':v['id'],'reviewed_structure':True,'confirmed_by':'Automated negative test actor'})
   out['confirmation_http_status']=reject.status_code
  out['pass']=out['name_source']=='syn_chemist / OPSIN' and out['consistent']==case.get('expect_consistent',True) and (out.get('identity_match') is True if case.get('expect_consistent',True) else out.get('confirmation_http_status')==409)
  out['seconds']=round(time.perf_counter()-start,3);results.append(out)
  (ROOT/'results.json').write_text(json.dumps(results,indent=2));print(case['id'],out['name_source'],out['consistent'],out.get('identity_match'),out['pass'],flush=True)
summary={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tested':len(results),'passed':sum(x['pass'] for x in results),'config_version':s['config_id'],'files':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [APP.parent/'syn_chemist/backend/app/pipeline/naming.py',APP/'backend/purification/bridge.py',APP/'backend/tests/test_opsin_redirect.py',APP/'config/m1.json',Path(__file__)]}}
(ROOT/'summary.json').write_text(json.dumps(summary,indent=2));print(summary['tested'],summary['passed'])
