import copy
import pytest
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.m5 import initial_load, select_load, tube_verdict, RULES
from test_m4 import ready, payload


def setup(tmp_path,low=True):
    client,url,v,app=ready(tmp_path)
    saved=client.post(url+'/save',json=payload(v,accepted_assumptions=True)).json()
    url=url.replace('/m4','/m5')
    app.state.instrument_b.seconds=app.state.instrument_c.seconds=0
    r=client.post(url+'/start',json={'expected_revision':saved['sample']['revision'],'collector_delay_min':0})
    assert r.status_code==200,r.text
    return client,url,r.json(),app


def bbody(v,scenario='pass',**kw):
    return {'expected_revision':v['sample']['revision'],'solution_prepared':True,'vial_loaded':True,
        'position':'B01','rack':'R1','actual_volume_mL':10,'scenario':scenario,**kw}


def cbody(v,scenario='pass'):
    return {'expected_revision':v['sample']['revision'],'transfer_confirmed':True,'scenario':scenario,
        'items':[{'tube_id':i['tube_id'],'position':f'C-{n+1}'} for n,i in enumerate(v['m5']['pending_items'])]}


def collect(client,url,v,scenario='pass'):
    r=client.post(url+'/submit-b',json=bbody(v,scenario));assert r.status_code==202,r.text
    return client.post(url+'/poll').json()


def purity(client,url,v,scenario='pass'):
    r=client.post(url+'/submit-c',json=cbody(v,scenario));assert r.status_code==202,r.text
    return client.post(url+'/poll').json()


def test_dictionary_first_load_and_target_aware_limits():
    plan={'load_mg':100,'load_policy':{'reference_load_mg':100,'max_injection_uL':1000},
          'calc_trace':{'registration':{'crude_mg':100,'deliver_mg':20,'conc_mg_mL':10},
                        'area_pct':80,'recovery_fraction':.8}}
    before=copy.deepcopy(plan)
    first=initial_load(plan,100)
    assert first['load_mg']==pytest.approx(1)
    assert first['selection']['basis']=='dictionary_first_1_percent'
    assert initial_load(plan,.1)['load_mg']==pytest.approx(.1)
    plan['load_policy']['max_injection_uL']=50
    assert initial_load(plan,100)['load_mg']==pytest.approx(.5)
    final=select_load(plan,100,.05,1,'production')
    assert final['load_mg']==pytest.approx(.05/.64)
    assert final['load_mg']<1  # Never raise the last injection to a nominal floor.
    plan['load_policy']['max_injection_uL']=1000
    assert plan==before


def item():
    return {'status':'completed','by_column':[{'column':c,'main_peak':{'area_pct_220':99,'area_pct_254':99,'tailing':1.1,'tailing_type':'USP','height_mAU':800}} for c in ['PC1','PC2']]}


@pytest.mark.parametrize('field,value,status', [('area_pct_220',98.9,'fail'),('area_pct_254',98.9,'fail'),
    ('tailing',.8,'pass'),('tailing',1.8,'pass'),('tailing',1.81,'fail'),('height_mAU',300,'retest'),
    ('height_mAU',300.1,'pass'),('height_mAU',2000,'pass'),('height_mAU',2001,'retest'),
    ('tailing_type','asymmetry','indeterminate'),('area_pct_220',None,'indeterminate'),('height_mAU',float('nan'),'indeterminate')])
def test_purity_boundaries_all_columns_channels(field,value,status):
    x=item();x['by_column'][1]['main_peak'][field]=value;before=copy.deepcopy(x)
    assert tube_verdict(x,99,['PC1','PC2'])['status']==status
    # NaN is not equal to itself; check immutable structure with repr.
    assert repr(x)==repr(before)


def test_incomplete_and_conflicting_evidence():
    x=item();x['by_column'].pop();assert tube_verdict(x,99,['PC1','PC2'])['status']=='indeterminate'
    x=item();x['by_column'][0]['main_peak']['height_mAU']=200;x['by_column'][1]['main_peak']['height_mAU']=2500
    assert tube_verdict(x,99,['PC1','PC2'])['status']=='indeterminate'
    x=item();x['by_column'][0]['main_peak']['height_mAU']=200
    assert tube_verdict(x,99,['PC1','PC2'],1)['status']=='indeterminate'


def test_full_workflow_gates_persistence_reports_and_m6_handoff(tmp_path):
    client,url,v,app=setup(tmp_path)
    assert v['sample']['state']=='PREP_PLANNED'
    assert v['m5']['pending_task']['status']=='pending'
    assert v['m5']['load']['load_mg']==pytest.approx(v['plan']['load_mg']*.01)
    assert v['m5']['load']['selection']['basis']=='dictionary_first_1_percent'
    bad=bbody(v);bad['solution_prepared']=False
    assert client.post(url+'/submit-b',json=bad).status_code==422
    assert client.post(url+'/submit-b',json=bbody(v,actual_volume_mL=.0001)).status_code==422
    original=bbody(v);v=collect(client,url,v)
    assert client.post(url+'/submit-b',json=original).status_code==409
    assert v['sample']['state']=='PURITY_TESTING' and len(v['m5']['fractions'])==3
    assert client.post(url.replace('/m5','/m3/restart'),json={'expected_revision':v['sample']['revision']}).status_code==409
    bad=cbody(v);bad['items'][1]['position']=bad['items'][0]['position']
    assert client.post(url+'/submit-c',json=bad).status_code==422
    bad=cbody(v);bad['items'].pop();assert client.post(url+'/submit-c',json=bad).status_code==422
    v=purity(client,url,v)
    assert v['sample']['state']=='EVALUATING' and v['m5']['status']=='complete'
    assert all(f['verdict']['status']=='pass' for f in v['m5']['fractions'].values())
    assert client.post(url+'/poll').json()==v
    fresh=TestClient(create_app(Store(app.state.store.path)));assert fresh.get(url).json()==v
    export=client.get(url.replace('/m5','/export')).json();assert export['m5']==v['m5'] and len(export['m5_history'])==1
    f=next(iter(v['m5']['fractions'].values()));a=f['attempts'][0]
    report=client.get(url+f'/reports/{a["run_id"]}/{f["tube_id"]}');assert report.status_code==200 and report.json()['synthetic']
    assert report.json()['result']==a['result']
    assert client.get(url+f'/reports/{a["run_id"]}/UNKNOWN').status_code==404
    assert len([t for t in v['sample']['tasks'] if t.get('module')=='M5' and t['status']=='confirmed'])==2


def test_first_b_load_can_be_lowered_with_reason_and_is_audited(tmp_path):
    client,url,v,app=setup(tmp_path)
    recommended=v['m5']['load']['load_mg'];concentration=v['sample']['registration']['conc_mg_mL']
    adjusted=recommended/2;volume_uL=adjusted/concentration*1000
    r=client.post(url+'/submit-b',json=bbody(v,injection_volume_uL=volume_uL,
        load_adjustment_reason='Conservative first hardware transfer'))
    assert r.status_code==202,r.text
    data=r.json();payload=data['m5']['pending_request']['payload'];change=data['m5']['load']['operator_adjustment']
    assert payload['load_mg']==pytest.approx(adjusted)
    assert payload['injection_mL']==pytest.approx(volume_uL/1000)
    assert change['direction']=='decrease' and change['reason']=='Conservative first hardware transfer'
    assert any(d['next_action']=='ADJUST_B_LOAD' for d in data['sample']['decisions'])


def test_first_b_load_adjustment_requires_reason_and_respects_rechecked_limit(tmp_path):
    client,url,v,app=setup(tmp_path)
    concentration=v['sample']['registration']['conc_mg_mL'];recommended=v['m5']['load']['load_mg']
    no_reason=bbody(v,injection_volume_uL=recommended/concentration*500)
    assert client.post(url+'/submit-b',json=no_reason).status_code==422
    excessive=bbody(v,injection_volume_uL=(v['plan']['load_mg']+1)/concentration*1000,
        load_adjustment_reason='Attempt above automatic cap')
    r=client.post(url+'/submit-b',json=excessive)
    assert r.status_code==422 and 'dictionary reference, injection-volume, sample or reviewed overload limit' in r.text


@pytest.mark.parametrize('scenario,final', [('low_signal','pass'),('saturated','pass'),('persistent_low','indeterminate'),('persistent_saturation','indeterminate')])
def test_signal_retest_once_and_original_evidence_retained(tmp_path,scenario,final):
    client,url,v,app=setup(tmp_path);v=collect(client,url,v);v=purity(client,url,v,scenario)
    assert v['m5']['status']=='awaiting_c'
    for x in v['m5']['pending_items']:
        assert x['attempt']==1
        assert (x['injection_uL'],x['dilution'])==((10,1) if 'low' in scenario else (5,2))
    v=purity(client,url,v,scenario)
    assert v['m5']['status']=='complete'
    assert all(f['verdict']['status']==final and len(f['attempts'])==2 for f in v['m5']['fractions'].values())
    assert len(v['m5']['runs'])==3


@pytest.mark.parametrize('scenario,first', [('mixed','fail'),('partial','indeterminate')])
def test_per_tube_failures_do_not_fail_entire_batch(tmp_path,scenario,first):
    client,url,v,app=setup(tmp_path);v=purity(client,url,collect(client,url,v),scenario)
    assert v['m5']['status']=='complete'
    verdicts=[f['verdict']['status'] for f in v['m5']['fractions'].values()]
    assert verdicts==[first,'pass','pass']


def test_no_collection_one_reviewed_retry_then_e10(tmp_path):
    client,url,v,app=setup(tmp_path);v=collect(client,url,v,'no_collection')
    assert v['m5']['status']=='awaiting_b' and v['m5']['no_collection_retries']==1
    assert v['b_load_edit']['editable'] is False
    before=client.get(url).json()
    assert client.post(url+'/submit-b',json=bbody(v,'no_collection',reviewed_collection=True,
        injection_volume_uL=50,load_adjustment_reason='Retry cannot change the submitted load')).status_code==409
    assert client.get(url).json()==before
    assert client.post(url+'/submit-b',json=bbody(v,'no_collection')).status_code==409
    assert client.post(url+'/submit-b',json=bbody(v,'no_collection',reviewed_collection=True)).status_code==202
    v=client.post(url+'/poll').json();assert v['sample']['state']=='ESCALATED'
    assert v['m5']['last_decision']['error_code']=='E10'
    assert v['m5']['reserved_crude_mg']==pytest.approx(v['m5']['load']['load_mg']*2)


@pytest.mark.parametrize('instrument', ['B','C'])
def test_dispatch_interruption_reuses_request_and_reservation(tmp_path,monkeypatch,instrument):
    client,url,v,app=setup(tmp_path)
    if instrument=='C':v=collect(client,url,v)
    g=app.state.instrument_b if instrument=='B' else app.state.instrument_c;orig=g.submit
    def interrupted(req):orig(req);raise RuntimeError('process interruption')
    monkeypatch.setattr(g,'submit',interrupted)
    with pytest.raises(RuntimeError):client.post(url+'/submit-'+instrument.lower(),json=bbody(v) if instrument=='B' else cbody(v))
    pending=client.get(url).json();assert pending['m5']['status']=='dispatching_'+instrument.lower()
    monkeypatch.setattr(g,'submit',orig)
    recovered=client.post(url+'/poll').json();assert recovered['m5']['status']=='running_'+instrument.lower()
    assert recovered['m5']['reserved_crude_mg']==pending['m5']['reserved_crude_mg']
    client.post(url+'/poll')
    with app.state.store.connect() as db:assert db.execute('SELECT count(*) FROM instrument_bc_runs WHERE instrument=?',(instrument,)).fetchone()[0]==1


@pytest.mark.parametrize('instrument,mutation', [('B','run_id'),('B','request'),('B','method'),('B','missing_method'),('B','duplicate_tube'),('B','wrong_mz'),('C','source'),('C','missing_tube'),('C','duplicate_tube')])
def test_mismatched_or_incomplete_evidence_blocks_acceptance(tmp_path,monkeypatch,instrument,mutation):
    client,url,v,app=setup(tmp_path)
    if instrument=='C':v=collect(client,url,v)
    g=app.state.instrument_b if instrument=='B' else app.state.instrument_c;orig=g.get
    def wrong(rid):
        r=orig(rid)
        if mutation=='run_id':r['run_id']='WRONG'
        elif mutation=='request':r['request']['sample_id']='OTHER'
        elif mutation=='method':r['result']['executed_method']['flow_mL_min']=999
        elif mutation=='missing_method':r['result'].pop('executed_method')
        elif mutation=='wrong_mz':r['result']['fractions'][0]['trigger_mz']=99999
        elif mutation=='source':r['result']['source_run_id']='OTHER'
        elif mutation=='missing_tube':r['result']['items'].pop()
        else:
            key='fractions' if instrument=='B' else 'items';r['result'][key].append(copy.deepcopy(r['result'][key][0]))
        return r
    monkeypatch.setattr(g,'get',wrong)
    client.post(url+'/submit-'+instrument.lower(),json=bbody(v) if instrument=='B' else cbody(v))
    result=client.post(url+'/poll').json();assert result['sample']['state']=='ESCALATED'
    assert result['m5']['runs'][-1]['accepted'] is False
    assert all(not f['attempts'] for f in result['m5']['fractions'].values())


@pytest.mark.parametrize('instrument,scenario', [('B','instrument_failure'),('B','cancelled'),('C','instrument_failure'),('C','cancelled')])
def test_instrument_failure_not_chemical_fail(tmp_path,instrument,scenario):
    client,url,v,app=setup(tmp_path)
    if instrument=='C':v=collect(client,url,v)
    v=collect(client,url,v,scenario) if instrument=='B' else purity(client,url,v,scenario)
    assert v['m5']['status']=='escalated'
    assert v['m5']['last_decision']['error_code'].startswith('I-')


def test_restart_archives_old_session_and_preserves_reserved_mass(tmp_path):
    client,url,v,app=setup(tmp_path,low=False);v=collect(client,url,v,'instrument_failure')
    old=copy.deepcopy(v['m5'])
    r=client.post(url.replace('/m5','/m3/restart'),json={'expected_revision':v['sample']['revision']});assert r.status_code==200
    assert client.get(url).json()['m5'] is None
    assert client.get(url).json()['history']==[old]
    assert client.post(url+'/submit-b',json=bbody(r.json())).status_code==409


def test_current_plan_required_and_assets_not_cached(tmp_path):
    client,url,v,app=ready(tmp_path);url=url.replace('/m4','/m5')
    assert client.post(url+'/start',json={'expected_revision':v['sample']['revision'],'collector_delay_min':0}).status_code==409
    assert client.get('/m5.js').headers['cache-control']=='no-store'


def test_only_low_signal_tube_is_retested(tmp_path,monkeypatch):
    client,url,v,app=setup(tmp_path);v=collect(client,url,v)
    g=app.state.instrument_c;original=g.get
    def one_low(rid):
        r=original(rid)
        if r['request']['payload']['items'][0]['attempt']==0:
            for c in r['result']['items'][0]['by_column']:c['main_peak']['height_mAU']=200
        return r
    monkeypatch.setattr(g,'get',one_low)
    v=purity(client,url,v);assert len(v['m5']['pending_items'])==1
    v=purity(client,url,v);assert v['m5']['status']=='complete'
    assert [len(f['attempts']) for f in v['m5']['fractions'].values()]==[2,1,1]


def test_material_budget_survives_repeated_failed_sessions(tmp_path):
    import json
    from test_m3 import submit_payload
    client,url,v,app=setup(tmp_path)
    load=v['m5']['load']['load_mg']
    session=copy.deepcopy(v['m5'])
    session['reserved_crude_mg']=v['sample']['registration']['crude_mg']-2*load
    with app.state.store.connect() as db:
        db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(session),session['id']))
    for n in range(2):
        v=collect(client,url,v,'instrument_failure')
        m3=url.replace('/m5','/m3');m4=url.replace('/m5','/m4')
        v=client.post(m3+'/restart',json={'expected_revision':v['sample']['revision']}).json()
        client.post(m3+'/submit',json=submit_payload(v));v=client.post(m3+'/poll').json()
        v=client.post(m4+'/save',json=payload(v,accepted_assumptions=True)).json()
        r=client.post(url+'/start',json={'expected_revision':v['sample']['revision'],'collector_delay_min':0})
        if n==1:
            assert r.status_code==409 and 'E09' in r.text
            break
        assert r.status_code==200,r.text
        v=r.json()
    assert sum(s['reserved_crude_mg'] for s in client.get(url).json()['history'])==pytest.approx(v['sample']['registration']['crude_mg'])


def test_reviewed_collection_retry_freezes_changed_settings(tmp_path):
    client,url,v,app=setup(tmp_path);v=collect(client,url,v,'no_collection')
    first=copy.deepcopy(v['m5']['runs'][0]['request'])
    r=client.post(url+'/submit-b',json=bbody(v,reviewed_collection=True,collector_delay_min=.5,mz_window=.2,intensity_threshold=4e6))
    assert r.status_code==202,r.text
    v=client.post(url+'/poll').json();assert v['m5']['status']=='awaiting_c'
    assert v['m5']['runs'][0]['request']==first
    assert v['m5']['runs'][1]['request']['payload']['collection']['intensity_threshold']==4e6
    f=next(iter(v['m5']['fractions'].values()));assert f['max_intensity']>=4e6


def test_printable_report_preserves_retest_evidence_and_does_not_mutate(tmp_path):
    client,url,v,app=setup(tmp_path)
    report_url=url+'/sessions/'+v['m5']['id']+'/report'
    assert 'No fractions recorded yet.' in client.get(report_url).text
    v=collect(client,url,v)
    v=purity(client,url,v,'low_signal')
    v=purity(client,url,v,'pass')
    before=client.get(url).json()
    report=client.get(report_url)
    assert report.status_code==200
    assert report.headers['content-type'].startswith('text/html')
    assert report.headers['cache-control']=='no-store'
    assert 'SIMULATED RESULTS' in report.text
    assert 'Attempt 1' in report.text and 'Attempt 2' in report.text
    for f in v['m5']['fractions'].values():
        assert f['tube_id'] in report.text
        for a in f['attempts']:assert a['run_id'] in report.text
    assert client.get(url).json()==before
    assert client.get(url+'/sessions/UNKNOWN/report').status_code==404
    fresh=TestClient(create_app(Store(app.state.store.path)))
    assert fresh.get(report_url).text==report.text


def test_printable_report_escapes_input_and_uses_saved_rules(tmp_path):
    from purification.m5_report import render_report
    client,url,v,app=setup(tmp_path)
    v=collect(client,url,v)
    v=purity(client,url,v,'partial')
    s=copy.deepcopy(v['m5'])
    s['plan']['method']['column']['name']='<script>alert("x")</script>'
    s['rules']['tailing']=[.6,1.6]
    s['rules']['height_max']=1700
    before=copy.deepcopy(s)
    report=render_report(v['sample'],s)
    assert '<script>' not in report and '&lt;script&gt;' in report
    assert '0.6–1.6' in report and '≤1700' in report
    assert s==before
