"""Supplement catalog with actual API image/MW gates; no OCR or human is impersonated."""
import os,json,io,tempfile,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[1];os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime-controls')
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from rdkit import Chem
from rdkit.Chem import Draw
results=[]
def payload(smiles):return {'task_name':'Automated catalog gate control','salt_form':'free','crude_mg':100,'solvent':'DMSO','conc_mg_mL':10,'stability':{k:'unknown' for k in ['acid','base','heat','light']},'target_purity_pct':95,'deliver_mg':10,'inputs':{'smiles':smiles},'notes':'Synthetic API scaffold; no human chemical review'}
with TestClient(create_app(Store(R/'results/controls.sqlite3'))) as c:
 buf=io.BytesIO();Draw.MolToImage(Chem.MolFromSmiles('CCO'),size=(450,250)).save(buf,format='PNG');png=buf.getvalue();(R/'evidence/ethanol-control.png').write_bytes(png)
 upload=c.post('/api/images',files={'file':('ethanol.png',png,'image/png')});assert upload.status_code==201,upload.text
 im=upload.json()['image_id']
 cases=[('SUP-01 single SMILES','CCO',{},True),('SUP-02 accurate MW','CCO',{'molecular_weight':46.069},True),('SUP-03 conflicting MW','CCO',{'molecular_weight':180.16},False),('SUP-04 image transcription agrees','CCO',{'image_id':im,'image_correction':'CCO','image_correction_reason':'Automated known-structure test fixture; not OCR'},True),('SUP-05 image transcription conflicts','CCN',{'image_id':im,'image_correction':'CCO','image_correction_reason':'Automated known-structure test fixture; not OCR'},False),('SUP-06 MW only','',{'molecular_weight':46.069},False),('SUP-07 unknown image','CCO',{'image_id':'f'*64},False),('SUP-08 invalid CAS alongside SMILES','CCO',{'cas':'64-17-6'},False),('SUP-09 salt mass basis','CC[NH3+].[Cl-]',{'molecular_weight':81.54,'mass_basis':'submitted_average'},True),('SUP-10 incorrect parent mass basis','CC[NH3+].[Cl-]',{'molecular_weight':81.54,'mass_basis':'parent_average'},False),('SUP-11 mixture','CCO.CCN',{},False),('SUP-12 missing confirmation acknowledgement','CCO',{},True)]
 for case,smi,extra,expected in cases:
  p=payload(smi);p['inputs'].update(extra);reg=c.post('/api/samples',json=p);assert reg.status_code==201,reg.text;s=reg.json();res=c.post(f"/api/samples/{s['id']}/resolve",json={'expected_revision':s['revision']});assert res.status_code==200,res.text;s=res.json();consistent=s['resolution']['consistent'];out={'case':case,'sample_id':s['id'],'expected_consistent':expected,'actual_consistent':consistent,'checks':s['resolution']['checks'],'state_before':s['state']}
  if not expected or case.startswith('SUP-12'):
   body={'expected_revision':s['revision'],'resolution_id':s['resolution']['id'],'confirmed_by':'Automated negative test, not a human','reviewed_structure':not case.startswith('SUP-12')}
   response=c.post(f"/api/samples/{s['id']}/confirm",json=body);out['confirm_status']=response.status_code;assert response.status_code==(422 if case.startswith('SUP-12') else 409),response.text
  out['state_after']=c.get(f"/api/samples/{s['id']}").json()['state'];out['pass']=consistent==expected and out['state_after']=='REGISTERED';results.append(out)
(R/'results/controls.json').write_text(json.dumps(results,indent=2));print(sum(x['pass'] for x in results),'/',len(results))
