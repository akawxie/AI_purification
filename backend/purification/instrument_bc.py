"""Persistent mock B/C gateways. No network, raw-data integration or hardware."""
import json
import time
from copy import deepcopy
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import Field
from .models import Model
from .storage import identifier


class BCRequest(Model):
    request_id: UUID
    sample_id: str = Field(min_length=1)
    instrument: Literal['B','C']
    method: dict
    scenario: Literal['pass','fail','mixed','no_collection','no_target','low_signal','persistent_low','saturated','persistent_saturation','partial','instrument_failure','cancelled']='pass'
    payload: dict
    callback_url: None = None


def synthetic_result(req, rid):
    data=req['payload'];sc=req['scenario'];method=req['method']
    common={'synthetic':True,'executed_method':deepcopy(method),'raw_files':[f'mock://instrument-{req["instrument"].lower()}/{rid}/result.json']}
    if req['instrument']=='B':
        flow=method['flow_mL_min'];start=method['gradient'][1]['t_min']/2+1
        mz=data['collection']['targets'][0]['mz']
        delay=data['collection']['collector_delay_min']
        intensity=max(3e6,(data['collection']['intensity_threshold'] or 0)+1)
        fractions=[] if sc in ['no_collection','no_target'] else [
            {'tube_id':f'{rid}-{i+1:02d}','rack':data['rack'],'position':i+1,
             't_start_min':start+delay+i*5/flow,'t_end_min':start+delay+(i+1)*5/flow,'volume_mL':5,
             'trigger_mz':mz,'max_intensity':intensity} for i in range(3)]
        return {**common,'fractions':fractions,'uv_peak_present':sc!='no_target',
                'ms_trigger_events':[] if not fractions else [{'mz':mz,'t_start_min':start,'t_end_min':start+15/flow,'max_intensity':intensity}]}
    items=[]
    for index,item in enumerate(data['items']):
        attempt=item['attempt'];height=800
        if sc=='persistent_low' or (sc=='low_signal' and attempt==0):height=200
        if sc=='persistent_saturation' or (sc=='saturated' and attempt==0):height=2500
        by_column=[]
        for col in method['columns']:
            purity=90 if sc=='fail' or (sc=='mixed' and index==0 and col['id']=='PC2') else 99.5
            by_column.append({'column':col['id'],'main_peak':{'rt_min':5.4,'area_pct_220':purity,'area_pct_254':99.6,
                'tailing':1.1,'tailing_type':'USP','height_mAU':height}})
        items.append({'tube_id':item['tube_id'],'status':'failed' if sc=='partial' and index==0 else 'completed',
                      'by_column':by_column,'report_file':f'mock://instrument-c/{rid}/{item["tube_id"]}.json'})
    return {**common,'source_run_id':data['source_run_id'],'items':items}


class MockBC:
    def __init__(self,store,instrument,seconds=1):
        self.store,self.instrument,self.seconds=store,instrument,seconds
        with store.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS instrument_bc_runs (id TEXT PRIMARY KEY, instrument TEXT, request_id TEXT UNIQUE, request TEXT, created REAL)')

    def submit(self,request):
        req=request.model_dump(mode='json')
        if req['instrument']!=self.instrument:raise HTTPException(422,'Wrong mock instrument.')
        body=json.dumps(req,sort_keys=True,allow_nan=False)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM instrument_bc_runs WHERE request_id=?',(req['request_id'],)).fetchone()
            if old:
                if old['request']!=body:raise HTTPException(409,'Request key reused with different payload.')
                return {'run_id':old['id'],'status':self._response(old)['status'],'mock':True}
            rid=identifier(self.instrument+'-MOCK')
            db.execute('INSERT INTO instrument_bc_runs VALUES (?,?,?,?,?)',(rid,self.instrument,req['request_id'],body,time.time()))
        return {'run_id':rid,'status':'queued','mock':True}

    def _response(self,row):
        req=json.loads(row['request']);phase=min(3,max(0,int((time.time()-row['created'])/self.seconds))) if self.seconds else 3
        out={'run_id':row['id'],'request':req,'mock':True,'status':['queued','running','processing','completed'][phase]}
        if phase==3:
            if req['scenario']=='instrument_failure':out.update(status='failed',error={'code':'I-001','message':'Simulated instrument failure.'})
            elif req['scenario']=='cancelled':out.update(status='cancelled',error={'code':'I-CANCELLED','message':'Mock run cancelled.'})
            else:out['result']=synthetic_result(req,row['id'])
        return out

    def get(self,rid):
        with self.store.connect() as db:row=db.execute('SELECT * FROM instrument_bc_runs WHERE id=? AND instrument=?',(rid,self.instrument)).fetchone()
        if not row:raise HTTPException(404,'Mock run not found.')
        return self._response(row)

    def router(self):
        router=APIRouter()
        # Submission is deliberately only exposed through M5's task and method
        # gates. This read endpoint is sufficient to inspect integration evidence.
        @router.get('/api/v1/runs/{rid}')
        def get(rid:str):return self.get(rid)
        return router
