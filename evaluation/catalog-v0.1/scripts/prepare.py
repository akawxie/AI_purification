import json,csv,hashlib,re,statistics
from pathlib import Path
from xlsx_read import rows
R=Path(__file__).resolve().parents[1]; raw=R/'raw'; out=R/'fixtures';out.mkdir(exist_ok=True)
mc={}; conflicts=[]
for f in sorted(raw.glob('mc-Dataset-*.xlsx')):
 for row in rows(f)[1:]:
  if len(row)<8 or not row[0]:continue
  v=dict(zip(['id','name','iupac','formula','cas','cid','smiles','inchi'],[x.strip() for x in row[:8]]))
  if v['id'] in mc and any(mc[v['id']][k]!=v[k] for k in v):conflicts.append({'file':f.name,'row':v})
  mc.setdefault(v['id'],v)
for name,data in [('mc',list(mc.values())),('mc-conflicts',conflicts)]: (out/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
kw=list(csv.DictReader((raw/'kw-4-compounds-names.csv').open())); sm={x['METID']:x['Smiles'].strip() for x in csv.DictReader((raw/'kw-5-smiles.csv').open())}
for x in kw:x['smiles']=sm.get(x['METID']);x['name']=x.pop('Name');x['id']=x.pop('METID')
(out/'kw.json').write_text(json.dumps(kw,indent=2))
a={x['assay_chembl_id']:x for x in json.loads((raw/'chi-assays.json').read_text())['assays']};paired={};exclusions=[]
for f in sorted(raw.glob('chi-CHEMBL*.json')):
 if '.source.' in f.name:continue
 for x in json.loads(f.read_text())['activities']:
  desc=a[x['assay_chembl_id']]['description']; m=re.search(r'at pH (2(?:\.0|\.6)?|10\.5)\b',desc)
  if x['standard_type']!='CHI' or re.search(r'log\s*[dp]',desc,re.I) or not m or 'change' in desc.lower() or x['standard_relation']!='=' or not x['standard_value']:
   exclusions.append({'activity_id':x['activity_id'],'type':x['standard_type'],'reason':'not raw absolute CHI at target pH with exact numerical value'});continue
  ph=float(m[1]);cid=x['molecule_chembl_id'];g=paired.setdefault(cid,{'id':cid,'values':{},'smiles':x['canonical_smiles'],'activity_ids':[]})
  g['values'].setdefault(str(ph),[]).append(float(x['standard_value']));g['activity_ids'].append(x['activity_id'])
chi=[]
for x in paired.values():
 if '10.5' in x['values'] and any(p in x['values'] for p in ['2.0','2.6']):
  x['medians']={k:statistics.median(v) for k,v in x['values'].items()};chi.append(x)
 else:exclusions.append({'id':x['id'],'reason':'no paired acidic/10.5 raw CHI'})
(out/'chi.json').write_text(json.dumps(chi,indent=2));(out/'chi-exclusions.json').write_text(json.dumps(exclusions,indent=2))
print('MC',len(mc),'conflicts',len(conflicts),'KW',len(kw),'CHI paired',len(chi))
