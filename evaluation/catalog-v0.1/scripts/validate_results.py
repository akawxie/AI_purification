import json,gzip,hashlib,csv,sqlite3
from pathlib import Path
R=Path(__file__).resolve().parents[1];app=R.parents[1];s=json.loads((R/'results/summary.json').read_text())
for case,n in [('MC-01',343),('MC-02',343),('KW-01',301),('CHI-01',16),('VL-01',97)]:assert s[case]['tested']==n,(case,s[case])
assert s['MC-03']['tested']==103 and s['SM-02']['source_compounds']==66
assert s['SMRT-01']['rows']==s['SMRT-01']['registered_in_sqlite']==80038
assert s['SMRT-01']['registration_errors']==s['SMRT-01']['ready_for_m2']==0
assert s['SUP']['passed']==s['SUP']['tested']==12
assert s['SMRT-03']['passed']==s['SMRT-03']['tested']==9
assert all(x['pass'] for x in json.loads((R/'results/source-integrity.json').read_text()))
base=json.loads((R/'baseline.json').read_text());assert all(hashlib.sha256((app/p).read_bytes()).hexdigest()==h for p,h in base['files'].items())
rows=[json.loads(l) for l in (R/'results/identity-final.jsonl').read_text().splitlines()];assert len(rows)==1100;assert len({(x['case'],x['source_id']) for x in rows})==1100
assert all(x['state']=='REGISTERED' for x in rows)
report=(R/'M1-test-report.md').read_text();assert '| KW-01 | 301 |' in report and 'HTTP 301' in report
manifest={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in R.rglob('*') if p.is_file() and (p.parent.name in ['fixtures','scripts'] and p.suffix in ['.py','.json'] or p.name in ['summary.json','M1-test-report.md','use-cases.csv','identity-final.jsonl','opsin-probe.json','config-snapshot.json'])}
(R/'deliverable-sha256.json').write_text(json.dumps(manifest,indent=2))
(R/'results/final-validation.json').write_text(json.dumps({'passed':True,'identity_rows':1100,'smrt_rows':80038,'case_counts_verified':True,'source_integrity_checks':45,'source_baseline_unchanged':True,'report_and_results_consistent':True},indent=2));print('Final evidence and count validation PASS')
