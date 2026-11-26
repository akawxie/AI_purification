import copy
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.instrument_a import RunRequest, synthetic_result, MockA
from purification.m3 import DEFAULTS, decide, focused
from test_m2 import config, props, STABLE, registered, reviewed


def setup_case():
    c=config();cond={'column_id':'C01','line':'M01'}
    method={'method_kind':'screening','column_id':'C01','column':{'name':'Kinetex EVO C18','id_mm':4.6,'length_mm':50,'particle_um':2.6},'mobile_phase_id':'M01',**{k:c['dictionaries']['methods']['screening'][k] for k in ['flow_mL_min','column_temp_C','gradient','detection']}}
    session={'rules':copy.deepcopy(DEFAULTS),'screen_method':method,'timing':{'dead_time_min':.28,'dwell_volume_mL':.15,'uv_ms_delay_min':.02},'context':{'condition':cond,'tried':[cond],'run_kind':'screening','wash':0,'reinject':0,'halving':0,'saturation':0}}
    req={'request_id':str(uuid4()),'sample_id':'TEST','run_kind':'screening','attempt_no':1,'vial':{'position':'A1','conc_mg_mL':1,'solvent':'DMSO'},'injection_uL':5,'method':method,'targets':[{'mz':181.05,'adduct':'[M+H]+','polarity':'pos'}],'scenario':'pass'}
    return c,session,req


@pytest.mark.parametrize('scenario,action,rule',[
 ('pass','ready_m4','SCREEN_PASS'),('early','switch','F1'),('late','switch','F2'),
 ('tailing','escalate','M3_NO_CANDIDATE'),('fronting','reinject','F3_FRONT'),('weak_uv','reinject','F4'),
 ('saturated','dilute','F6'),('no_peak','wash','F5b'),('void_peak','switch','F1'),('ms_only','reinject','F4'),
 ('poor_resolution','verify','SCREEN_PASS'),('no_rs','ready_m4','SCREEN_PASS'),('ambiguous','escalate','M3_DATA_REVIEW')])
def test_fixture_verdicts(scenario,action,rule):
    c,s,r=setup_case();r['scenario']=scenario;result=synthetic_result(r,'FIXTURE')
    original=copy.deepcopy((result,s,c));v=decide(result,s,c,props(acid=4),STABLE,[])
    assert (v['action'],v['rule'])==(action,rule)
    assert (result,s,c)==original


@pytest.mark.parametrize('key,value,rule',[
 ('rt_min',.8,'SCREEN_PASS'),('rt_min',1.8,'SCREEN_PASS'),('tailing',.5,'SCREEN_PASS'),('tailing',2,'SCREEN_PASS'),
 ('height_mAU',500,'F4'),('height_mAU',2000,'SCREEN_PASS'),('tailing_type','asymmetry','M3_DATA_REVIEW')])
def test_boundaries(key,value,rule):
    c,s,r=setup_case();result=synthetic_result(r,'F');result['peak_tables'][0]['peaks'][0][key]=value
    assert decide(result,s,c,props(),STABLE,[])['rule']==rule


def test_focus_math():
    c,s,r=setup_case();f=focused(1.2,r['method'],s['timing'],s['rules'])
    assert f['elution_B_pct']==pytest.approx(41.9)
    assert f['duration_min']==pytest.approx(8.4)
    assert focused(1.2,r['method'],s['timing'],s['rules'],1)['duration_min']==pytest.approx(16.8)


def test_limits_and_priorities():
    c,s,r=setup_case();r['scenario']='early';result=synthetic_result(r,'F');result['peak_tables'][0]['peaks'][0]['height_mAU']=1
    assert decide(result,s,c,props(),STABLE,[])['rule']=='F1'
    s['context']['tried']=[{'column_id':x,'line':'M01'} for x in ['C01','C03','C04']]
    assert decide(result,s,c,props(),STABLE,[])['error_code']=='E03'
    s['context']['tried']=[s['context']['condition']]
    assert decide(result,s,c,props(),{**STABLE,'acid':'sensitive'},[])['error_code']=='M3_NO_CANDIDATE'
    s['context'].update(condition={'column_id':'C02','line':'M01'},tried=[{'column_id':'C02','line':'M01'}])
    assert decide(result,s,c,props(),STABLE,[])['error_code']=='E05'
    assert decide(result,s,c,props(base=8),STABLE,[])['condition']['line']=='M02'


def test_retry_and_verification_limits():
    c,s,r=setup_case();s['context']['reinject']=1;r['scenario']='weak_uv'
    assert decide(synthetic_result(r,'F'),s,c,props(),STABLE,[])['error_code']=='E04'
    s['context']['saturation']=1;r['scenario']='saturated'
    assert decide(synthetic_result(r,'F'),s,c,props(),STABLE,[])['error_code']=='M3_SATURATION'
    s['context']['run_kind']='wash_diagnosis';r['scenario']='no_peak'
    assert decide(synthetic_result(r,'F'),s,c,props(),STABLE,[])['error_code']=='E07'
    s['context'].update(run_kind='focused_verify',screen_rt=1.2,focused={});r['scenario']='poor_resolution'
    assert decide(synthetic_result(r,'F'),s,c,props(),STABLE,[])['action']=='halve'
    s['context']['halving']=1
    assert decide(synthetic_result(r,'F'),s,c,props(),STABLE,[])['action']=='escalate'


def app_case(tmp_path):
    app=create_app(Store(tmp_path/'test.sqlite'));app.state.instrument_a.seconds=0;client=TestClient(app)
    s=reviewed(client,registered(client));s=client.post(f"/api/samples/{s['id']}/m2/select",json={'expected_revision':s['revision'],'property_set_id':s['properties']['id']}).json()
    url=f"/api/samples/{s['id']}/m3"
    response=client.post(url+'/start',json={'expected_revision':s['revision'],'dead_time_min':.28,'dwell_volume_mL':.15,'uv_ms_delay_min':.02})
    assert response.status_code==200,response.text
    return client,url,response.json(),app


def submit_payload(v,scenario='pass'):
    return {'expected_revision':v['sample']['revision'],'solution_prepared':True,'vial_loaded':True,'actual_volume_mL':1,'vial':{'position':'A1','conc_mg_mL':1,'solvent':'DMSO'},'scenario':scenario}


def test_editable_injection_is_sent_retained_and_used_for_retry(tmp_path):
    client,url,v,app=app_case(tmp_path)
    sent=client.post(url+'/submit',json={**submit_payload(v,'saturated'),'injection_uL':12})
    assert sent.status_code==202,sent.text
    assert sent.json()['m3']['pending_request']['injection_uL']==12
    v=client.post(url+'/poll').json()
    first=copy.deepcopy(v['m3']['last_run'])
    assert first['request']['injection_uL']==12
    assert v['m3']['context']['injection_uL']==6
    tasks=[t for t in v['sample']['tasks'] if t.get('request_id')==first['request']['request_id']]
    assert tasks and all(t['injection_uL']==12 for t in tasks)
    sent=client.post(url+'/submit',json={**submit_payload(v),'injection_uL':8})
    assert sent.status_code==202,sent.text
    v=client.post(url+'/poll').json()
    assert v['m3']['last_run']['request']['injection_uL']==8
    assert app.state.instrument_a.get(first['run_id'])==first
    fresh=TestClient(create_app(Store(app.state.store.path)))
    assert fresh.get(url).json()['m3']['last_run']['request']['injection_uL']==8


@pytest.mark.parametrize('value,available',[(0,1),(-1,1),(101,1),('NaN',1),(10,.007)])
def test_invalid_or_unavailable_edited_injection_is_rejected_without_dispatch(tmp_path,value,available):
    client,url,v,app=app_case(tmp_path)
    body={**submit_payload(v),'injection_uL':value,'actual_volume_mL':available}
    response=client.post(url+'/submit',json=body)
    assert response.status_code==422,response.text
    assert client.get(url).json()==v


def test_gateway_idempotency_restart_and_contract(tmp_path):
    c,s,r=setup_case();store=Store(tmp_path/'g.sqlite');g=MockA(store,seconds=0);request=RunRequest(**r)
    first=g.submit(request);assert g.submit(request)['run_id']==first['run_id']
    assert MockA(store,seconds=0).get(first['run_id'])['result']['synthetic']
    with pytest.raises(Exception):g.submit(request.model_copy(update={'scenario':'late'}))
    client=TestClient(create_app(store));response=client.post('/mock/instrument-a/api/v1/runs',json=r);assert response.status_code==202
    r['method']['column']['length_mm']=100
    assert client.post('/mock/instrument-a/api/v1/runs',json=r).status_code==422


def test_end_to_end_pass_audit_tasks_and_poll_idempotency(tmp_path):
    client,url,v,app=app_case(tmp_path);body=submit_payload(v);body['vial_loaded']=False
    assert client.post(url+'/submit',json=body).status_code==409
    body['vial_loaded']=True;sent=client.post(url+'/submit',json=body);assert sent.status_code==202,sent.text
    assert client.post(url+'/submit',json=body).status_code==409
    result=client.post(url+'/poll').json();assert result['sample']['state']=='PREP_PLANNED';assert result['m3']['status']=='ready_m4'
    assert client.post(url+'/poll').json()==result
    assert result['sample']['registration']['counters']['screen_attempts']==1
    assert result['sample']['decisions'][-1]['module']=='M3'
    exported=client.get(url.replace('/m3','/export')).json();assert exported['m3']['last_run']['result']['synthetic']
    restarted=TestClient(create_app(Store(app.state.store.path)));assert restarted.get(url).json()['m3']==result['m3']


def test_early_retry_then_success(tmp_path):
    client,url,v,app=app_case(tmp_path)
    assert client.post(url+'/submit',json=submit_payload(v,'early')).status_code==202
    v=client.post(url+'/poll').json();assert v['m3']['context']['condition']['column_id']=='C02';assert v['sample']['registration']['counters']['screen_attempts']==2
    assert client.post(url+'/submit',json=submit_payload(v)).status_code==202
    v=client.post(url+'/poll').json();assert v['m3']['status']=='ready_m4'


def test_focus_halving_and_gateway_failure(tmp_path):
    client,url,v,app=app_case(tmp_path)
    for index in range(2):
        assert client.post(url+'/submit',json=submit_payload(v,'poor_resolution')).status_code==202
        v=client.post(url+'/poll').json();assert v['sample']['state']=='FOCUSING'
    assert v['m3']['context']['halving']==1
    assert client.post(url+'/submit',json=submit_payload(v)).status_code==202
    v=client.post(url+'/poll').json();assert v['sample']['state']=='PREP_PLANNED'


@pytest.mark.parametrize('scenario,expected',[('instrument_failure','I-001'),('cancelled','I-CANCELLED')])
def test_instrument_errors_are_not_chemical_failures(tmp_path,scenario,expected):
    client,url,v,app=app_case(tmp_path)
    client.post(url+'/submit',json=submit_payload(v,scenario));v=client.post(url+'/poll').json()
    assert v['m3']['last_decision']['error_code']==expected
    assert v['sample']['registration']['counters']['screen_attempts']==1


def test_dispatch_recovery_after_gateway_interruption(tmp_path,monkeypatch):
    client,url,v,app=app_case(tmp_path);gateway=app.state.instrument_a;original=gateway.submit
    def interrupted(request):
        original(request)
        raise RuntimeError('simulated process interruption after submit')
    monkeypatch.setattr(gateway,'submit',interrupted)
    with pytest.raises(RuntimeError):client.post(url+'/submit',json=submit_payload(v))
    pending=client.get(url).json();assert pending['m3']['status']=='dispatching'
    assert sum(t['status']=='confirmed' for t in pending['sample']['tasks'])==2
    monkeypatch.setattr(gateway,'submit',original)
    recovered=client.post(url+'/poll').json();assert recovered['m3']['status']=='running';assert len(recovered['m3']['runs'])==1
    assert client.post(url+'/poll').json()['m3']['status']=='ready_m4'
    with app.state.store.connect() as db:assert db.execute('SELECT count(*) FROM instrument_a_runs').fetchone()[0]==1


def test_gateway_lifecycle_without_sleep(tmp_path,monkeypatch):
    import purification.instrument_a as module
    c,s,r=setup_case();monkeypatch.setattr(module.time,'time',lambda:1000)
    g=MockA(Store(tmp_path/'lifecycle.sqlite'));rid=g.submit(RunRequest(**r))['run_id']
    for offset,status in enumerate(['queued','running','processing','completed']):
        monkeypatch.setattr(module.time,'time',lambda:1000+offset)
        assert g.get(rid)['status']==status


def test_selected_failure_blocks_focus_and_m4_until_passing_result(tmp_path):
    client,url,v,app=app_case(tmp_path)
    client.post(url+'/submit',json=submit_payload(v,'early'))
    failed=client.post(url+'/poll').json()
    assert failed['sample']['state']=='SCREENING'
    assert failed['m3']['last_decision']['rule']=='F1'
    assert 'focused' not in failed['m3'] and 'focused' not in failed['m3']['context']
    peak=failed['m3']['last_run']['result']['peak_tables'][0]['peaks'][0]
    assert peak['rt_min']==.5 and peak['height_mAU']==800
    client.post(url+'/submit',json=submit_payload(failed,'pass'))
    passed=client.post(url+'/poll').json()
    assert passed['sample']['state']=='PREP_PLANNED'
    assert passed['m3']['focused']['duration_min']==pytest.approx(8.4)
    assert passed['m3']['last_run']['result']['peak_tables'][0]['peaks'][0]['rt_min']==1.2


def test_restart_mock_preserves_prior_pass_and_reuses_m1(tmp_path):
    client,url,v,app=app_case(tmp_path)
    client.post(url+'/submit',json=submit_payload(v));passed=client.post(url+'/poll').json()
    old=passed['m3'];s=passed['sample']
    restarted=client.post(url+'/restart',json={'expected_revision':s['revision']})
    assert restarted.status_code==200
    new=restarted.json();assert new['sample']['state']=='SCREENING'
    assert new['m3']['status']=='awaiting_load' and 'focused' not in new['m3']
    assert new['m3']['previous_sessions'][0]['id']==old['id']
    assert new['sample']['properties']['id']==s['properties']['id']
    assert new['m3']['id']!=old['id']
    assert new['method_dictionary']['mobile_phases'][0]['a']
    assert client.post(url+'/restart',json={'expected_revision':s['revision']}).status_code==409
    client.post(url+'/submit',json=submit_payload(new,'early'))
    assert client.post(url+'/restart',json={'expected_revision':client.get(url).json()['sample']['revision']}).status_code==409
    failed=client.post(url+'/poll').json();assert failed['sample']['state']=='SCREENING'
    assert failed['m3']['last_decision']['rule']=='F1'
    assert failed['m3']['previous_sessions'][0]['last_run']['run_id']==old['last_run']['run_id']


@pytest.mark.parametrize('scenario', ['early', 'poor_resolution', 'weak_uv', 'no_peak'])
def test_recommended_sent_and_returned_method_match_each_run(tmp_path, scenario):
    client,url,v,app=app_case(tmp_path)
    prior_run=None
    for chosen in [scenario, 'pass']:
        recommended=copy.deepcopy(v['m3']['method'])
        injection=v['m3']['context']['injection_uL']
        kind=v['m3']['context']['run_kind']
        sent=client.post(url+'/submit',json=submit_payload(v,chosen)).json()
        rid=sent['m3']['active_run']
        actual=client.get('/mock/instrument-a/api/v1/runs/'+rid).json()
        assert actual['request']['method']==recommended
        assert actual['request']['injection_uL']==injection
        assert actual['request']['run_kind']==kind
        assert actual['result']['executed_method']==recommended
        assert rid!=prior_run
        v=client.post(url+'/poll').json()
        assert v['m3']['last_run']==actual
        assert client.post(url+'/poll').json()==v
        prior_run=rid
    if scenario=='early':
        assert recommended['column_id']=='C02'
        assert v['m3']['status']=='ready_m4'
    if scenario=='poor_resolution':
        assert kind=='focused_verify'
        assert recommended['gradient']!=v['m3']['screen_method']['gradient']


@pytest.mark.parametrize('mismatch', ['method', 'executed_method', 'run_id', 'sample_id', 'injection', 'missing_executed_method', 'missing_result', 'missing_request'])
def test_mismatched_instrument_response_blocks_m4(tmp_path,monkeypatch,mismatch):
    client,url,v,app=app_case(tmp_path)
    client.post(url+'/submit',json=submit_payload(v))
    gateway=app.state.instrument_a;original=gateway.get
    def wrong_result(rid):
        result=original(rid)
        if mismatch=='method':result['request']['method']['column_id']='C02'
        elif mismatch=='executed_method':result['result']['executed_method']['flow_mL_min']=1.0
        elif mismatch=='run_id':result['run_id']='WRONG'
        elif mismatch=='sample_id':result['request']['sample_id']='OTHER'
        elif mismatch=='injection':result['request']['injection_uL']=10
        elif mismatch=='missing_executed_method':result['result'].pop('executed_method')
        elif mismatch=='missing_result':result['result']=None
        else:result.pop('request')
        return result
    monkeypatch.setattr(gateway,'get',wrong_result)
    v=client.post(url+'/poll').json()
    assert v['m3']['status']=='escalated'
    assert v['m3']['last_decision']['error_code']=='M3_METHOD_MISMATCH'
    assert v['sample']['state']=='ESCALATED'
    assert 'focused' not in v['m3']
    audit=v['sample']['decisions'][-1]
    assert audit['output']['submitted_run_id']==v['m3']['active_run']
    assert audit['input_refs']['run_id']==v['m3']['active_run']
    assert audit['output']['run']==v['m3']['last_run']
    assert client.post(url+'/poll').json()==v
    exported=client.get(url.replace('/m3','/export')).json()
    assert exported['m3']['last_run']==v['m3']['last_run']


def test_ui_resources_do_not_cache_obsolete_workflow(tmp_path):
    client=TestClient(create_app(Store(tmp_path/'cache.sqlite')))
    for path in ['/', '/app.js?v=m3-flow-20261108-1', '/styles.css', '/trial-history.js', '/m4.js']:
        response=client.get(path)
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'


def test_asymmetric_focus_window_and_floor():
    c,s,r=setup_case()
    f=focused(1.2,r['method'],s['timing'],s['rules'])
    assert f['start_B_pct']==pytest.approx(21.9)
    assert f['end_B_pct']==pytest.approx(51.9)
    f=focused(.5,r['method'],s['timing'],s['rules'])
    assert f['start_B_pct']==5
    assert f['end_B_pct']==pytest.approx(f['elution_B_pct']+10)
    # Existing sessions keep their snapshotted symmetric rule.
    del s['rules']['window_B_below']
    assert focused(1.2,r['method'],s['timing'],s['rules'])['duration_min']==pytest.approx(5.6)
