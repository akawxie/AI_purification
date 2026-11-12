"""Reviewed M6 optimization and M7 simulated production/delivery ledger.

Masses and failure diagnoses are explicit operator observations, never inferred
from UV area. M5 owns dispatch and per-tube purity; this module never calls hardware.
"""
from copy import deepcopy
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import Field
from .models import Model, RevisionRequest
from .storage import identifier, now
from .rule_catalog import module_rules
from .m5_report import table, text

RULES = {'version': 'm6-1.0', 'max_rounds': 2}

class Mass(Model):
    tube_id: str
    recovered_mg: float = Field(ge=0, le=1e9)

class Review(RevisionRequest):
    session_id: str
    masses: list[Mass] = Field(max_length=100)
    diagnosis: Literal['none','edge_impurities','overload','coelution','low_recovery','degradation','rt_drift','unknown'] = 'none'
    evidence_note: str = Field(min_length=1, max_length=2000)
    measurements_confirmed: Literal[True]

class Continue(RevisionRequest):
    parameters_reviewed: Literal[True]
    collector_delay_min: float | None = Field(default=None, ge=0, le=10)
    mz_window: float | None = Field(default=None, gt=0, le=2)
    intensity_threshold: float | None = Field(default=None, ge=0, le=1e12)

class Pool(RevisionRequest):
    tube_ids: list[str] = Field(min_length=1)
    vessel: str = Field(min_length=1, max_length=100)
    transfer_confirmed: Literal[True]

class Deliver(RevisionRequest):
    dry_mass_mg: float = Field(gt=0, le=1e9)
    drying_method: Literal['rotary_evaporation','freeze_drying']
    salt_form: str = Field(min_length=1, max_length=100)
    salt_conversion_confirmed: bool = False
    evidence_note: str = Field(min_length=1, max_length=2000)
    drying_and_weighing_confirmed: Literal[True]

class M6Service:
    def __init__(self, store, m5, actor):
        self.store, self.m5, self.actor = store, m5, actor

    def ledger(self, sid):
        sample = self.store.get(sid)
        previous = [d['output'] for d in sample['decisions'] if d['module'] in ['M6','M7']]
        return deepcopy(previous[-1]) if previous else {'id':'WORKFLOW-'+sid, 'mock':True,
            'status':'awaiting_review', 'rounds':0, 'reviews':[], 'qualified':{}, 'secondary':[],
            'locked_method':None, 'no_pass_streak':0, 'rules':module_rules(self.store.config(sample['config_id']), 'M6', RULES)}

    def response(self, sid):
        sample = self.store.get(sid); ledger = self.ledger(sid); session = self.m5.current(sid)
        ledger['qualified_mass_mg'] = sum(v['recovered_mg'] for v in ledger['qualified'].values())
        return {'sample':sample, 'workflow':ledger, 'm5':session,
                'remaining_crude_mg':sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.m5.history(sid))}

    def save(self, db, sid, sample, ledger, action, reason, module='M6', error=None):
        ledger.update(last_action=action, reason=reason, updated_at=now(), recorded_by=self.actor())
        self.store.decision(db,sid,sample['config_id'],action,reason,ledger,error=error,module=module,
            rule_ids=[error or action],input_refs={'session_id':ledger.get('session_id')},engine_version=RULES['version'])

    def review(self, sid, req):
        sample=self.store.get(sid); session=self.m5.current(sid); w=self.ledger(sid)
        if sample['state']!='EVALUATING' or not session or session['status']!='complete' or session['id']!=req.session_id or req.session_id in [r['session_id'] for r in w['reviews']]:
            raise HTTPException(409,'Review the current completed M5 session once.')
        fractions=session['fractions']; passing={k for k,f in fractions.items() if f['verdict']['status']=='pass'}
        if any(f['verdict']['status'] in ['pending','retest'] for f in fractions.values()):raise HTTPException(409,'Finish all purity retests first.')
        masses={m.tube_id:m.recovered_mg for m in req.masses}
        if len(masses)!=len(req.masses) or set(masses)!=passing:
            raise HTTPException(422,'Record measured recovered mass exactly once for every passing tube; exclude all other tubes.')
        recovered=sum(masses.values());load=session['load']['load_mg']
        if recovered>load+1e-9:raise HTTPException(422,'Recovered target mass cannot exceed the injected crude mass.')
        expected=load*session['plan']['calc_trace']['area_pct']/100*session['plan']['calc_trace']['recovery_fraction']
        bad=[k for k in fractions if k not in passing]
        uncertain=any(f['verdict']['status']=='indeterminate' for f in fractions.values())
        ordered=sorted(fractions,key=lambda k:fractions[k]['t_start_min'])
        edge_ok=bool(passing) and all(k in [ordered[0],ordered[-1]] for k in bad) and not uncertain
        if req.diagnosis=='edge_impurities' and (not bad or not edge_ok):raise HTTPException(422,'Edge-impurity routing requires passing inner fractions and only failed boundary tubes.')
        if req.diagnosis in ['overload','coelution'] and passing:raise HTTPException(422,'This diagnosis requires all tubes to fail.')
        w['session_id']=session['id'];w['plan_id']=session['plan_id']
        w['reviews'].append({**req.model_dump(exclude={'expected_revision'}),'expected_recovery_mg':expected,
            'recovered_mg':recovered,'load_mg':load,'created_at':now(),'actor':self.actor()})
        w['no_pass_streak']=0 if passing else w['no_pass_streak']+1
        action='MANUAL_REVIEW';reason='Evidence needs manual review.';error=None;state='EVALUATING'
        good=bool(passing) and not uncertain and (not bad or req.diagnosis=='edge_impurities') and recovered+1e-9>=expected
        if req.diagnosis=='degradation':action='ESCALATE';error='E11';reason='Reported degradation requires manual review.'
        elif req.diagnosis=='rt_drift' or (w['locked_method'] and w['no_pass_streak']>=2):action='ESCALATE';error='E12';reason='Production drift or two consecutive injections without passing tubes.'
        elif uncertain:reason='Indeterminate tubes remain isolated; review their evidence manually.'
        elif w['locked_method']:
            if session['plan']['method']!=w['locked_method']['method'] or load!=w['locked_method']['load_mg'] or session['collection']!=w['locked_method']['collection'] or session['purity_method']!=w['locked_method']['purity_method']:
                action='ESCALATE';error='M7_METHOD_MISMATCH';reason='Production no longer matches the locked method.'
            else:action='PRODUCE';reason='Production injection reviewed; keep nonpassing tubes separate.'
        elif session['load']['run_kind']=='qualify_full' and bad:
            action='QUALIFY_HALF';reason='Full-load qualification failed; test 50% nominal load before locking.'
        elif good and req.diagnosis in ['none','edge_impurities']:
            if session['load']['low_load']:action='QUALIFY_FULL';reason='First injection passed. Qualify the full nominal load before locking.'
            else:action='READY_TO_LOCK';reason='Load qualified; review and lock the method.'
        elif req.diagnosis=='overload':action='REDUCE_LOAD';reason='Reviewed overload: halve the current load and repeat B/C.'
        elif req.diagnosis=='coelution':
            action='SWITCH_SELECTIVITY' if any(r['diagnosis']=='coelution' for r in w['reviews'][:-1]) else 'HALVE_GRADIENT'
            reason='Return to A for the next selectivity.' if action=='SWITCH_SELECTIVITY' else 'Halve focused gradient slope and verify on A.'
        elif passing and (recovered+1e-9<expected or req.diagnosis=='low_recovery'):
            action='REVIEW_COLLECTION';reason='Review collection delay, target ions, threshold and solubility before repeating B/C.'
        optimization=action in ['REDUCE_LOAD','HALVE_GRADIENT','SWITCH_SELECTIVITY','REVIEW_COLLECTION']
        if optimization:
            if w['rounds']>=w['rules']['max_rounds']:action='ESCALATE';error='E08';reason='Optimization round limit reached.'
            else:w['rounds']+=1
        if action=='MANUAL_REVIEW':action='ESCALATE';error='M6_DATA_REVIEW'
        # Only accepted reviews contribute to the delivery ledger. Degradation,
        # drift and ambiguous evidence cannot qualify material for pooling.
        if action!='ESCALATE':
            for k,mass in masses.items():
                f=fractions[k]
                w['qualified'][k]={'tube_id':k,'session_id':session['id'],'source_run_id':f['source_run_id'],
                    'rack':f['rack'],'position':f['position'],'recovered_mg':mass,'purity_pct':f['verdict']['minimum_purity_pct']}
            w['secondary'].extend(k for k in bad if k not in w['secondary'])
        w.update(status=action.lower(), error_code=error)
        if error:state='ESCALATED'
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING')
            db.execute('UPDATE samples SET state=? WHERE id=?',(state,sid))
            self.save(db,sid,sample,w,action,reason)
        return self.response(sid)

    def next_b(self, db, sid, old, load, kind, collection=None):
        s=deepcopy(old)
        for k in ['pending_request','active_run','source_run_id','last_decision','pending_task']:s.pop(k,None)
        s.update(id=identifier('M5'),status='awaiting_b',load={'load_mg':load,'run_kind':kind,'low_load':False},
                 reserved_crude_mg=0,no_collection_retries=0,runs=[],fractions={},pending_items=[],parent_session_id=old['id'])
        if collection is not None:s['collection']=collection
        self.m5.task(db,sid,s,'prepare_and_load_B',[]);self.m5.persist(db,sid,s)
        db.execute("UPDATE samples SET state='PREP_PLANNED' WHERE id=?",(sid,))
        return s

    def next_a(self, db, sid, sample, action):
        from .m3 import focused
        from .m2 import compatible
        m3=self.m5.m4.m3; old=m3.get(sid);s=deepcopy(old);ctx=s['context'];config=self.store.config(sample['config_id'])
        archived=deepcopy(old);history=archived.pop('previous_sessions',[])
        s.update(id=identifier('M3'),status='awaiting_load',previous_sessions=history+[archived])
        for k in ['active_run','pending_request','last_run','last_decision']:s.pop(k,None)
        if action=='HALVE_GRADIENT':
            # Recompute from the original screening method and RT; preserve wash/equilibration duration.
            plan=self.m5.current(sid)['plan']
            source_id=plan['source']['screening_run_id']
            source=next(d['output']['run'] for d in reversed(sample['decisions'])
                if d['module']=='M3' and d['output'].get('run',{}).get('run_id')==source_id)
            from .m3 import target
            peak,_=target(source['result'],old['timing']['uv_ms_delay_min'],old['rules'])
            rt=peak['rt_min'];screen=deepcopy(source['request']['method'])
            s['screen_method']=screen
            f=focused(rt,screen,s['timing'],s['rules'],halve=ctx.get('halving',0)+1)
            ctx.update(run_kind='focused_verify',focused=f,screen_rt=rt,halving=ctx.get('halving',0)+1)
            s['method']['gradient']=f['gradient'];s['method']['method_kind']='focused_verify';state='FOCUSING'
        else:
            candidates=sample['m2_decision']['output'].get('candidates',[])
            cols={c['column_id']:c for c in config['dictionaries']['columns']}
            candidate=next((c for c in candidates if not any(t['column_id']==c['column_id'] and t['line']==c['line'] for t in ctx['tried'])
                and sample['registration']['stability']['acid' if c['line']=='M01' else 'base']!='sensitive'
                and compatible(cols[c['column_id']],{'ph':2 if c['line']=='M01' else 10.5},c['line'])),None)
            if len(ctx['tried'])>=s['rules']['max_conditions'] or not candidate:return False
            cond={k:candidate[k] for k in ['column_id','line']};col=cols[cond['column_id']]
            ctx.update(condition=cond,run_kind='screening',reinject=0,wash=0,halving=0,saturation=0,injection_uL=5)
            ctx['tried'].append(cond);ctx.pop('focused',None);ctx.pop('screen_rt',None);s.pop('focused',None)
            s['method']=deepcopy(s['screen_method']);s['method'].update(column_id=cond['column_id'],column={'name':col['name'],**col['analytical_dimensions']},mobile_phase_id=cond['line'])
            # Save the new screening method so later focused calculations use this condition.
            s['screen_method']=deepcopy(s['method']);state='SCREENING'
        m3.persist(db,sid,s);db.execute('UPDATE samples SET state=? WHERE id=?',(state,sid));return True

    def advance(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid);old=self.m5.current(sid);action=w.get('last_action')
        if sample['state']!='EVALUATING' or not old or old['id']!=w.get('session_id'):raise HTTPException(409,'Reload the evaluated session.')
        allowed=['QUALIFY_FULL','QUALIFY_HALF','REDUCE_LOAD','REVIEW_COLLECTION','HALVE_GRADIENT','SWITCH_SELECTIVITY','PRODUCE']
        if action not in allowed:raise HTTPException(409,'No next injection is available.')
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING')
            if action in ['HALVE_GRADIENT','SWITCH_SELECTIVITY']:
                if not self.next_a(db,sid,sample,action):
                    w.update(status='escalate',error_code='E08');db.execute("UPDATE samples SET state='ESCALATED' WHERE id=?",(sid,))
                    self.save(db,sid,sample,w,'ESCALATE','No unused permitted screening condition remains.',error='E08')
                else:
                    w['status']='awaiting_a';self.save(db,sid,sample,w,'RETURN_A','Confirm a new A run, then recalculate M4 and repeat M5.')
            else:
                load={'QUALIFY_FULL':old['plan']['load_mg'],'QUALIFY_HALF':old['plan']['load_mg']*.5,'REDUCE_LOAD':old['load']['load_mg']*.5}.get(action,old['load']['load_mg'])
                collection=deepcopy(old['collection'])
                if action=='PRODUCE':
                    if sum(f['recovered_mg'] for f in w['qualified'].values())>=sample['registration']['deliver_mg']:raise HTTPException(409,'Delivery target reached; pool the qualified tubes.')
                    load=w['locked_method']['load_mg'];collection=deepcopy(w['locked_method']['collection'])
                elif action=='REVIEW_COLLECTION':
                    for key in ['collector_delay_min','mz_window','intensity_threshold']:
                        if key in req.model_fields_set:
                            value=getattr(req,key)
                            if key!='intensity_threshold' and value is None:raise HTTPException(422,'Delay and m/z window cannot be null.')
                            collection[key]=value
                remaining=sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.m5.history(sid))
                if remaining+1e-9<load:
                    w.update(status='escalate',error_code='E09');db.execute("UPDATE samples SET state='ESCALATED' WHERE id=?",(sid,))
                    self.save(db,sid,sample,w,'ESCALATE','Insufficient unreserved crude for the next confirmed load.',error='E09')
                else:
                    s=self.next_b(db,sid,old,load,action.lower(),collection)
                    w.update(status='awaiting_b',next_session_id=s['id'])
                    self.save(db,sid,sample,w,'RETURN_B','Next B/C cycle created; preparation and transfer confirmations remain required.',module='M7' if action in ['PRODUCE','QUALIFY_FULL','QUALIFY_HALF'] else 'M6')
        return self.response(sid)

    def lock(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid);s=self.m5.current(sid)
        if sample['state']!='EVALUATING' or w.get('last_action')!='READY_TO_LOCK' or not s or s['id']!=w.get('session_id') or w['locked_method']:raise HTTPException(409,'Qualify a current load before locking.')
        w['locked_method']={'id':identifier('METHOD'),'method':deepcopy(s['plan']['method']),'load_mg':s['load']['load_mg'],
            'collection':deepcopy(s['collection']),'purity_method':deepcopy(s['purity_method']),'locked_at':now(),'locked_by':self.actor(),'source_session_id':s['id']}
        w['status']='produce'
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING');self.save(db,sid,sample,w,'PRODUCE','Method locked. Repeat B/C until measured qualified mass reaches the delivery target.',module='M7')
        return self.response(sid)

    def pool(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid)
        if sample['state']!='EVALUATING' or not w['locked_method'] or w.get('last_action')!='PRODUCE':raise HTTPException(409,'Finish and review production before pooling.')
        if len(set(req.tube_ids))!=len(req.tube_ids) or any(k not in w['qualified'] for k in req.tube_ids):raise HTTPException(422,'Pool only unique qualified tubes from the ledger.')
        mass=sum(w['qualified'][k]['recovered_mg'] for k in req.tube_ids)
        if mass<sample['registration']['deliver_mg']:raise HTTPException(422,'Selected qualified mass is below the delivery target.')
        w.update(status='pooled',pool={'tube_ids':req.tube_ids,'vessel':req.vessel,'mass_mg':mass,'confirmed_by':self.actor(),'at':now()})
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING');db.execute("UPDATE samples SET state='DRYING' WHERE id=?",(sid,))
            self.save(db,sid,sample,w,'POOL','Recorded manual pooling of qualified tubes only.',module='M7')
        return self.response(sid)

    def deliver(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid);reg=sample['registration']
        if sample['state']!='DRYING' or w['status']!='pooled':raise HTTPException(409,'Confirm pooling before recording delivery.')
        expected='rotary_evaporation' if reg['stability']['heat']=='stable' else 'freeze_drying'
        if req.drying_method!=expected:raise HTTPException(422,'Use rotary evaporation only for heat-stable samples; otherwise use freeze drying in this simulation.')
        if req.dry_mass_mg<reg['deliver_mg'] or req.dry_mass_mg>w['pool']['mass_mg']+1e-9:raise HTTPException(422,'Dry mass must meet the delivery target and cannot exceed the pooled measured mass.')
        if req.salt_form!=reg['salt_form']:raise HTTPException(422,'Delivered salt form must match registration.')
        if w['locked_method']['method']['mobile_phase_id']=='M01' and 'tfa' not in req.salt_form.lower() and not req.salt_conversion_confirmed:raise HTTPException(422,'Confirm salt conversion from the acidic TFA line to the requested form.')
        w.update(status='delivered',delivery={**req.model_dump(exclude={'expected_revision'}),'recorded_by':self.actor(),'at':now()})
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'DRYING');db.execute("UPDATE samples SET state='COMPLETED' WHERE id=?",(sid,))
            self.save(db,sid,sample,w,'DELIVER','Simulated delivery recorded with source tube purity evidence. No real customer certificate issued.',module='M7')
        return self.response(sid)

    def report(self,sid):
        v=self.response(sid);w=v['workflow'];s=v['sample']
        body=table(['Sample','Status','Qualified mass (mg)','Optimization rounds'],[[sid,w['status'],w['qualified_mass_mg'],w['rounds']]])
        body+=table(['Tube','Session','Rack / position','Recovered mg','Minimum purity %'],[[f['tube_id'],f['session_id'],f'{f["rack"]} / {f["position"]}',f['recovered_mg'],f['purity_pct']] for f in w['qualified'].values()])
        body+=table(['Session','Diagnosis','Evidence note','Expected mg (proxy)','Measured passing mg'],[[r['session_id'],r['diagnosis'],r['evidence_note'],r['expected_recovery_mg'],r['recovered_mg']] for r in w['reviews']])
        body+=f'<h2>Locked method, pooling and delivery</h2><pre>{text({k:w.get(k) for k in ["locked_method","pool","delivery"]})}</pre>'
        body+='<h2>Source purity reports</h2>'
        for session in self.m5.history(sid):
            body+=f'<p><a href="/api/samples/{text(sid)}/m5/sessions/{text(session["id"])}/report">{text(session["id"])}</a></p>'
        return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Simulated production report</title><style>body{font:15px system-ui;margin:24px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere}.table-wrap{overflow:auto}</style><h1>SIMULATED production and delivery</h1><p>Software verification only. Operator-entered masses are not instrument measurements. Purity data are synthetic; no customer chromatograms or certification.</p>'+body+'</html>'

    def router(self):
        r=APIRouter()
        @r.get('/api/samples/{sid}/m6')
        def get(sid:str):return self.response(sid)
        @r.post('/api/samples/{sid}/m6/review')
        def review(sid:str,req:Review):return self.review(sid,req)
        @r.post('/api/samples/{sid}/m6/advance')
        def advance(sid:str,req:Continue):return self.advance(sid,req)
        @r.post('/api/samples/{sid}/m7/lock')
        def lock(sid:str,req:RevisionRequest):return self.lock(sid,req)
        @r.post('/api/samples/{sid}/m7/pool')
        def pool(sid:str,req:Pool):return self.pool(sid,req)
        @r.post('/api/samples/{sid}/m7/deliver')
        def deliver(sid:str,req:Deliver):return self.deliver(sid,req)
        @r.get('/api/samples/{sid}/m7/report',response_class=HTMLResponse)
        def report(sid:str):return HTMLResponse(self.report(sid),headers={'Cache-Control':'no-store'})
        return r
