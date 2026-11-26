"""M3 local orchestration; only a synthetic gateway is wired in this release."""
import json
from copy import deepcopy
from uuid import uuid5, NAMESPACE_URL
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from .storage import identifier, now
from .models import RevisionRequest
from .m3 import DEFAULTS, decide
from .rule_catalog import module_rules
from .instrument_a import RunRequest, Vial

class Start(BaseModel):
    expected_revision:int
    dead_time_min:float=Field(gt=0,le=2,allow_inf_nan=False)
    dwell_volume_mL:float=Field(ge=0,le=5,allow_inf_nan=False)
    uv_ms_delay_min:float=Field(default=0,ge=0,le=1,allow_inf_nan=False)  # legacy input, unused for UV-only A
    uv_wavelength_nm:int=Field(default=254,ge=190,le=400)
class Submit(BaseModel):
    expected_revision:int
    uv_wavelength_nm:int | None=Field(default=None,ge=190,le=400)
    injection_uL:float | None=Field(default=None,gt=0,le=100,allow_inf_nan=False)
    solution_prepared:bool
    vial_loaded:bool
    actual_volume_mL:float=Field(gt=0,le=100,allow_inf_nan=False)
    vial:Vial
    scenario:RunRequest.model_fields['scenario'].annotation='pass'

class M3Service:
    def __init__(self,store,gateway,actor):
        self.store=store;self.gateway=gateway;self.actor=actor
        with store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS m3_sessions (sample_id TEXT PRIMARY KEY, data TEXT)')
    def get(self,sid):
        self.store.get(sid)
        with self.store.connect() as db:row=db.execute('SELECT data FROM m3_sessions WHERE sample_id=?',(sid,)).fetchone()
        return json.loads(row[0]) if row else None
    def persist(self,db,sid,data):db.execute('INSERT INTO m3_sessions VALUES (?,?) ON CONFLICT(sample_id) DO UPDATE SET data=excluded.data',(sid,json.dumps(data,allow_nan=False)))
    def start(self,sid,req):
        s=self.store.get(sid)
        if not s['condition'] or s['state']!='SCREENING':raise HTTPException(409,'Save an M2 first condition before starting M3.')
        if self.get(sid):raise HTTPException(409,'M3 already initialized; reload it.')
        config=self.store.config(s['config_id']);cond=s['condition'];reference=config['dictionaries']['methods']['screening'];col=next(c for c in config['dictionaries']['columns'] if c['column_id']==cond['column_id'])
        method={k:deepcopy(reference[k]) for k in ['flow_mL_min','column_temp_C','gradient','detection']}
        method.update(method_kind='screening',column_id=cond['column_id'],column={'name':col['name'],**col['analytical_dimensions']},mobile_phase_id=cond['line'])
        method['detection']={'uv_nm':[req.uv_wavelength_nm],'target_basis':'largest_uv_area'}
        session={'id':identifier('M3'),'mock':True,'config_id':s['config_id'],'property_set_id':s['properties']['id'],'rules':module_rules(config,'M3',DEFAULTS),
         'timing':req.model_dump(exclude={'expected_revision'}),'screen_method':method,'method':deepcopy(method),'status':'awaiting_load',
         'context':{'condition':cond,'tried':[cond],'run_kind':'screening','reinject':0,'wash':0,'halving':0,'saturation':0,'injection_uL':5},'runs':[],'last_decision':None}
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,'SCREENING');self.persist(db,sid,session)
            self.store.decision(db,sid,s['config_id'],'PREPARE_AND_LOAD_A','Initialize MOCK Instrument A screening; timing supplied explicitly.',session,module='M3',engine_version=DEFAULTS['version'])
        return self.response(sid)
    def response(self,sid):
        sample=self.store.get(sid)
        return {'sample':sample,'m3':self.get(sid),'method_dictionary':self.store.config(sample['config_id'])['dictionaries']}
    def restart(self,sid,request):
        sample=self.store.get(sid);old=self.get(sid)
        if not old or not old.get('mock') or old['status'] in ['running','dispatching'] or sample['state'] not in ['SCREENING','FOCUSING','PREP_PLANNED','ESCALATED']:
            raise HTTPException(409,'Only an idle mock session can restart; finish any pending run first.')
        if any(d['module']=='M7' and d['output'].get('locked_method') for d in sample['decisions']):
            raise HTTPException(409,'A locked production workflow cannot restart analytical screening.')
        archived=deepcopy(old);history=archived.pop('previous_sessions',[])
        cond=sample['condition'];method=deepcopy(old['screen_method'])
        new={'id':identifier('M3'),'mock':True,'config_id':old['config_id'],'property_set_id':old['property_set_id'],
             'rules':deepcopy(old['rules']),'timing':deepcopy(old['timing']),'screen_method':method,'method':deepcopy(method),
             'status':'awaiting_load','context':{'condition':cond,'tried':[cond],'run_kind':'screening','reinject':0,'wash':0,'halving':0,'saturation':0,'injection_uL':5},
             'runs':[],'last_decision':None,'previous_sessions':history+[archived]}
        registration=sample['registration'];registration['counters'].update(screen_attempts=1,reinject_per_condition=0,wash_per_condition=0,slope_halving=0)
        with self.store.connect() as db:
            self.store.guard(db,sid,request.expected_revision,sample['state'])
            db.execute("UPDATE samples SET state='SCREENING',data=? WHERE id=?",(json.dumps(registration),sid))
            self.persist(db,sid,new)
            self.store.decision(db,sid,sample['config_id'],'RESTART_MOCK_A','User restarted mock screening from saved M2 condition; previous session retained, M4 readiness reset.',
                {'archived_session':archived,'new_session_id':new['id'],'actor':self.actor()},module='M3',engine_version=DEFAULTS['version'])
        return self.response(sid)

    def submit(self,sid,req):
        s=self.store.get(sid);session=self.get(sid)
        if not session or session['status']!='awaiting_load' or s['revision']!=req.expected_revision or s['state'] not in ['SCREENING','FOCUSING']:raise HTTPException(409,'Reload the pending M3 method before submitting.')
        if not req.solution_prepared or not req.vial_loaded:raise HTTPException(409,'Confirm solution preparation and vial loading before submission.')
        if req.vial.conc_mg_mL!=1:raise HTTPException(422,'Mock screening uses the SOP 1 mg/mL normalization; prepare that concentration.')
        injection=req.injection_uL if req.injection_uL is not None else session['context']['injection_uL']
        if req.actual_volume_mL*1000<injection:raise HTTPException(422,'Insufficient declared solution volume for the selected injection.')
        if req.uv_wavelength_nm is not None:
            current=session['method'].get('detection',{})
            if current.get('target_basis')!='largest_uv_area':
                raise HTTPException(409,'Start a new UV-only round before changing a legacy method.')
            if session['runs'] and current['uv_nm']!=[req.uv_wavelength_nm]:
                raise HTTPException(409,'Wavelength is fixed after the first run. Start a new round to change it without reusing peak assignments.')
            detection={**current,'uv_nm':[req.uv_wavelength_nm]}
            session['method']['detection']=deepcopy(detection)
            session['screen_method']['detection']=deepcopy(detection)
            session['timing']['uv_wavelength_nm']=req.uv_wavelength_nm
        ctx=session['context'];ctx['injection_uL']=injection
        rid=str(uuid5(NAMESPACE_URL,f'{sid}/{session["id"]}/{req.expected_revision}'))
        request=RunRequest(request_id=rid,sample_id=sid,run_kind=ctx['run_kind'],attempt_no=len(ctx['tried']),vial=req.vial,
             injection_uL=ctx['injection_uL'],method=session['method'],scenario=req.scenario)
        # Stable key permits recovery if interrupted between gateway submission and persistence.
        with self.store.connect() as db:
            self.store.guard(db,sid,req.expected_revision,s['state'])
            for kind in ['prepare_solution','load_to_A']:
                task={'id':identifier('TASK'),'sample_id':sid,'type':kind,'status':'confirmed','confirmed_by':self.actor(),'confirmed_at':now(),
                      'mock':True,'actual_concentration_mg_mL':req.vial.conc_mg_mL,'actual_volume_mL':req.actual_volume_mL,'injection_uL':injection,'position':req.vial.position,'request_id':rid}
                self.store.append(db,'tasks',sid,task)
            session.update(status='dispatching',pending_request=request.model_dump(mode='json'));self.persist(db,sid,session)
            self.store.decision(db,sid,s['config_id'],'CONFIRM_LOAD_A','Confirmed preparation and loading before mock dispatch.',{'request':request.model_dump(mode='json')},module='M3',engine_version=DEFAULTS['version'])
        return self.dispatch(sid)
    def dispatch(self,sid):
        s=self.store.get(sid);session=self.get(sid)
        if session['status']!='dispatching':return self.response(sid)
        submitted=self.gateway.submit(RunRequest(**session['pending_request']))
        with self.store.connect() as db:
            self.store.guard(db,sid,s['revision'],s['state'])
            session.update(status='running',active_run=submitted['run_id']);session['runs'].append(submitted['run_id']);self.persist(db,sid,session)
            self.store.decision(db,sid,s['config_id'],'SUBMIT_MOCK_A','Submitted mock run after persisted task confirmations.',submitted,module='M3',engine_version=DEFAULTS['version'])
        return self.response(sid)
    def poll(self,sid):
        s=self.store.get(sid);session=self.get(sid)
        if not session:raise HTTPException(409,'Initialize M3 first.')
        if session['status']=='dispatching':return self.dispatch(sid)
        if session['status']!='running':return self.response(sid)
        run=self.gateway.get(session['active_run'])
        if run['status'] in ['queued','running','processing']:return {**self.response(sid),'instrument':run}
        config=self.store.config(s['config_id']);ctx=session['context']
        pending=session['pending_request']
        if (run['run_id']!=session['active_run'] or run.get('request')!=pending
            or (run['status']=='completed' and (run.get('result') or {}).get('executed_method')!=pending['method'])):
            verdict={'action':'escalate','rule':'M3_METHOD_MISMATCH','error_code':'M3_METHOD_MISMATCH',
                     'reason':'Returned run or method does not match the submitted recommendation. Review instrument data before proceeding; no M4 handoff is permitted.'}
        else:
            verdict=decide(run['result'],session,config,s['properties'],s['registration']['stability'],s['m2_decision']['output'].get('candidates',[])) if run['status']=='completed' else {'action':'escalate','rule':run.get('error',{}).get('code','I-CANCELLED'),'reason':run.get('error',{}).get('message','Mock run cancelled; no chemistry verdict.'),'error_code':run.get('error',{}).get('code','I-CANCELLED')}
        action=verdict['action'];session.update(last_decision=verdict,last_run=run)
        newstate='SCREENING';session['status']='awaiting_load'
        if action=='escalate':session['status']='escalated';newstate='ESCALATED'
        elif action=='ready_m4':session['status']='ready_m4';newstate='PREP_PLANNED';session['focused']=verdict['focused']
        elif action=='switch':
            ctx.pop('focused',None);ctx.pop('screen_rt',None);session.pop('focused',None)
            cond=verdict['condition'];ctx.update(condition=cond,run_kind='screening',reinject=0,wash=0,halving=0,saturation=0,injection_uL=5);ctx['tried'].append(cond)
            col=next(c for c in config['dictionaries']['columns'] if c['column_id']==cond['column_id']);session['method']=deepcopy(session['screen_method']);session['method'].update(column_id=col['column_id'],column={'name':col['name'],**col['analytical_dimensions']},mobile_phase_id=cond['line'])
        elif action in ['verify','halve']:
            newstate='FOCUSING'
            ctx['run_kind']='focused_verify';ctx['focused']=verdict['focused']
            if action=='verify':ctx['screen_rt']=verdict['screen_rt']
            else:ctx['halving']+=1
            session['method']['gradient']=verdict['focused']['gradient'];session['method']['method_kind']='focused_verify'
        elif action=='wash':
            ctx['wash']+=1;ctx['run_kind']='wash_diagnosis';session['method']['gradient']=[{'t_min':0,'B_pct':95},{'t_min':3,'B_pct':95}];session['method']['method_kind']='wash_diagnosis'
        else:
            if action=='dilute':ctx['saturation']+=1
            else:ctx['reinject']+=1
            ctx['injection_uL']*=verdict.get('factor',.5);ctx['run_kind']='reinject'
        registration=s['registration'];registration['counters'].update(screen_attempts=len(ctx['tried']),reinject_per_condition=ctx['reinject'],wash_per_condition=ctx['wash'],slope_halving=ctx['halving'])
        with self.store.connect() as db:
            self.store.guard(db,sid,s['revision'],s['state'])
            db.execute('UPDATE samples SET state=?,data=? WHERE id=?',(newstate,json.dumps(registration),sid))
            self.persist(db,sid,session)
            self.store.decision(db,sid,s['config_id'],action.upper(),verdict['reason'],{'verdict':verdict,'run':run,'context':ctx,'submitted_run_id':session['active_run']},error=verdict.get('error_code'),module='M3',rule_ids=[verdict['rule']],input_refs={'run_id':session['active_run'],'property_set_id':session['property_set_id']},engine_version=DEFAULTS['version'])
        return self.response(sid)
    def router(self):
        router=APIRouter()
        @router.get('/api/samples/{sid}/m3')
        def get(sid:str):return self.response(sid)
        @router.post('/api/samples/{sid}/m3/start')
        def start(sid:str,request:Start):return self.start(sid,request)
        @router.post('/api/samples/{sid}/m3/restart')
        def restart(sid:str,request:RevisionRequest):return self.restart(sid,request)
        @router.post('/api/samples/{sid}/m3/submit',status_code=202)
        def submit(sid:str,request:Submit):return self.submit(sid,request)
        @router.post('/api/samples/{sid}/m3/poll')
        def poll(sid:str):return self.poll(sid)
        return router
