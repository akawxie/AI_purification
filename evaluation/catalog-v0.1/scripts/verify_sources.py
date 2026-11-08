import json,hashlib,re
from pathlib import Path
R=Path(__file__).resolve().parents[1];raw=R/'raw';checks=[]
def check(file,algorithm,expected):
 actual=hashlib.new(algorithm,(raw/file).read_bytes()).hexdigest();checks.append({'file':file,'algorithm':algorithm,'expected':expected,'actual':actual,'pass':expected==actual})
for obj in re.findall(r'\{"@id"[^{}]+"name":"Dataset [^"]+"\}',(raw/'mc-page.html').read_text()):
 f=json.loads(obj);check('mc-'+f['name'].replace(' ','-'),'md5',f['md5'])
f=next(x for x in json.loads((raw/'smrt-metadata.json').read_text())['files'] if x['name']=='SMRT_dataset.csv');check(f['name'],'md5',f['computed_md5'])
f=json.loads((raw/'vl-csm5gsmr5t-files.json').read_text())[0];check('vl-Summary.xlsx','sha256',f['content_details']['sha256_hash'])
for f in json.loads((raw/'kw-tree.json').read_text())['tree']:
 p=raw/('kw-'+f['path'].split('/')[-1])
 if f['type']=='blob' and p.is_file():
  b=p.read_bytes();actual=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest();checks.append({'file':p.name,'algorithm':'git blob SHA1','expected':f['sha'],'actual':actual,'pass':actual==f['sha']})
(R/'results/source-integrity.json').write_text(json.dumps(checks,indent=2));print(sum(x['pass'] for x in checks),'/',len(checks));assert all(x['pass'] for x in checks)
