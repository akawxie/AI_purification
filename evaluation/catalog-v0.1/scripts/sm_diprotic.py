import json,re,os,asyncio
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-sm')
from purification.chemistry import resolve_inputs,basic_properties
from purification.models import CompoundInputs
from purification.predictor import enrich_properties
s=(R/'raw/sm-paper.txt').read_text().split('PAGE 35\n')[1].split('PAGE 36')[0];records=[]
for line in s.splitlines():
 c=re.split(r'\s{2,}',line.strip())
 if len(c)!=14 or c[1] not in ['-2','-1','0']:continue
 name=c[0]+(' acid' if c[0]=='4-Hydroxyphenylacetic' else '')
 records.append({'id':str(len(records)+58),'name':name,'page':35,'table':4,'mixed_pka':[float(v.split('±')[0]) for v in c[5:7]],'aqueous_pka':[float(re.match('[0-9.]+',v)[0]) for v in c[10:12]],'source_charge':int(c[1]),'independent_second_person_review':False,'comparison_status':'NOT EVALUATED: sequential macro pKa cannot map directly to microscopic model sites'})
(R/'fixtures/sm-diprotic.json').write_text(json.dumps(records,indent=2));config=json.loads((R.parents[1]/'config/m1.json').read_text())
async def main():
 with (R/'results/sm-diprotic.jsonl').open('w') as f:
  for x in records:
   v=await resolve_inputs(CompoundInputs(name=x['name']).model_dump(),config);out={**x,'case':'SM-02','consistent':v['consistent'],'checks':v['checks'],'parent_smiles':v['parent_smiles']}
   if v['consistent']:out['properties']=enrich_properties(basic_properties(v['parent_smiles'],config),config)
   f.write(json.dumps(out)+'\n');f.flush();print(x['name'],v['consistent'],flush=True)
if __name__=='__main__':asyncio.run(main())
