"""Create an empty, dated expert-run folder and freeze code/calculator provenance."""
import datetime,hashlib,importlib.metadata,json,sys
from pathlib import Path
APP=Path(__file__).resolve().parents[2]
now=datetime.datetime.now(datetime.timezone.utc)
run=APP/'evaluation/expert-runs'/now.strftime('%Y%m%dT%H%M%S.%fZ')
files=[*APP.glob('backend/purification/*.py'),*APP.glob('frontend/*'),APP/'config/m1.json',APP/'requirements.lock',*APP.glob('vendor/MolGpKa/models/*.pth'),APP.parent/'syn_chemist/backend/app/pipeline/naming.py',APP.parent/'syn_chemist/backend/app/llm/gemini_vision.py',APP.parent/'syn_chemist/backend/app/api/molecule_image.py']
config=json.loads((APP/'config/m1.json').read_text())
versions={}
for package in ['rdkit','torch','httpx','fastapi','pydantic']:
 try:versions[package]=importlib.metadata.version(package)
 except importlib.metadata.PackageNotFoundError:versions[package]='not installed'
manifest={'run_id':run.name,'created_utc':now.isoformat(),'application_root':str(APP),'python':sys.version,'packages':versions,'config_version_id':'CFG-'+hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()[:12],'sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()},'independent_expert_test_performed':False}
if '--dry-run' in sys.argv:
 print(json.dumps(manifest,indent=2));raise SystemExit
for d in ['data','evidence','exports']:(run/d).mkdir(parents=True,exist_ok=False)
(run/'run-manifest.json').write_text(json.dumps(manifest,indent=2))
(run/'config-snapshot.json').write_text(json.dumps(config,indent=2))
for name in ['expert-results-template.csv','sm-second-review-template.csv']:(run/name).write_bytes((Path(__file__).parent/name).read_bytes())
print(run)
