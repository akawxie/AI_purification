from acquire import *
import re
urls={}
d=json.loads((RAW/'smrt-metadata.json').read_text())
f=next(x for x in d['files'] if x['name']=='SMRT_dataset.csv');urls[f['name']]=f['download_url']
kw=json.loads((RAW/'kw-tree.json').read_text())
for x in kw['tree']:
 if x['path'].startswith('Data/') and x['type']=='blob' or x['path']=='LICENSE': urls['kw-'+x['path'].split('/')[-1]]='https://raw.githubusercontent.com/wiczling/lcms/'+kw['sha']+'/'+x['path']
s=(RAW/'mc-page.html').read_text()
for obj in re.findall(r'\{"@id"[^{}]+"name":"Dataset [^"]+"\}',s):
 f=json.loads(obj);urls['mc-'+f['name'].replace(' ','-')]=f['contentUrl']
urls['sm-paper.pdf']='https://diposit.ub.edu/bitstreams/29ecdbfb-11a7-4230-bb47-472cff0a9cbb/download'
for id in ['csm5gsmr5t','2w64h8pvkc','7v5p4gsh4z']: urls['vl-'+id+'-page.html']='https://data.mendeley.com/datasets/'+id+'/1'
for a in json.loads((RAW/'chi-assays.json').read_text())['assays']:
 if re.search(r'pH (2(?:\.0|\.6)?|10\.5)\b',a['description']): urls['chi-'+a['assay_chembl_id']+'.json']='https://www.ebi.ac.uk/chembl/api/data/activity.json?assay_chembl_id='+a['assay_chembl_id']+'&limit=1000'
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as p: list(p.map(lambda kv:get(*kv),urls.items()))
