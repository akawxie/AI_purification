import gzip,json,collections,csv,hashlib,sqlite3
from pathlib import Path
R=Path(__file__).resolve().parents[1];dest=R/'results/smrt-full';counts=collections.Counter();reasons=collections.Counter();checks=collections.Counter();examples={};seen=set();duplicates=0;reg_errors=0;ready=0;split=collections.Counter();largest=[]
with gzip.open(dest/'records.jsonl.gz','rt') as f:
 for line in f:
  x=json.loads(line);counts[x['outcome']]+=1;split[x['split']]+=1;reg_errors+='registration_error' in x
  if x['input_inchi'] in seen:duplicates+=1
  seen.add(x['input_inchi'])
  p=x.get('properties',{});ready+=bool(p.get('ready_for_m2'))
  if x['outcome']=='E01_BLOCKED':
   reason='E01: '+'; '.join(c['message'] for c in x['checks'] if c['status']=='fail')
   checks[reason]+=1
  elif p.get('validation_flags'):reason='E02: pKa sanity flags'
  elif p.get('pka_sites') is None:reason='E02: prediction unavailable/outside chemistry'
  elif len(p['pka_sites'])==0:reason='E02: zero detected sites'
  elif len(p['pka_sites'])>1:reason='E02: multiple microscopic sites'
  else:reason='estimated complete; explicit review required'
  reasons[reason]+=1;examples.setdefault(reason,x)
  largest.append((p.get('molecular_weight',0),x['row'],x['pubchem']))
registered=0;confirmed=0
for db in dest.glob('registrations-*.sqlite3'):
 with sqlite3.connect(db) as c:
  registered+=c.execute('select count(*) from samples').fetchone()[0];confirmed+=c.execute("select count(*) from samples where state!='REGISTERED'").fetchone()[0]
summary={'rows':sum(counts.values()),'outcomes':dict(counts),'reasons':dict(reasons),'e01_reasons':dict(checks),'registered_in_sqlite':registered,'registration_errors':reg_errors,'nonregistered_states':confirmed,'ready_for_m2':ready,'unique_inchi':len(seen),'duplicate_inchi_rows':duplicates,'split_counts':dict(split),'largest_mw':sorted(largest,reverse=True)[:10]}
(R/'results/smrt-analysis.json').write_text(json.dumps(summary,indent=2));(R/'results/smrt-edge-examples.json').write_text(json.dumps(list(examples.values()),indent=2));print(json.dumps(summary,indent=2))
