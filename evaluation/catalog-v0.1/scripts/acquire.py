import json,hashlib,datetime,concurrent.futures
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]; RAW=ROOT/'raw'; RAW.mkdir(exist_ok=True)
def get(label,url):
 try:
  r=httpx.get(url,follow_redirects=True,timeout=90); r.raise_for_status(); p=RAW/label; p.write_bytes(r.content)
  meta={'file':str(p.relative_to(ROOT)),'url':url,'final_url':str(r.url),'bytes':len(r.content),'sha256':hashlib.sha256(r.content).hexdigest(),'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
  (RAW/(label+'.source.json')).write_text(json.dumps(meta,indent=2)); print(label,len(r.content),flush=True);return r
 except Exception as e:
  (RAW/(label+'.error.json')).write_text(json.dumps({'url':url,'error':str(e)},indent=2)); print(label,type(e).__name__,str(e)[:150],flush=True)
if __name__=='__main__':
 urls={
 'smrt-metadata.json':'https://api.figshare.com/v2/articles/8038913',
 'kw-tree.json':'https://api.github.com/repos/wiczling/lcms/git/trees/main?recursive=1',
 'mc-page.html':'https://doi.org/10.57760/sciencedb.15823',
 'vl-csm5gsmr5t.json':'https://data.mendeley.com/public-api/datasets/csm5gsmr5t/versions/1',
 'vl-2w64h8pvkc.json':'https://data.mendeley.com/public-api/datasets/2w64h8pvkc/versions/1',
 'vl-7v5p4gsh4z.json':'https://data.mendeley.com/public-api/datasets/7v5p4gsh4z/versions/1',
 'chi-assays.json':'https://www.ebi.ac.uk/chembl/api/data/assay.json?description__icontains=chromatographic%20hydrophobicity&limit=1000',
 }
 with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool: list(pool.map(lambda kv:get(*kv),urls.items()))
