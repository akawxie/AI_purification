import os,json,asyncio,time,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-identity')
from purification.chemistry import resolve_inputs,canonical,parent_structure,basic_properties
from purification.predictor import enrich_properties
from purification.models import CompoundInputs,Registration,RevisionRequest
from purification.main import Orchestrator
from purification.storage import Store
from rdkit import Chem,RDLogger
RDLogger.DisableLog('rdApp.*')
store=Store(R/'results/identity.sqlite3');o=Orchestrator(store);config=store.config()
def key(s):return Chem.MolToInchiKey(Chem.MolFromSmiles(s))
def fixture(c,field):
 inp={'name':c.get('iupac') if field=='iupac' else c.get('name')} if field in ['name','iupac'] else {field:c.get(field)}
 return Registration(task_name='Evaluation '+c['id'],salt_form='source unspecified',crude_mg=100,solvent='DMSO',conc_mg_mL=10,stability={k:'unknown' for k in ['acid','base','heat','light']},target_purity_pct=95,deliver_mg=10,inputs=inp,notes='Synthetic registration quantities; real identifier from source. Automated evaluation, no human chemical confirmation.')
async def run(case,c,field,sem,f):
 async with sem:
  t=time.perf_counter();out={'case':case,'source_id':c['id'],'input':c.get(field),'human_confirmed':False}
  try:
   s=o.register(fixture(c,field));s=await o.resolve(s['id'],RevisionRequest(expected_revision=s['revision']));v=s['resolution']
   out.update(sample_id=s['id'],state=s['state'],consistent=v['consistent'],checks=v['checks'],parent_smiles=v['parent_smiles'],canonical_smiles=v['canonical_smiles'],warnings=v['warnings'],source=v['evidence'][0]['source'] if v['evidence'] else None)
   if c.get('smiles'):
    ref=parent_structure(canonical(c['smiles']));out['reference_parent_key']=key(ref);out['reference_smiles']=c['smiles']
    out['reference_inchi_key']=Chem.InchiToInchiKey(c['inchi']) if c.get('inchi') else None
   if v['consistent']:
    out['resolved_parent_key']=key(v['parent_smiles']);out['identity_match']=out.get('reference_parent_key')==out['resolved_parent_key'] if out.get('reference_parent_key') else None
    out['connectivity_match']=out.get('reference_parent_key','').split('-')[0]==out['resolved_parent_key'].split('-')[0] if out.get('reference_parent_key') else None
    out['full_source_inchi_match']=key(v['canonical_smiles'])==out['reference_inchi_key'] if out.get('reference_inchi_key') else None
    out['outcome']='IDENTITY_MATCH_AWAITING_REVIEW' if out.get('identity_match') else 'IDENTITY_MISMATCH_AWAITING_REVIEW' if out.get('identity_match') is False else 'RESOLVED_IDENTITY_UNVERIFIED'
    if field=='smiles':out['properties']=enrich_properties(basic_properties(v['parent_smiles'],config),config)
   else:out['outcome']='E01_BLOCKED'
  except Exception as e:out.update(outcome='EVALUATION_ERROR',error=type(e).__name__+': '+str(e))
  out['elapsed_seconds']=time.perf_counter()-t
  f.write(json.dumps(out,allow_nan=False)+'\n');f.flush();print(case,c['id'],out['outcome'],flush=True)
async def main():
 import sys
 sets=[('MC-01','mc','cas'),('MC-02','mc','iupac'),('KW-01','kw','name'),('CHI-01','chi','smiles')]
 if len(sys.argv)>1:sets=[('VL-01','vl','name')]
 name='vl' if len(sys.argv)>1 else 'identity'
 dest=R/'results'/f'{name}.jsonl';done=set()
 if dest.exists():done={(x['case'],x['source_id']) for x in map(json.loads,dest.read_text().splitlines())}
 sem=asyncio.Semaphore(3)
 with dest.open('a') as f:
  await asyncio.gather(*(run(case,c,field,sem,f) for case,dataset,field in sets for c in json.loads((R/'fixtures'/f'{dataset}.json').read_text()) if (case,c['id']) not in done))
if __name__=='__main__':asyncio.run(main())
