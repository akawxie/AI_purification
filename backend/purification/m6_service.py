"""M6 optimization and M7 simulated production/delivery ledger.

M6 uses a deliberately low-confidence planning estimate derived from the
registered concentration, actual injection volume, saved content/recovery
assumptions, fraction volume and final purity chromatograms. The first M5
cycle combines qualification and production, so accepted material contributes
to the M7 delivery ledger immediately.
"""
from copy import deepcopy
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import Field
from .models import RevisionRequest
from .storage import identifier, now
from .rule_catalog import module_rules
from .m5_report import table, text
from .m5 import RULES as M5_RULES, select_load
from .load_policy import hard_load_limits, reviewed_load_ceiling

RULES = {'version': 'm6-1.5', 'max_rounds': 2}
LOAD_POLICY_VERSION = 'dictionary-each-production-2'

class Review(RevisionRequest):
    session_id: str
    diagnosis: Literal['none','edge_impurities','overload','coelution','low_recovery','degradation','rt_drift','unknown'] = 'none'
    evidence_note: str = Field(default='Automated low-confidence plan estimate reviewed with fraction purity evidence.', min_length=1, max_length=2000)
    estimate_reviewed: Literal[True]

class Continue(RevisionRequest):
    parameters_reviewed: Literal[True]
    collector_delay_min: float | None = Field(default=None, ge=0, le=10)
    mz_window: float | None = Field(default=None, gt=0, le=2)
    intensity_threshold: float | None = Field(default=None, ge=0, le=1e12)

class ReplanLoad(RevisionRequest):
    parameters_reviewed: Literal[True]
    change_reason: str = Field(min_length=1,max_length=500)
    max_injection_uL: float | None = Field(default=None,gt=0,le=1e6)
    use_current_dictionary: bool = False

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
        ledger['qualified_mass_mg'] = sum(self.mass_value(v) for v in ledger['qualified'].values())
        ledger['production_plan_available'] = bool(session and not ledger['locked_method']
            and ledger.get('last_action') in ['READY_FOR_PRODUCTION','READY_TO_LOCK']
            and not session['load'].get('requires_qualification')
            and ledger['qualified_mass_mg']+1e-9<sample['registration']['deliver_mg'])
        estimate = self.estimate(session) if session and session['status']=='complete' else None
        if estimate is not None:
            passing = {tube_id for tube_id, fraction in session['fractions'].items()
                       if fraction['verdict']['status']=='pass'}
            estimated = {fraction['tube_id'] for fraction in estimate['fractions']}
            if estimated != passing:
                raise HTTPException(500, 'M6 estimate is inconsistent with the completed M5 passing fractions.')
        return {'contract_version':RULES['version'], 'sample':sample, 'workflow':ledger, 'm5':session,
                'mass_accounting':self.mass_accounting(sid,ledger),
                'mass_estimate':estimate,
                'remaining_crude_mg':sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.m5.history(sid))}

    @staticmethod
    def mass_value(item):
        """Read the v1.1 estimate while keeping saved v1.0 ledgers readable."""
        return item.get('estimated_target_mg', item.get('recovered_mg', 0))

    def mass_accounting(self,sid,ledger):
        """Read saved B requests and accepted ledger values without rewriting history."""
        sessions={s['id']:s for s in self.m5.history(sid)}
        rows=[];cumulative=0
        for review in ledger['reviews']:
            s=sessions.get(review['session_id'],{})
            candidates=[r for r in s.get('runs',[]) if r.get('accepted') and r.get('request',{}).get('instrument')=='B']
            run=next((r for r in candidates if r.get('submitted_run_id')==s.get('source_run_id')),candidates[-1] if candidates else {})
            payload=run.get('request',{}).get('payload',{})
            estimate=review.get('mass_estimate',{})
            volume=payload.get('injection_mL',estimate.get('injection_volume_mL'))
            concentration=payload.get('conc_mg_mL',estimate.get('registered_total_concentration_mg_mL'))
            accepted=sum(self.mass_value(f) for f in ledger['qualified'].values() if f.get('session_id')==review['session_id'])
            cumulative+=accepted
            rows.append({'session_id':review['session_id'],'source_run_id':run.get('submitted_run_id',s.get('source_run_id')),
                'run_phase':review.get('run_phase','legacy'),'injection_uL':volume*1000 if volume is not None else None,
                'injected_total_mass_mg':volume*concentration if volume is not None and concentration is not None else review.get('load_mg'),
                'expected_target_mg':estimate.get('expected_target_mg',review.get('expected_recovery_mg')),
                'accepted_target_mg':accepted,'cumulative_target_mg':cumulative})
        total=sum(self.mass_value(f) for f in ledger['qualified'].values())
        return {'rows':rows,'accepted_target_mg':total,'reviewed_rows_total_mg':cumulative,
                'difference_mg':total-cumulative,'consistent':abs(total-cumulative)<=1e-8}

    def estimate(self, session):
        """Allocate the plan recovery estimate across passing fractions.

        The registered concentration is treated as the accurate total-material
        concentration. It is multiplied by the B injection volume to obtain the
        injected total mass. The M4 target-content proxy and recovery assumption
        give the run-level planning estimate. Passing tubes share that estimate
        by collected volume and final C peak height, normalized for dilution and
        injection volume. This supports unattended planning but is not an assay.
        """
        plan=session['plan']; trace=plan['calc_trace']; registration=trace['registration']
        concentration=registration['conc_mg_mL']
        b_run=next((r for r in session.get('runs',[]) if r.get('accepted') and r.get('request',{}).get('instrument')=='B'),None)
        payload=(b_run or {}).get('request',{}).get('payload',{})
        injection_volume=payload.get('injection_mL',session['load']['load_mg']/concentration)
        injected_mass=concentration*injection_volume
        expected=injected_mass*trace['area_pct']/100*trace['recovery_fraction']
        passing=[]
        for tube_id,fraction in session['fractions'].items():
            if fraction['verdict']['status']!='pass':continue
            attempt=fraction.get('attempts',[])[-1] if fraction.get('attempts') else {}
            request_item=attempt.get('request_item',{})
            injection_uL=request_item.get('injection_uL') or 1
            dilution=request_item.get('dilution') or 1
            heights=[]
            for column in attempt.get('result',{}).get('by_column',[]):
                height=(column.get('main_peak') or {}).get('height_mAU')
                if isinstance(height,(int,float)) and not isinstance(height,bool) and height>=0:heights.append(height)
            normalized_response=(sum(heights)/len(heights))*dilution/injection_uL if heights else 1
            purity=fraction['verdict'].get('minimum_purity_pct',100)
            score=fraction['volume_mL']*normalized_response*purity/100
            passing.append({'tube_id':tube_id,'volume_mL':fraction['volume_mL'],'purity_pct':purity,
                'normalized_response':normalized_response,'allocation_score':score})
        total_score=sum(x['allocation_score'] for x in passing)
        if passing and total_score<=0:
            for x in passing:x['allocation_score']=x['volume_mL']
            total_score=sum(x['allocation_score'] for x in passing)
        allocated=0
        for index,item in enumerate(passing):
            mass=expected-allocated if index==len(passing)-1 else expected*item['allocation_score']/total_score
            item['estimated_target_mg']=max(0,mass);allocated+=mass
        phase=('production_qualification' if session['load'].get('requires_qualification') else
            'production' if session['load']['run_kind']=='production' else 'qualification_production')
        return {'confidence':'low','kind':'plan_estimate','run_phase':phase,
            'counts_toward_delivery':True,'registered_total_concentration_mg_mL':concentration,
            'injection_volume_mL':injection_volume,'injected_total_mass_mg':injected_mass,
            'target_content_fraction':trace['area_pct']/100,'recovery_fraction':trace['recovery_fraction'],
            'expected_target_mg':expected,'estimated_passing_mass_mg':sum(x['estimated_target_mg'] for x in passing),
            'allocation_basis':'passing fraction volume × final C peak height normalized by dilution and injection volume × minimum purity',
            'fractions':passing}

    def save(self, db, sid, sample, ledger, action, reason, module='M6', error=None):
        ledger.update(last_action=action, reason=reason, updated_at=now(), recorded_by=self.actor())
        self.store.decision(db,sid,sample['config_id'],action,reason,ledger,error=error,module=module,
            rule_ids=[error or action],input_refs={'session_id':ledger.get('session_id')},engine_version=RULES['version'])

    def review(self, sid, req):
        sample=self.store.get(sid); session=self.m5.current(sid); w=self.ledger(sid)
        production_review=bool(session and w['locked_method'] and session['load']['run_kind']=='production' and not session['load'].get('requires_qualification'))
        if sample['state']!='EVALUATING' or not session or session['status']!='complete' or session['id']!=req.session_id or req.session_id in [r['session_id'] for r in w['reviews']]:
            raise HTTPException(409,'Review the current completed M5 session once.')
        fractions=session['fractions']; passing={k for k,f in fractions.items() if f['verdict']['status']=='pass'}
        if any(f['verdict']['status'] in ['pending','retest'] for f in fractions.values()):raise HTTPException(409,'Finish all purity retests first.')
        estimate=self.estimate(session);estimated={x['tube_id']:x for x in estimate['fractions']}
        recovered=estimate['estimated_passing_mass_mg'];expected=estimate['expected_target_mg'];load=estimate['injected_total_mass_mg']
        bad=[k for k in fractions if k not in passing]
        uncertain=any(f['verdict']['status']=='indeterminate' for f in fractions.values())
        ordered=sorted(fractions,key=lambda k:fractions[k]['t_start_min'])
        edge_ok=bool(passing) and all(k in [ordered[0],ordered[-1]] for k in bad) and not uncertain
        if req.diagnosis=='edge_impurities' and (not bad or not edge_ok):raise HTTPException(422,'Edge-impurity routing requires passing inner fractions and only failed boundary tubes.')
        if req.diagnosis in ['overload','coelution'] and passing:raise HTTPException(422,'This diagnosis requires all tubes to fail.')
        w['session_id']=session['id'];w['plan_id']=session['plan_id']
        review_record={**req.model_dump(exclude={'expected_revision'}),'mass_estimate':estimate,
            'expected_recovery_mg':expected,'estimated_passing_mass_mg':recovered,'load_mg':load,
            'run_phase':estimate['run_phase'],'counts_toward_delivery':False,
            'created_at':now(),'actor':self.actor()}
        w['no_pass_streak']=0 if passing else w['no_pass_streak']+1
        action='MANUAL_REVIEW';reason='Evidence needs manual review.';error=None;state='EVALUATING'
        good=bool(passing) and not uncertain and (not bad or req.diagnosis=='edge_impurities') and recovered+1e-9>=expected
        if req.diagnosis=='degradation':action='ESCALATE';error='E11';reason='Reported degradation requires manual review.'
        elif req.diagnosis=='rt_drift' or (w['locked_method'] and w['no_pass_streak']>=2):action='ESCALATE';error='E12';reason='Production drift or two consecutive injections without passing tubes.'
        elif uncertain:reason='Indeterminate tubes remain isolated; review their evidence manually.'
        elif w['locked_method'] and req.diagnosis not in ['overload','coelution','low_recovery']:
            policy_limit=hard_load_limits(session['plan'],load,reviewed_load_ceiling(session['load'],w['locked_method']))['max_load_mg']
            if (session['plan']['method']!=w['locked_method']['method'] or load>policy_limit+1e-9
                or session['collection']!=w['locked_method']['collection'] or session['purity_method']!=w['locked_method']['purity_method']):
                action='ESCALATE';error='M7_METHOD_MISMATCH';reason='Production no longer matches the locked method.'
            else:action='PRODUCE';reason='Production injection reviewed; keep nonpassing tubes separate.'
        elif good and req.diagnosis in ['none','edge_impurities']:
            qualified=sum(self.mass_value(f) for f in w['qualified'].values())
            if session['load'].get('requires_qualification') or qualified+recovered+1e-9>=sample['registration']['deliver_mg']:
                action='READY_TO_LOCK';reason='Production load passed its own purity review. Lock this actual load before repeating or pooling.'
            else:
                action='READY_FOR_PRODUCTION';reason='Initial injection passed and counts toward delivery. Plan the formal production load from remaining target, dictionary reference and injection-volume limit; the 1% initial load is not a permanent production cap.'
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
            if action!='ESCALATE' and w['locked_method']:self.release_probe_lock(w)
        if action=='MANUAL_REVIEW':action='ESCALATE';error='M6_DATA_REVIEW'
        qualifies_material=action!='ESCALATE' and req.diagnosis in ['none','edge_impurities']
        review_record['counts_toward_delivery']=qualifies_material
        w['reviews'].append(review_record)
        # Every accepted qualification-production or production fraction counts.
        if qualifies_material:
            for k,item in estimated.items():
                f=fractions[k]
                w['qualified'][k]={'tube_id':k,'session_id':session['id'],'source_run_id':f['source_run_id'],
                    'rack':f['rack'],'position':f['position'],'estimated_target_mg':item['estimated_target_mg'],
                    'mass_confidence':'low','mass_basis':estimate['allocation_basis'],'purity_pct':f['verdict']['minimum_purity_pct']}
        if action!='ESCALATE':
            w['secondary'].extend(k for k in bad if k not in w['secondary'])
        w.update(status=action.lower(), error_code=error)
        if error:state='ESCALATED'
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING')
            db.execute('UPDATE samples SET state=? WHERE id=?',(state,sid))
            self.save(db,sid,sample,w,action,reason,module='M7' if production_review and not optimization else 'M6')
        return self.response(sid)

    def next_b(self, db, sid, old, load, collection=None):
        s=deepcopy(old)
        for k in ['pending_request','active_run','source_run_id','last_decision','pending_task']:s.pop(k,None)
        s.update(id=identifier('M5'),status='awaiting_b',load=deepcopy(load),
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
        allowed=['READY_FOR_PRODUCTION','INCREASE_LOAD','REDUCE_LOAD','REVIEW_COLLECTION','HALVE_GRADIENT','SWITCH_SELECTIVITY','PRODUCE']
        if action=='READY_TO_LOCK' and self.response(sid)['workflow']['production_plan_available']:
            action='READY_FOR_PRODUCTION'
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
                collection=deepcopy(old['collection'])
                load_rules={**M5_RULES,**old.get('rules',{})}
                remaining=sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.m5.history(sid))
                target_remaining=max(0,sample['registration']['deliver_mg']-sum(self.mass_value(f) for f in w['qualified'].values()))
                ceiling=reviewed_load_ceiling(old['load'],w['locked_method'])
                if action=='PRODUCE' and self.legacy_probe_lock(sid,w):
                    self.release_probe_lock(w)
                    action='READY_FOR_PRODUCTION'
                if action in ['READY_FOR_PRODUCTION','INCREASE_LOAD']:
                    load=select_load(old['plan'],remaining,target_remaining,1,'production',load_rules,'target_aware_production_qualification',ceiling)
                    load['requires_qualification']=True
                elif action=='PRODUCE':
                    if sum(self.mass_value(f) for f in w['qualified'].values())+1e-9>=sample['registration']['deliver_mg']:raise HTTPException(409,'Estimated delivery target reached; pool the qualified tubes.')
                    load=select_load(old['plan'],remaining,target_remaining,1,'production',load_rules,'dictionary_each_production',ceiling)
                    collection=deepcopy(w['locked_method']['collection'])
                elif action=='REDUCE_LOAD':
                    ceiling=min(old['load']['load_mg']*.5,ceiling) if ceiling is not None else old['load']['load_mg']*.5
                    load=select_load(old['plan'],remaining,target_remaining,1,'qualification_production',load_rules,'reviewed_overload_reduction',ceiling)
                    load['selection']['previous_load_mg']=old['load']['load_mg']
                    load['requires_qualification']=True
                elif action=='REVIEW_COLLECTION':
                    load=select_load(old['plan'],remaining,target_remaining,min(1,old['load']['load_mg']/old['plan']['load_mg']),
                                     'qualification_production',load_rules,'collection_parameter_review',ceiling)
                    load['selection']['previous_load_mg']=old['load']['load_mg']
                    load['requires_qualification']=bool(old['load'].get('requires_qualification'))
                    for key in ['collector_delay_min','mz_window','intensity_threshold']:
                        if key in req.model_fields_set:
                            value=getattr(req,key)
                            if key!='intensity_threshold' and value is None:raise HTTPException(422,'Delay and m/z window cannot be null.')
                            collection[key]=value
                if load['load_mg']<=0 or remaining+1e-9<load['load_mg']:
                    w.update(status='escalate',error_code='E09');db.execute("UPDATE samples SET state='ESCALATED' WHERE id=?",(sid,))
                    self.save(db,sid,sample,w,'ESCALATE','Insufficient unreserved crude for the next confirmed load.',error='E09')
                else:
                    s=self.next_b(db,sid,old,load,collection)
                    w.update(status='awaiting_b',next_session_id=s['id'])
                    self.save(db,sid,sample,w,'RETURN_B','Next target-aware B/C cycle created; preparation and transfer confirmations remain required.',module='M7' if action=='PRODUCE' else 'M6')
        return self.response(sid)

    def legacy_probe_lock(self,sid,w):
        locked=w.get('locked_method')
        if not locked or locked.get('load_policy_version')==LOAD_POLICY_VERSION:return False
        source=next((s for s in self.m5.history(sid) if s['id']==locked.get('source_session_id')),None)
        return bool(source and source['load']['run_kind']!='production' and not source['load'].get('requires_qualification'))

    @staticmethod
    def release_probe_lock(w):
        w.setdefault('previous_locked_methods',[]).append(deepcopy(w['locked_method']))
        w['locked_method']=None

    def replan_load(self,sid,req):
        sample=self.store.get(sid);old=self.m5.current(sid);w=self.ledger(sid)
        mode=self.m5.replan_mode(sample,old)
        if not mode:raise HTTPException(409,'Only an unsubmitted initial or production injection can be replanned; finish or review the current cycle first.')
        if not req.change_reason.strip():raise HTTPException(422,'Enter a load-planning change reason.')
        plan=deepcopy(old['plan']);policy=plan.setdefault('load_policy',{})
        policy.setdefault('reference_load_mg',plan['load_mg'])
        policy.setdefault('max_injection_uL',1000)
        if req.use_current_dictionary:
            config=self.store.config()
            column=next(c for c in config['dictionaries']['columns'] if c['column_id']==plan['method']['column_id'])
            profile=column.get('preparative')
            from .prep_dictionary import validate_profile
            try:validate_profile(profile)
            except ValueError as exc:raise HTTPException(422,f'Published preparative load settings need review: {exc}') from exc
            policy.update(reference_load_mg=profile['reference_load_mg'],max_injection_uL=profile['max_injection_uL'],
                dictionary_config_id=config['config_version_id'])
            plan['load_mg']=policy['reference_load_mg']
        if req.max_injection_uL is not None:policy['max_injection_uL']=req.max_injection_uL
        policy.update(change_reason=req.change_reason,updated_by=self.actor(),updated_at=now())
        remaining=sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.m5.history(sid))
        target=max(0,sample['registration']['deliver_mg']-sum(self.mass_value(f) for f in w['qualified'].values()))
        if target<=1e-9:raise HTTPException(409,'Estimated target already reached; review and pool the qualified material.')
        if self.legacy_probe_lock(sid,w):self.release_probe_lock(w)
        ceiling=reviewed_load_ceiling(old['load'],w['locked_method'])
        fraction=.01 if mode=='initial' else 1
        load=select_load(plan,remaining,target,fraction,'qualification_production' if mode=='initial' else 'production',
            basis='replanned_initial' if mode=='initial' else 'replanned_production',reviewed_max_load_mg=ceiling)
        load['requires_qualification']=mode!='initial' and not bool(w['locked_method'])
        if load['load_mg']<=0:raise HTTPException(409,'No unreserved material remains for planning (E09).')
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'PREP_PLANNED')
            updated=deepcopy(old);updated['plan']=plan
            new=self.next_b(db,sid,updated,load)
            archived=deepcopy(old);archived.update(status='superseded',superseded_by=new['id'])
            self.m5.persist(db,sid,archived)
            task=old.get('pending_task')
            if task:self.store.append(db,'tasks',sid,{**task,'id':identifier('TASK'),'status':'cancelled',
                'cancels_task_id':task['id'],'reason':req.change_reason,'created_at':now()})
            w.update(status='awaiting_b',next_session_id=new['id'])
            self.save(db,sid,sample,w,'REPLAN_B_LOAD',req.change_reason,module='M7' if mode!='initial' else 'M6')
        return self.m5.response(sid)

    def lock(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid);s=self.m5.current(sid)
        if sample['state']!='EVALUATING' or w.get('last_action')!='READY_TO_LOCK' or not s or s['id']!=w.get('session_id') or w['locked_method'] or self.response(sid)['workflow']['production_plan_available']:raise HTTPException(409,'Qualify the formal production load before locking, or reach the target with the initial injection.')
        w['locked_method']={'id':identifier('METHOD'),'method':deepcopy(s['plan']['method']),'load_mg':s['load']['load_mg'],
            'collection':deepcopy(s['collection']),'purity_method':deepcopy(s['purity_method']),'locked_at':now(),'locked_by':self.actor(),'source_session_id':s['id'],
            'load_policy_version':LOAD_POLICY_VERSION,'production_load_basis':'dictionary_each_injection',
            'qualification_load_mg':s['load']['load_mg']}
        ceiling=reviewed_load_ceiling(s['load'])
        if ceiling is not None:w['locked_method']['production_max_load_mg']=ceiling
        w['status']='produce'
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING');self.save(db,sid,sample,w,'PRODUCE','Method locked. Repeat formal B/C runs until the low-confidence qualified-mass estimate reaches the delivery target.',module='M7')
        return self.response(sid)

    def pool(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid)
        if sample['state']!='EVALUATING' or not w['locked_method'] or w.get('last_action')!='PRODUCE':raise HTTPException(409,'Finish and review production before pooling.')
        if len(set(req.tube_ids))!=len(req.tube_ids) or any(k not in w['qualified'] for k in req.tube_ids):raise HTTPException(422,'Pool only unique qualified tubes from the ledger.')
        mass=sum(self.mass_value(w['qualified'][k]) for k in req.tube_ids)
        if mass+1e-9<sample['registration']['deliver_mg']:raise HTTPException(422,'Selected estimated qualified mass is below the delivery target.')
        w.update(status='pooled',pool={'tube_ids':req.tube_ids,'vessel':req.vessel,'estimated_mass_mg':mass,
            'mass_confidence':'low','confirmed_by':self.actor(),'at':now()})
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'EVALUATING');db.execute("UPDATE samples SET state='DRYING' WHERE id=?",(sid,))
            self.save(db,sid,sample,w,'POOL','Recorded manual pooling of qualified tubes only.',module='M7')
        return self.response(sid)

    def deliver(self,sid,req):
        sample=self.store.get(sid);w=self.ledger(sid);reg=sample['registration']
        if sample['state']!='DRYING' or w['status']!='pooled':raise HTTPException(409,'Confirm pooling before recording delivery.')
        expected='rotary_evaporation' if reg['stability']['heat']=='stable' else 'freeze_drying'
        if req.drying_method!=expected:raise HTTPException(422,'Use rotary evaporation only for heat-stable samples; otherwise use freeze drying in this simulation.')
        if req.dry_mass_mg<reg['deliver_mg']:raise HTTPException(422,'Final dry mass must meet the delivery target.')
        if req.salt_form!=reg['salt_form']:raise HTTPException(422,'Delivered salt form must match registration.')
        if w['locked_method']['method']['mobile_phase_id']=='M01' and 'tfa' not in req.salt_form.lower() and not req.salt_conversion_confirmed:raise HTTPException(422,'Confirm salt conversion from the acidic TFA line to the requested form.')
        estimated_pool=w['pool'].get('estimated_mass_mg',w['pool'].get('mass_mg',0))
        w.update(status='delivered',delivery={**req.model_dump(exclude={'expected_revision'}),
            'variance_vs_estimate_mg':req.dry_mass_mg-estimated_pool,'recorded_by':self.actor(),'at':now()})
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'DRYING');db.execute("UPDATE samples SET state='COMPLETED' WHERE id=?",(sid,))
            self.save(db,sid,sample,w,'DELIVER','Simulated delivery recorded with source tube purity evidence. No real customer certificate issued.',module='M7')
        return self.response(sid)

    def report(self,sid):
        v=self.response(sid);w=v['workflow'];s=v['sample']
        body=table(['Sample','Status','Estimated qualified mass (mg)','Optimization rounds'],[[sid,w['status'],w['qualified_mass_mg'],w['rounds']]])
        a=v['mass_accounting']
        body+='<h2>Per-run mass accounting from actual Instrument B requests</h2><p>B injection volume differs from collection-tube volume and Instrument C aliquot injection. Cumulative accepted estimates are summed without capping to the delivery goal.</p>'
        body+=table(['B run','Actual injection (µL)','Injected crude (mg)','Expected target (mg)','Accepted target (mg)','Cumulative target (mg)'],[[
            r['source_run_id'],r['injection_uL'],r['injected_total_mass_mg'],r['expected_target_mg'],r['accepted_target_mg'],r['cumulative_target_mg']] for r in a['rows']])
        if not a['consistent']:body+='<p>Mass-accounting mismatch: review saved evidence before using these totals.</p>'
        body+=table(['Tube','Session','Rack / position','Estimated target mg','Confidence','Minimum purity %'],[[f['tube_id'],f['session_id'],f'{f["rack"]} / {f["position"]}',self.mass_value(f),f.get('mass_confidence','legacy operator entry'),f['purity_pct']] for f in w['qualified'].values()])
        body+=table(['Session','Phase','Diagnosis','Evidence note','Expected mg (proxy)','Estimated passing mg','Counts toward delivery'],[[r['session_id'],r.get('run_phase','legacy'),r['diagnosis'],r['evidence_note'],r['expected_recovery_mg'],r.get('estimated_passing_mass_mg',r.get('recovered_mg')),r.get('counts_toward_delivery',True)] for r in w['reviews']])
        body+=f'<h2>Locked method, pooling and delivery</h2><pre>{text({k:w.get(k) for k in ["locked_method","pool","delivery"]})}</pre>'
        body+='<h2>Source purity reports</h2>'
        for session in self.m5.history(sid):
            body+=f'<p><a href="/api/samples/{text(sid)}/m5/sessions/{text(session["id"])}/report">{text(session["id"])}</a></p>'
        return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Simulated production report</title><style>body{font:15px system-ui;margin:24px}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere}.table-wrap{overflow:auto}</style><h1>SIMULATED production and delivery</h1><p>Software verification only. Fraction masses are low-confidence planning estimates, not balance measurements. Only the final pooled dry mass is an operator-entered weighing record. Purity data are synthetic; no customer chromatograms or certification.</p>'+body+'</html>'

    def router(self):
        r=APIRouter()
        @r.get('/api/samples/{sid}/m6')
        def get(sid:str):return self.response(sid)
        @r.post('/api/samples/{sid}/m6/review')
        def review(sid:str,req:Review):return self.review(sid,req)
        @r.post('/api/samples/{sid}/m7/review')
        def review_production(sid:str,req:Review):
            session=self.m5.current(sid)
            if not session or not self.ledger(sid)['locked_method'] or session['load']['run_kind']!='production' or session['load'].get('requires_qualification'):
                raise HTTPException(409,'M7 review requires a production injection under a locked recipe. Complete qualification in M6 first.')
            return self.review(sid,req)
        @r.post('/api/samples/{sid}/m6/advance')
        def advance(sid:str,req:Continue):return self.advance(sid,req)
        @r.post('/api/samples/{sid}/m6/replan-load')
        def replan_load(sid:str,req:ReplanLoad):return self.replan_load(sid,req)
        @r.post('/api/samples/{sid}/m7/lock')
        def lock(sid:str,req:RevisionRequest):return self.lock(sid,req)
        @r.post('/api/samples/{sid}/m7/pool')
        def pool(sid:str,req:Pool):return self.pool(sid,req)
        @r.post('/api/samples/{sid}/m7/deliver')
        def deliver(sid:str,req:Deliver):return self.deliver(sid,req)
        @r.get('/api/samples/{sid}/m7/report',response_class=HTMLResponse)
        def report(sid:str):return HTMLResponse(self.report(sid),headers={'Cache-Control':'no-store'})
        return r
