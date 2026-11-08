import os,json,asyncio,time
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-sm')
from purification.chemistry import resolve_inputs,basic_properties
from purification.predictor import enrich_properties
from purification.models import CompoundInputs
config=json.loads((R.parents[1]/'config/m1.json').read_text())
async def run(x,sem,f):
 async with sem:
  # Preserve printed names; aliases only when explicitly shown in source parentheses.
  name=x['name'];alias=name.split('(')[-1].rstrip(')') if '(' in name else name
  v=await resolve_inputs(CompoundInputs(name=alias).model_dump(),config)
  out={**x,'case':'SM-02','submitted_name':alias,'consistent':v['consistent'],'checks':v['checks'],'parent_smiles':v['parent_smiles'],'outcome':'E01_BLOCKED'}
  if v['consistent']:
   p=enrich_properties(basic_properties(v['parent_smiles'],config),config);out['properties']=p;out['outcome']='PREDICTED_REVIEW_REQUIRED'
   sites=p.get('pka_sites') or []
   candidates=[s for s in sites if s['type']==x['type']]
   if len(candidates)==1:
    pred=candidates[0]['value'];out.update(predicted_matching_type_pka=pred,predicted_minus_mixed=round(pred-x['mixed_pka'],4),predicted_minus_aqueous=round(pred-x['aqueous_pka'],4),comparison_status='PROVISIONAL: name identity/site mapping and independent transcription review required',predicted_cross_5=(pred<5)!=(x['mixed_pka']<5),predicted_cross_6=(pred<6)!=(x['mixed_pka']<6))
   else:out['comparison_status']='NOT EVALUATED: zero/multiple same-type microscopic sites cannot be unambiguously mapped to fitted macro pKa'
  f.write(json.dumps(out)+'\n');f.flush();print(name,out['outcome'],flush=True)
async def main():
 with (R/'results/sm.jsonl').open('w') as f:await asyncio.gather(*(run(x,asyncsem,f) for x in json.loads((R/'fixtures/sm-monoprotic.json').read_text())))
asyncsem=asyncio.Semaphore(2)
if __name__=='__main__':asyncio.run(main())
