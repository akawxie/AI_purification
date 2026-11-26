import copy
import pytest
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.m4 import calculate, paired_column
from test_m3 import app_case, submit_payload, setup_case


def inputs(cid='C01'):
    _, _, req=setup_case();a=req['method']
    if cid=='C02':a.update(column_id=cid,column={**a['column'],'name':'Luna Omega Polar C18','particle_um':3})
    a['gradient']=[{'t_min':0,'B_pct':30},{'t_min':5.6,'B_pct':50},{'t_min':5.7,'B_pct':95},{'t_min':6.54,'B_pct':95}]
    return a,paired_column(a),{'analytical_dwell_mL':.15,'prep_dwell_mL':1}, {'crude_mg':100,'deliver_mg':20,'conc_mg_mL':50,'solvent':'DMSO'},80


@pytest.mark.parametrize('cid,length,load', [('C01',100,100),('C02',150,150)])
def test_sop_worked_examples_and_purity(cid,length,load):
    args=inputs(cid);before=copy.deepcopy(args);p=calculate(*args)
    assert args==before
    assert p['method']['flow_mL_min']==pytest.approx(31.8601134)
    assert p['load_mg']==pytest.approx(load)
    assert p['method']['gradient'][2]['t_min']-p['hold_min']==pytest.approx(5.6*length/50)
    assert p['required_crude_mg']==pytest.approx(31.25)
    assert p['estimated_injections']==2
    assert p['initial_load_mg']==load*.01
    assert p['production_candidate_cap_mL']*1000<=args[1]['max_injection_uL']
    assert p['load_policy']['basis']=='method_dictionary'
    assert p['method']['execution_enabled'] is False


@pytest.mark.parametrize('dwell,sign', [(0,1),(6.37202268431002,0),(20,-1)])
def test_dwell_compensation_sign_and_strict_gradient(dwell,sign):
    args=list(inputs());args[2]['prep_dwell_mL']=dwell;p=calculate(*args)
    if sign==1:assert p['hold_min']>0 and p['uncompensated_delay_min']==0
    if sign==0:assert abs(p['calc_trace']['signed_hold_min'])<1e-10
    if sign==-1:assert p['hold_min']==0 and p['uncompensated_delay_min']>0
    g=p['method']['gradient'];assert g[0]['t_min']==0
    assert all(b['t_min']>a['t_min'] for a,b in zip(g,g[1:]))


def test_material_shortfall_and_exact_boundary():
    args=list(inputs());args[3]['crude_mg']=31.25
    assert calculate(*args)['status']=='ready'
    args[3]['crude_mg']=31.24
    assert calculate(*args)['error_code']=='E09'


@pytest.mark.parametrize('area', [None,0,-1,101,float('nan'),float('inf'),True])
def test_missing_or_invalid_content_requires_review(area):
    args=list(inputs());args[-1]=area
    with pytest.raises(ValueError):calculate(*args)


def ready(tmp_path, scenarios=('pass',)):
    client,url,v,app=app_case(tmp_path)
    for scenario in scenarios:
        assert client.post(url+'/submit',json=submit_payload(v,scenario)).status_code==202
        v=client.post(url+'/poll').json()
    return client,url.replace('/m3','/m4'),v,app


def payload(v,**kw):return {'expected_revision':v['sample']['revision'],'prep_dwell_mL':1,'recovery_fraction':.8,**kw}


@pytest.mark.parametrize('scenarios', [('pass',),('early','pass'),('poor_resolution','poor_resolution','pass')])
def test_persistence_source_gradient_export_restart_and_no_execution(tmp_path,scenarios):
    client,url,v,app=ready(tmp_path,scenarios);body=payload(v)
    snapshot=client.get(url.replace('/m4','/export')).json()
    preview=client.post(url+'/preview',json=body);assert preview.status_code==200,preview.text
    p=preview.json()
    assert client.get(url.replace('/m4','/export')).json()==snapshot
    assert p['calc_trace']['analytical_method']['gradient']==v['m3']['focused']['gradient']
    assert p['source']['screening_run_id'] in v['m3']['runs']
    assert p['source']['focused_verified']==(len(scenarios)==3)
    assert client.post(url+'/save',json=body).status_code==422
    saved=client.post(url+'/save',json={**body,'accepted_assumptions':True});assert saved.status_code==200,saved.text
    data=saved.json();assert data['plan']['status']=='ready'
    assert data['sample']['state']=='PREP_PLANNED'
    assert data['sample']['tasks']==v['sample']['tasks']
    assert client.post(url+'/save',json={**body,'accepted_assumptions':True}).status_code==409
    fresh=TestClient(create_app(Store(app.state.store.path)))
    assert fresh.get(url).json()['plan']==data['plan']
    exported=fresh.get(url.replace('/m4','/export')).json();assert exported['m4']==data['plan']
    assert exported['m4_history']==[data['plan']]
    restarted=client.post(url.replace('/m4','/m3/restart'),json={'expected_revision':data['sample']['revision']})
    assert restarted.status_code==200
    assert client.get(url).json()['plan'] is None
    assert client.get(url).json()['plans']==[data['plan']]
    assert client.post(url+'/preview',json=payload(restarted.json())).status_code==409


def test_m4_gates_and_validation(tmp_path):
    client,url,v,app=app_case(tmp_path);url=url.replace('/m3','/m4')
    assert client.post(url+'/preview',json=payload(v)).status_code==409
    client.post(url.replace('/m4','/m3/submit'),json=submit_payload(v))
    v=client.post(url.replace('/m4','/m3/poll')).json()
    for patch in [{'prep_dwell_mL':-1},{'recovery_fraction':0},{'recovery_fraction':1.1},{'unexpected':True}]:
        assert client.post(url+'/preview',json=payload(v,**patch)).status_code==422
    assert client.post(url+'/preview',json=payload(v,expected_revision=1)).status_code==409


def test_e09_records_escalation_without_preparation(tmp_path):
    client,url,v,app=ready(tmp_path)
    body=payload(v,recovery_fraction=.001)
    preview=client.post(url+'/preview',json=body).json();assert preview['error_code']=='E09'
    assert client.get(url).json()['sample']['state']=='PREP_PLANNED'
    saved=client.post(url+'/save',json={**body,'accepted_assumptions':True}).json()
    assert saved['sample']['state']=='ESCALATED'
    assert saved['sample']['decisions'][-1]['error_code']=='E09'
    assert saved['sample']['tasks']==v['sample']['tasks']


def test_no_content_does_not_invent_zero_or_write_plan(tmp_path,monkeypatch):
    client,url,v,app=app_case(tmp_path);gateway=app.state.instrument_a;original=gateway.get
    def no_area(rid):
        run=original(rid)
        for table in run['result']['peak_tables']:
            for peak in table['peaks']:peak.pop('area_pct',None)
        return run
    monkeypatch.setattr(gateway,'get',no_area)
    client.post(url+'/submit',json=submit_payload(v));v=client.post(url+'/poll').json()
    assert v['m3']['status']=='ready_m4'
    url=url.replace('/m3','/m4')
    assert client.post(url+'/preview',json=payload(v)).status_code==422
    assert client.get(url).json()['plans']==[]
