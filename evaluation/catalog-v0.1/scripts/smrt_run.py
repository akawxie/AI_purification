"""Full source-row M1 registration + actual resolver/property services, without human confirmation.
Shards bound SQLite's currently unindexed history lookups. No bulk endpoint is simulated.
"""
import os,json,csv,time,hashlib,gzip,asyncio,warnings
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
os.environ['PURIFICATION_DATA_DIR']=str(ROOT/'runtime')
os.environ['PYTHONWARNINGS']='ignore'
from purification.models import Registration,CompoundInputs
from purification.chemistry import resolve_inputs,basic_properties
from purification.predictor import enrich_properties
CONFIG=json.loads((ROOT.parents[1]/'config/m1.json').read_text())
def process(item):
 from rdkit import RDLogger
 RDLogger.DisableLog('rdApp.*');warnings.filterwarnings('ignore')
 i,row=item;t=time.perf_counter()
 out={'case':'SMRT-01','row':i,'pubchem':row['pubchem'],'input_inchi':row['inchi'],'split':'blind' if int(hashlib.sha256(row['inchi'].encode()).hexdigest()[:8],16)%10<3 else 'development','human_confirmed':False}
 try:
  v=asyncio.run(resolve_inputs(CompoundInputs(smiles=row['inchi']).model_dump(),CONFIG))
  out.update(consistent=v['consistent'],parent_smiles=v['parent_smiles'],checks=v['checks'],warnings=v['warnings'])
  if v['consistent']:
   out['properties']=enrich_properties(basic_properties(v['parent_smiles'],CONFIG),CONFIG)
   out['outcome']='ESTIMATED_REVIEW_REQUIRED' if out['properties']['status']=='estimated_review_required' else 'E02_REVIEW_REQUIRED'
  else:out['outcome']='E01_BLOCKED'
 except Exception as e:out.update(outcome='UNHANDLED_ERROR',error=type(e).__name__+': '+str(e))
 out['compute_seconds']=time.perf_counter()-t
 return out

def registration(i,inchi):
 return Registration(task_name=f'SMRT-01 source row {i}',salt_form='unspecified by dataset',crude_mg=100,solvent='DMSO',conc_mg_mL=10,stability={x:'unknown' for x in ['acid','base','heat','light']},target_purity_pct=95,deliver_mg=10,inputs={'smiles':inchi},notes='EVALUATION ONLY: all sample quantities/solvent/purity are synthetic API scaffolding; source supplies InChI and RT only. No human confirmation.')
if __name__=='__main__':
 import sys
 from purification.storage import Store
 from purification.main import Orchestrator
 n=int(sys.argv[1]) if len(sys.argv)>1 else 0
 data=list(csv.DictReader((ROOT/'raw/SMRT_dataset.csv').open(),delimiter=';'))
 if n:data=data[:n]
 dest=ROOT/'results'/('smrt-pilot' if n else 'smrt-full');dest.mkdir(exist_ok=True)
 started=time.perf_counter();counts={};register_seconds=0
 with ProcessPoolExecutor(max_workers=4) as pool,gzip.open(dest/'records.jsonl.gz','wt') as f:
  for out in pool.map(process,enumerate(data,1),chunksize=20):
   i=out['row']
   if (i-1)%1000==0:store=Store(dest/f'registrations-{(i-1)//1000:03}.sqlite3');o=Orchestrator(store)
   tick=time.perf_counter()
   try:
    s=o.register(registration(i,out['input_inchi']));out.update(sample_id=s['id'],registered_state=s['state'],config_id=s['config_id'])
   except Exception as e:out['registration_error']=str(e)
   register_seconds+=time.perf_counter()-tick
   counts[out['outcome']]=counts.get(out['outcome'],0)+1
   f.write(json.dumps(out,allow_nan=False)+'\n')
   if i%100==0:
    f.flush();summary={'processed':i,'total':len(data),'counts':counts,'wall_seconds':time.perf_counter()-started,'registration_seconds':register_seconds,'mode':'sharded registration + service resolution + full property inference, no simulated confirmation'}
    (dest/'progress.json').write_text(json.dumps(summary,indent=2)); print(json.dumps(summary),flush=True)
 summary={'processed':len(data),'total':len(data),'counts':counts,'wall_seconds':time.perf_counter()-started,'registration_seconds':register_seconds,'complete':True,'workers':4,'shard_size':1000,'human_confirmed':0}
 (dest/'summary.json').write_text(json.dumps(summary,indent=2)); print(summary,flush=True)
