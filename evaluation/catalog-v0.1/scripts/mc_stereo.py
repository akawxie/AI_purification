import json,os,asyncio
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-stereo')
from purification.chemistry import canonical,parent_structure,resolve_inputs
from purification.models import CompoundInputs
from rdkit import Chem
config=json.loads((R.parents[1]/'config/m1.json').read_text())
rows=[]
for x in json.loads((R/'fixtures/mc.json').read_text()):
 if not any(ch in x['smiles'] for ch in ['@','/','\\','.']):continue
 out={'case':'MC-03','source_id':x['id'],'input_smiles':x['smiles'],'source_inchi':x['inchi']}
 v=asyncio.run(resolve_inputs(CompoundInputs(smiles=x['smiles']).model_dump(),config));out.update(consistent=v['consistent'],checks=v['checks'],parent_smiles=v['parent_smiles'],warnings=v['warnings'])
 if v['consistent']:
  ref=Chem.MolFromInchi(x['inchi']);refparent=parent_structure(Chem.MolToSmiles(ref));key=Chem.MolToInchiKey(Chem.MolFromSmiles(v['parent_smiles']));rk=Chem.MolToInchiKey(Chem.MolFromSmiles(refparent))
  out.update(parent_key=key,reference_parent_key=rk,connectivity_match=key.split('-')[0]==rk.split('-')[0],full_key_match=key==rk,stereo_preserved=Chem.MolToSmiles(Chem.MolFromSmiles(x['smiles']),isomericSmiles=True)==canonical(x['smiles']),source_multifragment='.' in x['smiles'])
  out['outcome']='MATCH' if out['full_key_match'] else 'SOURCE_SMILES_INCHI_DISAGREEMENT'
 else:out['outcome']='E01_BLOCKED'
 rows.append(out)
(R/'results/mc-stereo.json').write_text(json.dumps(rows,indent=2));print(len(rows))
