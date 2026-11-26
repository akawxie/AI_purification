"""M5 orchestration with durable dispatch, task gates and immutable run evidence."""
import json
from copy import deepcopy
from math import isfinite
from uuid import uuid5, NAMESPACE_URL
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse
from pydantic import Field
from .models import Model, RevisionRequest
from .storage import identifier, now
from .m5 import RULES, initial_load, purity_method, tube_verdict
from .m5_report import render_report
from .rule_catalog import module_rules
from .instrument_bc import BCRequest
from .load_policy import hard_load_limits, reviewed_load_ceiling


class Start(RevisionRequest):
    collector_delay_min: float = Field(ge=0,le=10)
    mz_window: float = Field(default=.5,gt=0,le=2)
    intensity_threshold: float | None = Field(default=None,ge=0,le=1e12)


class SubmitB(RevisionRequest):
    solution_prepared: Literal[True]
    vial_loaded: Literal[True]
    position: str = Field(min_length=1,max_length=80)
    rack: str = Field(min_length=1,max_length=80)
    actual_volume_mL: float = Field(gt=0,le=1000)
    injection_volume_uL: float | None = Field(default=None,gt=0,le=1e6)
    load_adjustment_reason: str = Field(default='',max_length=500)
    reviewed_collection: bool = False
    collector_delay_min: float | None = Field(default=None,ge=0,le=10)
    mz_window: float | None = Field(default=None,gt=0,le=2)
    intensity_threshold: float | None = Field(default=None,ge=0,le=1e12)
    scenario: Literal['pass','no_collection','no_target','instrument_failure','cancelled']='pass'


class TubePosition(Model):
    tube_id: str
    position: str = Field(min_length=1,max_length=80)


class SubmitC(RevisionRequest):
    transfer_confirmed: Literal[True]
    items: list[TubePosition] = Field(min_length=1,max_length=100)
    scenario: Literal['pass','fail','mixed','low_signal','persistent_low','saturated','persistent_saturation','partial','instrument_failure','cancelled']='pass'


class M5Service:
    def __init__(self,store,m4,b,c,actor):
        self.store,self.m4,self.b,self.c,self.actor=store,m4,b,c,actor
        with store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS m5_sessions (id TEXT PRIMARY KEY, sample_id TEXT, data TEXT)')

    def history(self,sid):
        with self.store.connect() as db:return [json.loads(r[0]) for r in db.execute('SELECT data FROM m5_sessions WHERE sample_id=? ORDER BY rowid',(sid,))]

    def current(self,sid):
        plan=self.m4.get(sid)['plan']
        return next((s for s in reversed(self.history(sid)) if plan and s['plan_id']==plan['id']),None)

    def response(self,sid):
        current=self.current(sid)
        sample=self.store.get(sid)
        return {'sample':sample,'method_dictionary':self.store.config(sample['config_id'])['dictionaries'],'m5':current,'history':self.history(sid),
                'plan':self.m4.get(sid)['plan'],'load_replan_mode':self.replan_mode(sample,current),
                'b_load_edit':self.b_load_edit(sample,current)}

    def b_load_edit(self,sample,session):
        if not session or session['status']!='awaiting_b':return None
        editable=(sample['state']=='PREP_PLANNED' and not session['runs']
                  and not session['reserved_crude_mg'] and not session['no_collection_retries']
                  and not session.get('pending_request'))
        workflow=next((d['output'] for d in reversed(sample['decisions']) if d['module'] in ['M6','M7']),{})
        locked=workflow.get('locked_method')
        available=max(0,sample['registration']['crude_mg']-sum(s['reserved_crude_mg'] for s in self.history(sample['id'])))
        target=max(0,sample['registration']['deliver_mg']-sum(
            f.get('estimated_target_mg',f.get('recovered_mg',0)) for f in workflow.get('qualified',{}).values()))
        ceiling=reviewed_load_ceiling(session['load'],locked)
        limits=hard_load_limits(session['plan'],available,ceiling)
        trace=session['plan']['calc_trace']
        return {**limits,'editable':editable,
                'recommended_load_mg':session['load']['load_mg'],
                'remaining_target_mg':target,
                'estimated_yield_fraction':trace['area_pct']/100*trace['recovery_fraction'],
                'qualification_load_mg':locked['load_mg'] if locked else None,
                'reviewed_max_load_mg':ceiling}

    def replan_mode(self,sample,session):
        if sample['state']!='PREP_PLANNED' or not session or session['status']!='awaiting_b' or session['runs'] or session['reserved_crude_mg'] or session.get('pending_request'):return None
        workflow=next((d['output'] for d in reversed(sample['decisions']) if d['module'] in ['M6','M7']),{})
        if workflow.get('status') in ['pooled','delivered','escalate']:return None
        prior_b=any(r.get('request',{}).get('instrument')=='B' for s in self.history(sample['id']) for r in s['runs'])
        if not prior_b:return 'initial'
        if workflow.get('qualified') and (session['load']['run_kind']=='production' or session['load'].get('requires_qualification')):return 'production'
        return None

    def persist(self,db,sid,s):
        db.execute('INSERT INTO m5_sessions VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',(s['id'],sid,json.dumps(s,allow_nan=False)))

    def task(self,db,sid,s,kind,items):
        task={'id':identifier('TASK'),'sample_id':sid,'module':'M5','session_id':s['id'],
              'type':kind,'status':'pending','items':items,'created_at':now(),'mock':True}
        self.store.append(db,'tasks',sid,task);s['pending_task']=task

    def confirm_task(self,db,sid,s,details):
        self.store.append(db,'tasks',sid,{**s['pending_task'],'id':identifier('TASK'),
            'confirms_task_id':s['pending_task']['id'],'status':'confirmed','confirmed_by':self.actor(),'confirmed_at':now(),'details':details})
        s.pop('pending_task')

    def audit(self,db,sid,s,action,reason,error=None):
        self.store.decision(db,sid,s['config_id'],action,reason,deepcopy(s),error=error,module='M5',
            rule_ids=[error or action],input_refs={'m4_plan_id':s['plan_id'],'session_id':s['id']},engine_version=RULES['version'])

    def start(self,sid,req):
        v=self.m4.get(sid);sample=v['sample'];plan=v['plan']
        if sample['state']!='PREP_PLANNED' or not plan or plan['status']!='ready' or self.current(sid):
            raise HTTPException(409,'Save a current ready M4 plan before starting a new M5 session.')
        rules=module_rules(self.store.config(sample['config_id']),'M5',RULES)
        available=sample['registration']['crude_mg']-sum(x['reserved_crude_mg'] for x in self.history(sid))
        load=initial_load(plan,available,rules)
        if load['load_mg']<=0:raise HTTPException(409,'No positive target-aware load is available (E09).')
        if not sample['properties'].get('target_ions'):
            raise HTTPException(409,'Target ions are required before MS-guided collection.')
        s={'id':identifier('M5'),'plan_id':plan['id'],'config_id':sample['config_id'],'status':'awaiting_b',
           'rules':rules,'plan':deepcopy(plan),'purity_method':purity_method(plan['method']['mobile_phase_id']),
           'target_purity_pct':sample['registration']['target_purity_pct'],'load':load,'reserved_crude_mg':0,
           'no_collection_retries':0,'runs':[],'fractions':{},'pending_items':[],
           'collection':{'trigger':'ms_target_ion','targets':deepcopy(sample['properties']['target_ions']),
                         'tube_volume_mL':rules['tube_volume_mL'],'require_uv':False,**req.model_dump(include={'collector_delay_min','mz_window','intensity_threshold'})},
           'mock':True}
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'PREP_PLANNED')
            self.task(db,sid,s,'prepare_and_load_B',[]);self.persist(db,sid,s)
            self.audit(db,sid,s,'PREPARE_B','Prepare and load the saved preparative method on mock B.')
        return self.response(sid)

    def require(self,sid,req,status):
        sample=self.store.get(sid);s=self.current(sid)
        if not s or s['status']!=status or sample['revision']!=req.expected_revision:
            raise HTTPException(409,'Reload the current M5 task before continuing.')
        return sample,s

    def reserve(self,sid,req,sample,s,request,instrument):
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,sample['state'])
            self.confirm_task(db,sid,s,req.model_dump(exclude={'expected_revision'}))
            s.update(status='dispatching_'+instrument.lower(),pending_request=request.model_dump(mode='json'))
            db.execute('UPDATE samples SET state=? WHERE id=?',('PREP_RUNNING' if instrument=='B' else 'PURITY_TESTING',sid))
            self.persist(db,sid,s)
            adjustment=s.get('load',{}).get('operator_adjustment') if instrument=='B' else None
            if adjustment:
                self.audit(db,sid,s,'ADJUST_B_LOAD',
                    f"Instrument B load changed from {adjustment['recommended_load_mg']:.6g} mg to {adjustment['adjusted_load_mg']:.6g} mg: {adjustment['reason']}")
            self.audit(db,sid,s,'DISPATCH_'+instrument,'Confirmed manual task; dispatch intent persisted.')
        return self.dispatch(sid)

    def submit_b(self,sid,req):
        sample,s=self.require(sid,req,'awaiting_b')
        if sample['state']!='PREP_PLANNED':raise HTTPException(409,'Sample is not ready for B.')
        if s['no_collection_retries'] and not req.reviewed_collection:
            raise HTTPException(409,'Review m/z, adducts, TFA suppression, threshold and collection delay before retry.')
        for key in ['collector_delay_min','mz_window']:
            if getattr(req,key) is not None:s['collection'][key]=getattr(req,key)
        if 'intensity_threshold' in req.model_fields_set:s['collection']['intensity_threshold']=req.intensity_threshold
        workflow=next((d['output'] for d in reversed(sample['decisions']) if d['module'] in ['M6','M7']),{})
        locked=workflow.get('locked_method')
        if locked and (s['plan']['method']!=locked['method']
                       or s['collection']!=locked['collection'] or s['purity_method']!=locked['purity_method']):
            raise HTTPException(409,'Production parameters must match the locked method before dispatch.')
        concentration=sample['registration']['conc_mg_mL'];recommended_load=s['load']['load_mg']
        recommended_volume_uL=recommended_load/concentration*1000
        requested_volume_uL=req.injection_volume_uL if req.injection_volume_uL is not None else recommended_volume_uL
        load=requested_volume_uL/1000*concentration
        history=self.history(sid);reserved=sum(x['reserved_crude_mg'] for x in history)
        limits=self.b_load_edit(sample,s)
        volume=load/concentration
        hard=hard_load_limits(s['plan'],max(0,sample['registration']['crude_mg']-reserved),
                              reviewed_load_ceiling(s['load'],locked),req.actual_volume_mL)
        if load>hard['max_load_mg']+1e-9:
            if 'unreserved_material' in hard['binding_constraints']:
                raise HTTPException(409,'Insufficient unreserved crude for another injection (E09).')
            if 'vial_volume' in hard['binding_constraints']:
                raise HTTPException(422,'Declared solution volume is below the required injection volume.')
            raise HTTPException(422,f"Selected load exceeds the dictionary reference, injection-volume, sample or reviewed overload limit of {hard['max_load_mg']:.6g} mg ({hard['max_injection_uL']:.6g} µL). The remaining delivery target affects the recommendation only.")
        adjusted=abs(load-recommended_load)>max(1e-9,recommended_load*1e-9)
        if adjusted:
            if not limits['editable']:
                raise HTTPException(409,'This B cycle has already been submitted; collection retries retain its submitted load.')
            reason=req.load_adjustment_reason.strip()
            if not reason:raise HTTPException(422,'Enter a reason for changing the automatic Instrument B load.')
            maximum=hard['max_load_mg']
            direction='decrease' if load<recommended_load else 'increase_within_dictionary_limits'
            s['load']={**s['load'],'load_mg':load,'load_fraction_of_nominal':load/s['plan']['load_mg'],
                'operator_adjustment':{'direction':direction,'reason':reason,
                    'recommended_load_mg':recommended_load,'recommended_injection_uL':recommended_volume_uL,
                    'adjusted_load_mg':load,'adjusted_injection_uL':requested_volume_uL,
                    'maximum_allowed_load_mg':maximum,'limit_check':hard,
                    'estimated_target_mg':load*limits['estimated_yield_fraction'],
                    'estimated_over_target_mg':max(0,load*limits['estimated_yield_fraction']-limits['remaining_target_mg'])}}
        request=BCRequest(request_id=uuid5(NAMESPACE_URL,f'{s["id"]}/B/{req.expected_revision}'),sample_id=sid,instrument='B',
            method=s['plan']['method'],scenario=req.scenario,payload={'run_kind':s['load']['run_kind'],
            'position':req.position,'rack':req.rack,'load_mg':load,'injection_mL':volume,
            'conc_mg_mL':concentration,'solvent':sample['registration']['solvent'],'collection':s['collection']})
        s['reserved_crude_mg']+=load
        return self.reserve(sid,req,sample,s,request,'B')

    def submit_c(self,sid,req):
        sample,s=self.require(sid,req,'awaiting_c')
        if sample['state']!='PURITY_TESTING':raise HTTPException(409,'Sample is not ready for C.')
        items=[i.model_dump() for i in req.items]
        if len(items)!=len(s['pending_items']) or {i['tube_id'] for i in items}!={i['tube_id'] for i in s['pending_items']} or len({i['position'] for i in items})!=len(items):
            raise HTTPException(422,'Map every pending tube exactly once to a distinct Instrument C position.')
        positions={i['tube_id']:i['position'] for i in items}
        request_items=[{**i,'position':positions[i['tube_id']]} for i in s['pending_items']]
        request=BCRequest(request_id=uuid5(NAMESPACE_URL,f'{s["id"]}/C/{req.expected_revision}'),sample_id=sid,instrument='C',
            method=s['purity_method'],scenario=req.scenario,payload={'source_run_id':s['source_run_id'],'items':request_items,'report':{'synthetic':True}})
        return self.reserve(sid,req,sample,s,request,'C')

    def dispatch(self,sid):
        sample=self.store.get(sid);s=self.current(sid)
        if not s or not s['status'].startswith('dispatching_'):return self.response(sid)
        instrument=s['pending_request']['instrument'];gateway=self.b if instrument=='B' else self.c
        run=gateway.submit(BCRequest(**s['pending_request']))
        with self.store.connect() as db:
            self.store.guard(db,sid,sample['revision'],sample['state'])
            s.update(status='running_'+instrument.lower(),active_run=run['run_id'])
            self.persist(db,sid,s);self.audit(db,sid,s,'SUBMIT_'+instrument,'Submitted once with a stable request key.')
        return self.response(sid)

    def validate_b(self,result,request):
        fractions=result['fractions'];seen=set();slots=set();collection=request['payload']['collection']
        if not isinstance(fractions,list):raise ValueError('Invalid fraction list.')
        if not isinstance(result['uv_peak_present'],bool):raise ValueError('Missing UV evidence.')
        for f in fractions:
            if not f['tube_id'] or f['tube_id'] in seen or (f['rack'],f['position']) in slots:raise ValueError('Duplicate tube identity or rack position.')
            seen.add(f['tube_id']);slots.add((f['rack'],f['position']))
            if f['rack']!=request['payload']['rack'] or not isinstance(f['position'],int) or f['position']<1:raise ValueError('Unexpected collection rack or position.')
            for key in ['t_start_min','t_end_min','volume_mL','trigger_mz','max_intensity']:
                if isinstance(f[key],bool) or not isinstance(f[key],(int,float)) or not isfinite(f[key]):raise ValueError('Invalid fraction measurement.')
            if not (0<=f['t_start_min']<f['t_end_min'] and 0<f['volume_mL']<=collection['tube_volume_mL']):raise ValueError('Invalid fraction interval or volume.')
            if not any(abs(f['trigger_mz']-t['mz'])<=collection['mz_window'] for t in collection['targets']):raise ValueError('Fraction trigger is not a requested target.')
            events=result.get('ms_trigger_events') or []
            delay=collection['collector_delay_min'];threshold=collection['intensity_threshold'] or 0
            matched=False
            for e in events:
                if not all(isinstance(e.get(k),(int,float)) and not isinstance(e[k],bool) and isfinite(e[k]) for k in ['mz','t_start_min','t_end_min','max_intensity']):
                    raise ValueError('Invalid MS trigger evidence.')
                if (abs(e['mz']-f['trigger_mz'])<=collection['mz_window'] and e['max_intensity']>=threshold
                    and f['max_intensity']>=threshold and e['t_start_min']+delay<=f['t_start_min']+1e-9
                    and e['t_end_min']+delay>=f['t_end_min']-1e-9):matched=True
            if not matched:raise ValueError('Fraction lacks a matching MS trigger interval/intensity.')
        return fractions

    def poll(self,sid):
        sample=self.store.get(sid);s=self.current(sid)
        if not s:raise HTTPException(409,'Initialize M5 first.')
        if s['status'].startswith('dispatching_'):return self.dispatch(sid)
        if not s['status'].startswith('running_'):return self.response(sid)
        req=s['pending_request'];instrument=req['instrument'];run=(self.b if instrument=='B' else self.c).get(s['active_run'])
        if run['status'] in ['queued','running','processing']:return {**self.response(sid),'instrument':run}
        result=run.get('result');error=None;reason='Results recorded.';nextstate=sample['state'];newtask=None
        mismatch=run.get('run_id')!=s['active_run'] or run.get('request')!=req or (run['status']=='completed' and (not result or result.get('executed_method')!=req['method'] or result.get('synthetic') is not True))
        if mismatch:error='M5_METHOD_MISMATCH';reason='Returned run/request/executed method does not match the persisted submission.'
        elif run['status']!='completed':error=(run.get('error') or {}).get('code','I-001');reason='Instrument run failed or was cancelled; no accepted result.'
        else:
            try:
                if instrument=='B':
                    fractions=self.validate_b(result,req)
                    if not fractions:
                        if result['uv_peak_present'] and s['no_collection_retries']<s['rules']['max_no_collection_retries']:
                            s['no_collection_retries']+=1;s['status']='awaiting_b';nextstate='PREP_PLANNED';newtask=('prepare_and_load_B',[])
                            reason='UV peak without MS collection: review target ions, TFA suppression, threshold and delay; one retry permitted.'
                        else:error='E10' if result['uv_peak_present'] else 'M5_NO_TARGET';reason='No collected target; manual review required.'
                    else:
                        s['source_run_id']=s['active_run'];s['fractions']={f['tube_id']:{**f,'source_run_id':s['active_run'],'verdict':{'status':'pending','reason':'Awaiting purity testing'},'attempts':[]} for f in fractions}
                        s['pending_items']=[{'tube_id':f['tube_id'],'injection_uL':5,'dilution':1,'attempt':0} for f in fractions]
                        s['status']='awaiting_c';nextstate='PURITY_TESTING';newtask=('aliquot_and_load_C',s['pending_items'])
                        reason='Every collected tube requires an aliquot and an explicit Instrument C position.'
                else:
                    items=result['items'];expected={i['tube_id'] for i in req['payload']['items']}
                    if result.get('source_run_id')!=s['source_run_id'] or len(items)!=len(expected) or {i['tube_id'] for i in items}!=expected:
                        raise ValueError('Missing, duplicate, unexpected or wrongly sourced purity tube.')
                    pending=[];updates={};columns=[c['id'] for c in s['purity_method']['columns']]
                    for item in items:
                        submitted=next(i for i in req['payload']['items'] if i['tube_id']==item['tube_id'])
                        verdict=tube_verdict(item,s['target_purity_pct'],columns,submitted['attempt'],s['rules'])
                        updates[item['tube_id']]=(item,submitted,verdict)
                        if verdict['status']=='retest':
                            retry={**submitted,'attempt':submitted['attempt']+1}
                            retry['injection_uL']*=2 if verdict['adjustment']=='increase' else 1
                            retry['dilution']*=2 if verdict['adjustment']=='dilute' else 1
                            pending.append(retry)
                    for tube,(item,submitted,verdict) in updates.items():
                        f=s['fractions'][tube];f['verdict']=verdict
                        f['attempts'].append({'run_id':s['active_run'],'request_item':submitted,'result':item,'verdict':deepcopy(verdict)})
                    s['pending_items']=pending
                    s['status']='awaiting_c' if pending else 'complete';nextstate='PURITY_TESTING' if pending else 'EVALUATING'
                    if pending:newtask=('retest_on_C',pending)
                    reason='Confirm aliquots for the bounded signal retest.' if pending else 'All tubes have terminal verdicts; ready for M6 evaluation. No pooling performed.'
            except (KeyError,TypeError,ValueError,AttributeError) as exc:
                error='M5_DATA_REVIEW';reason=f'Unusable instrument evidence: {exc}'
        if error:s['status']='escalated';nextstate='ESCALATED'
        s['last_decision']={'error_code':error,'reason':reason};s['runs'].append({'submitted_run_id':s['active_run'],'request':deepcopy(req),'response':run,'accepted':not error,'decision':deepcopy(s['last_decision'])})
        with self.store.connect() as db:
            self.store.guard(db,sid,sample['revision'],sample['state'])
            db.execute('UPDATE samples SET state=? WHERE id=?',(nextstate,sid))
            if newtask:self.task(db,sid,s,*newtask)
            self.persist(db,sid,s);self.audit(db,sid,s,'M5_'+s['status'].upper(),reason,error)
        return self.response(sid)

    def router(self):
        router=APIRouter()
        @router.get('/api/samples/{sid}/m5')
        def get(sid:str):return self.response(sid)
        @router.post('/api/samples/{sid}/m5/start')
        def start(sid:str,req:Start):return self.start(sid,req)
        @router.post('/api/samples/{sid}/m5/submit-b',status_code=202)
        def b(sid:str,req:SubmitB):return self.submit_b(sid,req)
        @router.post('/api/samples/{sid}/m5/submit-c',status_code=202)
        def c(sid:str,req:SubmitC):return self.submit_c(sid,req)
        @router.post('/api/samples/{sid}/m5/poll')
        def poll(sid:str):return self.poll(sid)
        @router.get('/api/samples/{sid}/m5/sessions/{session_id}/report',response_class=HTMLResponse)
        def session_report(sid:str,session_id:str):
            sample=self.store.get(sid)
            session=next((s for s in self.history(sid) if s['id']==session_id),None)
            if session is None:raise HTTPException(404,'Recorded M5 session not found.')
            return HTMLResponse(render_report(sample,session),headers={'Cache-Control':'no-store'})
        @router.get('/api/samples/{sid}/m5/reports/{run_id}/{tube_id}')
        def report(sid:str,run_id:str,tube_id:str):
            self.store.get(sid)
            for s in self.history(sid):
                for f in s['fractions'].values():
                    for a in f['attempts']:
                        if a['run_id']==run_id and f['tube_id']==tube_id:
                            return JSONResponse({'synthetic':True,'sample_id':sid,'tube_id':tube_id,**a},headers={'Content-Disposition':'attachment; filename="mock-purity-report.json"'})
            raise HTTPException(404,'Recorded tube report not found.')
        return router
