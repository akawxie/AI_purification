from pathlib import Path
import hashlib,json,datetime,platform,subprocess
r=Path(__file__).resolve().parents[3]; e=r/'evaluation/catalog-v0.1'
files=sorted([*r.glob('backend/purification/*.py'),*r.glob('frontend/*'),r/'config/m1.json',r/'requirements.lock',*r.glob('*.docx'),*r.glob('vendor/MolGpKa/models/*.pth')])
manifest={str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}
payload={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'platform':platform.platform(),'files':manifest,'code_snapshot_sha256':hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest(),'reviewer':'Codex automated evaluation; no independent human chemical review','python_packages':subprocess.check_output([str(r/'.venv/bin/python'),'-m','pip','freeze'],text=True) if False else (r/'requirements.lock').read_text()}
(e/'baseline.json').write_text(json.dumps(payload,indent=2)); print(payload['code_snapshot_sha256'])
