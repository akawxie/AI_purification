"""Persistent synthetic Instrument A gateway. No hardware/network dispatch."""
import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ConfigDict, model_validator
from .storage import identifier, now

SCENARIOS=['pass','early','late','tailing','fronting','weak_uv','saturated','no_peak','void_peak','ms_only','poor_resolution','no_rs','ambiguous','instrument_failure','cancelled']
class Vial(BaseModel):
    position:str=Field(min_length=1,max_length=80)
    conc_mg_mL:float=Field(gt=0,le=100,allow_inf_nan=False)
    solvent:str=Field(min_length=1,max_length=80)
class GradientPoint(BaseModel):
    t_min:float=Field(ge=0,le=120,allow_inf_nan=False)
    B_pct:float=Field(ge=0,le=100,allow_inf_nan=False)
class Column(BaseModel):
    name:str
    id_mm:float=Field(gt=0,le=10)
    length_mm:Literal[50]
    particle_um:float=Field(gt=0)
class Method(BaseModel):
    method_kind:str
    column_id:str
    column:Column
    mobile_phase_id:Literal['M01','M02']
    flow_mL_min:float=Field(gt=0,le=2,allow_inf_nan=False)
    column_temp_C:float=Field(ge=15,le=60,allow_inf_nan=False)
    gradient:list[GradientPoint]=Field(min_length=2)
    detection:dict
    @model_validator(mode='after')
    def gradient_order(self):
        if self.gradient[0].t_min!=0 or any(b.t_min<=a.t_min for a,b in zip(self.gradient,self.gradient[1:])):raise ValueError('Gradient times must start at zero and strictly increase.')
        return self
class TargetIon(BaseModel):
    adduct:str=Field(min_length=1)
    mz:float=Field(gt=0,le=10000,allow_inf_nan=False)
    polarity:Literal['pos','neg']

class RunRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:UUID
    sample_id:str=Field(min_length=1)
    run_kind:Literal['screening','reinject','wash_diagnosis','focused_verify']
    attempt_no:int=Field(ge=1,le=3)
    vial:Vial
    injection_uL:float=Field(gt=0,le=100,allow_inf_nan=False)
    method:Method
    targets:list[TargetIon]=Field(default_factory=list)  # archived MS requests only
    scenario:Literal['pass','early','late','tailing','fronting','weak_uv','saturated','no_peak','void_peak','ms_only','poor_resolution','no_rs','ambiguous','instrument_failure','cancelled']='pass'
    callback_url:None=None  # Poll-only mock; never send an arbitrary callback.


def synthetic_result(req,run_id):
    sc=req['scenario']; rt={'early':.5,'late':2.2,'void_peak':.28}.get(sc,1.2)
    if req['run_kind']=='focused_verify':rt=req['method']['gradient'][1]['t_min']/2
    if req['run_kind']=='wash_diagnosis':rt=2.5
    peak={'peak_no':1,'rt_min':rt,'area':1234.,'area_pct':85.,'height_mAU':{'weak_uv':300.,'saturated':2500.}.get(sc,800.),
          'width_min':.04,'tailing':{'tailing':2.5,'fronting':.3}.get(sc,1.1),'tailing_type':'USP',
          'rs_prev':None if sc=='no_rs' else .9 if sc=='poor_resolution' else 2.,'rs_next':None,'ms_mz':[t['mz'] for t in req.get('targets',[])]}
    absent=sc in ['no_peak','void_peak','ms_only'];peaks=[] if absent else [peak]
    if sc in ['poor_resolution','ambiguous']:peaks.append({**peak,'peak_no':2,'rt_min':rt+.02,'area_pct':15.})
    if req['method']['detection'].get('target_basis')=='largest_uv_area':
        channel=f"UV{req['method']['detection']['uv_nm'][0]}"
        if sc=='void_peak':peaks=[peak]
        if sc=='poor_resolution':peaks[1]['area']=200.
        for p in peaks:p.pop('ms_mz',None)
        return {'synthetic':True,'executed_method':deepcopy(req['method']),
            'peak_tables':[{'channel':channel,'peaks':peaks}],
            'target_peak':({'channel':channel,'peak_no':max(peaks,key=lambda p:p['area'])['peak_no'],'matched_by':'largest_uv_area'} if peaks and sc!='ambiguous' else None),'raw_files':[f'mock://instrument-a/{run_id}/result.json'],
            'software':{'name':'Synthetic UV-only Instrument A','version':'2.0'}}
    return {'synthetic':True,'executed_method':deepcopy(req['method']),'peak_tables':[{'channel':c,'peaks':peaks} for c in ['UV254','UV220']],
            'eic':[dict(t,found=sc!='no_peak',rt_min=rt+.02 if sc!='void_peak' else .28,intensity=3.1e6 if sc!='no_peak' else 0) for t in req['targets']],
            'target_peak':None if absent or sc=='ambiguous' else {'channel':'UV254','peak_no':1,'matched_by':'software'},
            'raw_files':[f'mock://instrument-a/{run_id}/result.json'],'software':{'name':'Synthetic Instrument A','version':'1.0'}}

class MockA:
    def __init__(self,store,seconds=1):
        self.store=store;self.seconds=seconds
        with store.connect() as db:db.execute('CREATE TABLE IF NOT EXISTS instrument_a_runs (id TEXT PRIMARY KEY, request_id TEXT UNIQUE, request TEXT, created REAL)')
    def submit(self,request):
        req=request.model_dump(mode='json');body=json.dumps(req,sort_keys=True)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM instrument_a_runs WHERE request_id=?',(req['request_id'],)).fetchone()
            if old:
                if old['request']!=body:raise HTTPException(409,'Idempotency key reused with different payload.')
                return {'run_id':old['id'],'status':self._response(old)['status'],'mock':True}
            rid=identifier('A-MOCK');db.execute('INSERT INTO instrument_a_runs VALUES (?,?,?,?)',(rid,req['request_id'],body,time.time()))
        return {'run_id':rid,'status':'queued','mock':True}
    def _response(self,row):
        req=json.loads(row['request']);elapsed=time.time()-row['created'];phase=int(elapsed/self.seconds) if self.seconds else 3
        status=['queued','running','processing','completed'][min(3,phase)]
        out={'run_id':row['id'],'status':status,'mock':True,'request':req,'created_at_epoch':row['created']}
        stamp=lambda offset: datetime.fromtimestamp(row['created']+offset,tz=timezone.utc).isoformat()
        if phase>=1:out['started_at']=stamp(self.seconds)
        if phase>=3:out['completed_at']=stamp(3*self.seconds)
        if status=='completed':
            if req['method']['column_id'] not in ['C01','C02','C03','C04','C05','C06'] or req['method']['mobile_phase_id']=='M02' and req['method']['column_id'] in ['C02','C03','C04']:
                out.update(status='failed',error={'code':'I-002','message':'Column not installed or incompatible with line.'})
            elif req['scenario']=='instrument_failure':out.update(status='failed',error={'code':'I-001','message':'Simulated instrument failure; no chemistry verdict.'})
            elif req['scenario']=='cancelled':out.update(status='cancelled')
            else:out['result']=synthetic_result(req,row['id'])
        return out
    def get(self,rid):
        with self.store.connect() as db:row=db.execute('SELECT * FROM instrument_a_runs WHERE id=?',(rid,)).fetchone()
        if not row:raise HTTPException(404,'Instrument A run not found.')
        return self._response(row)
    def router(self):
        router=APIRouter()
        @router.post('/api/v1/runs',status_code=202)
        def submit(request:RunRequest):return self.submit(request)
        @router.get('/api/v1/runs/{run_id}')
        def result(run_id:str):return self.get(run_id)
        return router
