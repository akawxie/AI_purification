import os,json,csv,gzip,random,hashlib,statistics,collections,sys,copy,time,datetime
from pathlib import Path
R=Path(__file__).resolve().parent;APP=R.parents[1];SRC=R.parent/'catalog-v0.1'
os.environ['PURIFICATION_DATA_DIR']=str(R/'runtime')
sys.path.insert(0,str(SRC/'scripts'))
from xlsx_read import rows as xlsx_rows
from purification.chemistry import canonical,parent_structure,basic_properties,digest
from purification.predictor import enrich_properties
from purification.m2 import decide_m2,replay_m2
from rdkit import Chem,RDLogger
RDLogger.DisableLog('rdApp.*')
config=json.loads((APP/'config/m1.json').read_text());config['config_version_id']='CFG-'+digest(config)[:12]
(R/'config-snapshot.json').write_text(json.dumps(config,indent=2));other=copy.deepcopy(config);other.pop('config_version_id');other['description']='Synthetic replay only; logD [0.5,4.5], not calibrated';other['dictionaries']['thresholds']['logd_range']['value']=[.5,4.5];other['config_version_id']='CFG-'+digest(other)[:12]
(R/'replay-config.json').write_text(json.dumps(other,indent=2))
selection=sorted(random.Random(20261107).sample(range(1,80039),5000));(R/'smrt-selected-rows.json').write_text(json.dumps(selection))
STABILITY={k:'unknown' for k in ['acid','base','heat','light']}
files=[APP/'config/m1.json',*APP.glob('backend/purification/*.py'),*APP.glob('frontend/*'),*SRC.glob('raw/*.xlsx'),*SRC.glob('raw/kw-*.csv'),SRC/'raw/SMRT_dataset.csv',*SRC.glob('fixtures/*.json'),SRC/'results/smrt-full/records.jsonl.gz',Path(__file__),R/'plan.md']
(R/'manifest.json').write_text(json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'app_version':'0.2.0','config_id':config['config_version_id'],'sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}},indent=2))

def compute(smi):
 try:return enrich_properties(basic_properties(parent_structure(canonical(smi)),config),config)
 except Exception as e:return {'status':'E01','error':str(e)}

def evaluate(dataset,id,p,source,**kwargs):
 strict=decide_m2(p,STABILITY,config);sim=copy.deepcopy(p);simulated=p.get('status')=='estimated_review_required'
 if simulated:sim.update(status='estimated_reviewed',ready_for_m2=True)
 decision=decide_m2(sim,STABILITY,config)
 return {'dataset':dataset,'source_id':id,'source':source,'properties':p,'strict_status':strict['status'],'strict_error':strict['error_code'],
         'review_acknowledgement':'synthetic test acknowledgement, not human review' if simulated else 'not supplied',
         'decision':decision,'diagnostic_only':decision['status']!='ready','evidence':{'structure':'source metadata / resolved identity, unreviewed','pka_logd_tpsa':'derived prediction','stability':'placeholder unknown','review':'placeholder only on complete estimates'},**kwargs}

allrows=[];start=time.perf_counter()
for dataset in ['mc','kw','chi']:
 source=json.loads((SRC/f'fixtures/{dataset}.json').read_text())
 for x in source:
  rec=evaluate(dataset,x['id'],compute(x['smiles']),f'fixtures/{dataset}.json',name=x.get('name'),source_smiles=x['smiles'])
  allrows.append(rec)
 print(dataset,len(source),flush=True)
vl_res={x['source_id']:x for x in map(json.loads,(SRC/'results/vl.jsonl').read_text().splitlines())}
for x in json.loads((SRC/'fixtures/vl.json').read_text()):
 ref=vl_res[x['id']];p=compute(ref['parent_smiles']) if ref.get('parent_smiles') else {'status':'E01','error':'Baseline M1 name unresolved'}
 allrows.append(evaluate('vl',x['id'],p,'raw/vl-Summary.xlsx',name=x['name']))
print('vl',97,flush=True)
smrt_source=list(csv.DictReader((SRC/'raw/SMRT_dataset.csv').open(),delimiter=';'));selected=set(selection)
with gzip.open(SRC/'results/smrt-full/records.jsonl.gz','rt') as f:
 for line in f:
  x=json.loads(line)
  if x['row'] in selected:allrows.append(evaluate('smrt',x['row'],x.get('properties',{'status':'E01'}),'raw/SMRT_dataset.csv',source_rt=float(smrt_source[x['row']-1]['rt']),source_inchi=x['input_inchi']))
(R/'records.jsonl').write_text(''.join(json.dumps(x,allow_nan=False)+'\n' for x in allrows))
by={key:[x for x in allrows if x['dataset']==key] for key in ['mc','kw','chi','vl','smrt']}
index={key:{str(x['source_id']):x for x in xs} for key,xs in by.items()}
summary={'app_version':'0.2.0','config_id':config['config_version_id'],'source_rows':len(allrows),'coverage':{},'cases':{}}
for key,xs in by.items():
 summary['coverage'][key]={'n':len(xs),'strict_ready':sum(x['strict_status']=='ready' for x in xs),'ready_with_simulated_review':sum(x['decision']['status']=='ready' for x in xs),'errors':dict(collections.Counter(x['decision']['error_code'] or 'none' for x in xs)), 'diagnostic_line_available':sum('line' in x['decision']['diagnostics'] for x in xs),'risk_available':sum('risk_rule' in x['decision']['diagnostics'] for x in xs)}

def direction(records,case):
 counts={};disagreements=[]
 for x in records:
  d=x['decision']['diagnostics'];cls=d.get('compound_class','unavailable');delta=x['delta'];sgn='positive' if delta>0 else 'negative' if delta<0 else 'zero'
  bucket=counts.setdefault(cls,{'n':0,'positive':0,'negative':0,'zero':0,'direction_agree':0,'diagnostic_only':0});bucket['n']+=1;bucket[sgn]+=1;bucket['diagnostic_only']+=x['decision']['status']!='ready'
  expected='positive' if cls=='basic' else 'negative' if cls=='acidic' else None
  if expected==sgn:bucket['direction_agree']+=1
  if expected and expected!=sgn:disagreements.append({'source_id':x['source_id'],'name':x.get('name'),'delta':delta,'class':cls,'line_rule':d.get('line_rule'),'pka_sites':x['properties'].get('pka_sites'),'diagnostic_only':x['diagnostic_only']})
 (R/f'{case}-disagreements.json').write_text(json.dumps(disagreements,indent=2))
 return {'n_paired':len(records),'by_class':counts,'neutral_agreement':'NOT EVALUATED: no pre-agreed near-zero tolerance','interpretation':'Direction comparison, not exact-method screening validation; diagnostic-only records included explicitly.'}

# MC gradient conversion scenario; target-system t0/tD unavailable => absolute verdict NOT EVALUATED.
cm=xlsx_rows(SRC/'raw/mc-Dataset-23.xlsx');meta=xlsx_rows(SRC/'raw/mc-Dataset-23.xlsx',2)
grad=[(float(r[1]),float(r[3])) for r in meta if len(r)>3 and r[0]=='' and r[1] and r[3]];dead=float(next(r[1] for r in meta if r[0]=='Dead time (min)'))
mc_pairs=[];cmissing=0;cnomatch=0;cmatrix={a:{b:0 for b in ['early','moderate','late']} for a in ['C-a','C-b','C-c']}
for row in cm[1:]:
 if len(row)<10 or row[0] not in index['mc']:continue
 x=index['mc'][row[0]];d=x['decision']['diagnostics']
 if d.get('line')!='M01':cnomatch+=1;continue
 if 'risk_rule' not in d:cmissing+=1;continue
 try:rt=float(row[9])
 except ValueError:cmissing+=1;continue
 effective=rt-dead;be=None
 if effective<grad[0][0]:be=grad[0][1]
 for (a,ba),(b,bb) in zip(grad,grad[1:]):
  if a<=effective<=b:be=ba+(bb-ba)*(effective-a)/(b-a);break
 if be is None:cmissing+=1;continue
 # Do not turn wash/re-equilibration or >95%B into an in-gradient match.
 if not 5<=be<=95 or effective>35:cmissing+=1;continue
 ts=(be-5)/90*2;label='early' if ts<.8 else 'late' if ts>1.8 else 'moderate';cmatrix[d['risk_rule']][label]+=1
 mc_pairs.append({'source_id':row[0],'source_rt_min':rt,'source_t0':dead,'source_tD_assumed':0,'derived_B_pct':be,'target_t0_assumed':0,'target_tD_assumed':0,'scenario_rt_min':ts,'predicted':d['risk_rule'],'scenario_observed':label,'evidence':'derived under explicit unmeasured zero-offset assumptions; NOT EVALUATED absolute chemical verdict'})
(R/'MC-04-scenario.json').write_text(json.dumps(mc_pairs,indent=2));summary['cases']['MC-04']={'confusion_table_scenario_only':cmatrix,'scenario_n':len(mc_pairs),'line_unmatched':cnomatch,'missing_or_unsupported_conversion':cmissing,'strict_verdict':'NOT EVALUATED: target-system t0/tD absent; source formic-acid HSS-T3 is not C01/TFA','source_dead_time':dead,'source_gradient':grad}
changes=[]
for x in by['mc']:
 p=copy.deepcopy(x['properties'])
 if p.get('status')=='estimated_review_required':p.update(status='estimated_reviewed',ready_for_m2=True)
 comparison=replay_m2(p,STABILITY,config,other)
 if comparison['changed']:changes.append({'source_id':x['source_id'],**comparison})
(R/'MC-07-changes.json').write_text(json.dumps(changes,indent=2));summary['cases']['MC-07']={'tested':343,'changed':len(changes),'not_tuned':True,'production_config_published':False}
# KW paired highest-score records.
kwbest={}
for i,row in enumerate(csv.DictReader((SRC/'raw/kw-1-X_Bridge_Shield_C18_5cm.csv').open()),2):
 if row['Mod']!='ACN' or float(row['tg'])!=30 or float(row['Temp'])!=25 or float(row['pHs']) not in [2.5,10.5]:continue
 k=(row['METID'],row['EXPID']);score=float(row['Score'])
 if k not in kwbest or score>float(kwbest[k]['Score']):kwbest[k]={**row,'source_row':i}
kwpair={}
for x in kwbest.values():kwpair.setdefault(x['METID'],{})[float(x['pHs'])]=x
kws=[]
for id,pair in kwpair.items():
 if 2.5 not in pair or 10.5 not in pair or id not in index['kw']:continue
 lo,hi=pair[2.5],pair[10.5];x=copy.deepcopy(index['kw'][id]);x.update(delta=float(hi['RT'])-float(lo['RT']),rt_low=float(lo['RT']),rt_high=float(hi['RT']),low_record=lo,high_record=hi);kws.append(x)
(R/'KW-pairs.json').write_text(json.dumps(kws,indent=2));summary['cases']['KW-02']=direction(kws,'KW-02')
kwearly={x['source_id'] for x in sorted(kws,key=lambda x:(x['rt_high'],x['source_id']))[:max(1,len(kws)//4)]};ca=[x for x in kws if x['decision']['diagnostics'].get('line')=='M02' and x['decision']['diagnostics'].get('risk_rule')=='C-a']
summary['cases']['KW-03']={'paired':len(kws),'M02_Ca':len(ca),'in_earliest_quartile':sum(x['source_id'] in kwearly for x in ca),'fraction':sum(x['source_id'] in kwearly for x in ca)/len(ca) if ca else None,'verdict':'Descriptive rank only; missing logD cases excluded explicitly'}
summary['cases']['KW-05']={'verdict':'NOT EVALUATED: M3 unavailable and no exact C01/TFA/ammonia fixture or target t0/dwell; no saved-attempt claim'}
# CHI observed differences; no invented logD for its partial property sets.
chis=[]
for src in json.loads((SRC/'fixtures/chi.json').read_text()):
 low='2.0' if '2.0' in src['medians'] else '2.6';x=copy.deepcopy(index['chi'][src['id']]);x.update(delta=src['medians']['10.5']-src['medians'][low],chi_low=src['medians'][low],chi_high=src['medians']['10.5'],low_ph=float(low),activity_ids=src['activity_ids']);chis.append(x)
(R/'CHI-pairs.json').write_text(json.dumps(chis,indent=2));summary['cases']['CHI-02']=direction(chis,'CHI-02')
summary['cases']['CHI-03']={'verdict':'NOT EVALUATED: incomplete actionable property sets, target t0/dwell unavailable, M3/peak-shape evaluation unavailable','paired':len(chis)}
summary['cases']['CHI-04']={'verdict':'NOT EVALUATED: no threshold calibration requested or performed; no holdout improvement claim'}
# VL observed corrected RT, recorded measured pH, same system and gradient.
vl=xlsx_rows(SRC/'raw/vl-Summary.xlsx');groups={}
for row in vl[1:]:
 if len(row)!=len(vl[0]):continue
 x=dict(zip(vl[0],row))
 if x['gradient_time']!='20' or x['pH_target'] not in ['2','8'] or x['system']!='System 1':continue
 groups.setdefault((x['compound'],x['pH_target']),[]).append(x)
vls=[]
for x0 in by['vl']:
 name=x0['name'];low=groups.get((name,'2'),[]);high=groups.get((name,'8'),[])
 if not low or not high:continue
 try:l=statistics.median(float(x['retention_time_corrected']) for x in low);h=statistics.median(float(x['retention_time_corrected']) for x in high)
 except ValueError:continue
 x=copy.deepcopy(x0);base=x['properties'].get('strongest_base_pka');x.update(delta=h-l,rt_low=l,rt_high=h,low_ph_measured=sorted({float(a['pH_measured']) for a in low}),high_ph_measured=sorted({float(a['pH_measured']) for a in high}),high_pka_base_separate=base is not None and base>9);vls.append(x)
(R/'VL-pairs.json').write_text(json.dumps(vls,indent=2));summary['cases']['VL-03']=direction([x for x in vls if not x['high_pka_base_separate']],'VL-03');summary['cases']['VL-03']['bases_above_pka9_separate']=[{'source_id':x['source_id'],'name':x['name'],'delta':x['delta'],'base_pka':x['properties']['strongest_base_pka']} for x in vls if x['high_pka_base_separate']]
summary['cases']['VL-02']=[{'name':x['name'],'source_id':x['source_id'],'delta':x['delta'],'rt_low':x['rt_low'],'rt_high':x['rt_high'],'diagnostics':x['decision']['diagnostics'],'actionable':x['decision']['status']=='ready'} for x in vls if x['name'].lower() in ['uracil','3-cyanopyridine','ibuprofen']]
summary['cases']['SM-01']={'verdict':'NOT EVALUATED: downloaded manuscript contains fitted limiting-form retention parameters, not observed paired pH~3/~11 RT; independent transcription review outstanding','available_compounds':66}
# SMRT exact 5k rank case.
xs=by['smrt'];earliest={x['source_id'] for x in sorted(xs,key=lambda x:(x['source_rt'],x['source_id']))[:500]};early=[x for x in xs if x['decision']['diagnostics'].get('risk_rule')=='C-a'];eligible=[x for x in xs if 'risk_rule' in x['decision']['diagnostics']]
n=sum(x['source_id'] in earliest for x in early);eligiblebase=sum(x['source_id'] in earliest for x in eligible)/len(eligible) if eligible else None
summary['cases']['SMRT-02']={'n':len(xs),'seed':20261107,'earliest_n':500,'risk_evaluable':len(eligible),'C_a_n':len(early),'C_a_in_earliest':n,'C_a_early_fraction':n/len(early) if early else None,'enrichment_vs_population_decile':(n/len(early))/.1 if early else None,'eligible_cohort_early_fraction':eligiblebase,'diagnostic_warning':'Source one method cannot validate acid/base choice. Coverage is selected by property availability; no accuracy claim on excluded rows.'}
summary['wall_seconds']=time.perf_counter()-start
(R/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2),flush=True)
