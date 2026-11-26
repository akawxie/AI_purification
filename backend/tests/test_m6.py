import copy
import pytest
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from test_m5 import setup, collect, purity


def completed(tmp_path,low=True,scenario='pass'):
    c,u,v,app=setup(tmp_path,low)
    v=purity(c,u,collect(c,u,v),scenario)
    return c,u,v,app


def review(c,u,v,diagnosis='none'):
    s=v['m5']
    body={'expected_revision':v['sample']['revision'],'session_id':s['id'],
          'diagnosis':diagnosis,'evidence_note':'Reviewed low-confidence plan estimate and purity chromatograms','estimate_reviewed':True}
    r=c.post(u.replace('/m5','/m6/review'),json=body)
    assert r.status_code==200,r.text
    return r.json(),body


def action(c,u,v,path,**kw):
    r=c.post(u.replace('/m5',path),json={'expected_revision':v['sample']['revision'],**kw})
    assert r.status_code==200,r.text
    return r.json()


def test_dictionary_first_load_repeat_production_pool_delivery(tmp_path):
    c,u,v,app=completed(tmp_path)
    first_load=v['m5']['load']['load_mg']
    v,body=review(c,u,v);assert v['workflow']['status']=='ready_for_production'
    assert v['workflow']['qualified_mass_mg']>0
    assert c.post(u.replace('/m5','/m6/review'),json=body).status_code==409
    assert c.post(u.replace('/m5','/m7/lock'),json={'expected_revision':v['sample']['revision']}).status_code==409
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['requires_qualification'] and v['m5']['load']['load_mg']>first_load
    v=purity(c,u,collect(c,u,v));v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_to_lock'
    v=action(c,u,v,'/m7/lock');locked=copy.deepcopy(v['workflow']['locked_method'])
    for _ in range(100):
        if v['workflow']['qualified_mass_mg']+1e-9>=v['sample']['registration']['deliver_mg']:break
        v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
        assert v['m5']['load']['load_mg']<=locked['load_mg']
        v=purity(c,u,collect(c,u,v));v,_=review(c,u,v)
    assert v['workflow']['qualified_mass_mg']+1e-9>=v['sample']['registration']['deliver_mg']
    assert v['workflow']['locked_method']==locked
    ids=list(v['workflow']['qualified']);revision=v['sample']['revision']
    bad={'expected_revision':revision,'tube_ids':ids+['FAIL-TUBE'],'vessel':'POOL-1','transfer_confirmed':True}
    assert c.post(u.replace('/m5','/m7/pool'),json=bad).status_code==422
    v=action(c,u,v,'/m7/pool',tube_ids=ids,vessel='POOL-1',transfer_confirmed=True)
    assert v['sample']['state']=='DRYING'
    reg=v['sample']['registration'];drying='rotary_evaporation' if reg['stability']['heat']=='stable' else 'freeze_drying'
    v=action(c,u,v,'/m7/deliver',dry_mass_mg=reg['deliver_mg'],drying_method=drying,salt_form=reg['salt_form'],salt_conversion_confirmed=True,evidence_note='Simulated dry weighing',drying_and_weighing_confirmed=True)
    assert v['sample']['state']=='COMPLETED'
    fresh=TestClient(create_app(Store(app.state.store.path)))
    assert fresh.get(u.replace('/m5','/m6')).json()==v
    assert c.get(u.replace('/m5','/export')).json()['production']['status']=='delivered'
    report=c.get(u.replace('/m5','/m7/report'))
    assert 'SIMULATED' in report.text and 'POOL-1' in report.text and ids[0] in report.text
    assert c.post(u.replace('/m5','/m6/advance'),json={'expected_revision':v['sample']['revision'],'parameters_reviewed':True}).status_code==409


def test_estimate_review_and_stale_revision(tmp_path):
    c,u,v,app=completed(tmp_path)
    _,body=review(c,u,v)
    body['expected_revision']+=1
    assert c.post(u.replace('/m5','/m6/review'),json=body).status_code==409


def test_completed_m5_exposes_matching_m6_estimate_contract(tmp_path):
    c,u,v,app=completed(tmp_path)
    response=c.get(u.replace('/m5','/m6'))
    assert response.status_code==200,response.text
    data=response.json()
    passing={tube_id for tube_id,fraction in data['m5']['fractions'].items()
             if fraction['verdict']['status']=='pass'}
    estimated={fraction['tube_id'] for fraction in data['mass_estimate']['fractions']}
    assert data['contract_version']=='m6-1.5'
    assert data['m5']['status']=='complete'
    assert estimated==passing
    assert len(estimated)==3
    assert data['mass_estimate']['estimated_passing_mass_mg']>0


def test_manual_fraction_masses_are_not_accepted(tmp_path):
    c,u,v,app=completed(tmp_path);s=v['m5']
    before=c.get(u).json()
    r=c.post(u.replace('/m5','/m6/review'),json={'expected_revision':v['sample']['revision'],'session_id':s['id'],
        'masses':[{'tube_id':'manual','recovered_mg':1}],'evidence_note':'test','estimate_reviewed':True})
    assert r.status_code==422 and c.get(u).json()==before


def test_low_recovery_limit_and_saved_evidence(tmp_path):
    c,u,v,app=completed(tmp_path,False)
    for n in range(3):
        v,_=review(c,u,v,'low_recovery')
        if n==2:break
        assert v['workflow']['rounds']==n+1
        v=action(c,u,v,'/m6/advance',parameters_reviewed=True,collector_delay_min=.2,mz_window=.4,intensity_threshold=500)
        v=purity(c,u,collect(c,u,v))
    assert v['workflow']['error_code']=='E08' and v['sample']['state']=='ESCALATED'
    assert len(v['workflow']['reviews'])==3


@pytest.mark.parametrize('diagnosis,code',[('degradation','E11'),('rt_drift','E12')])
def test_escalation_excludes_mass(tmp_path,diagnosis,code):
    c,u,v,app=completed(tmp_path);v,_=review(c,u,v,diagnosis)
    assert v['workflow']['error_code']==code and not v['workflow']['qualified']


def test_boundary_fractions_separate_and_indeterminate_blocks(tmp_path):
    c,u,v,app=completed(tmp_path,False,'mixed');v,_=review(c,u,v,'edge_impurities')
    assert v['workflow']['status']=='ready_for_production' and len(v['workflow']['secondary'])==1
    assert len(v['workflow']['qualified'])==2


def fail_all(app,v):
    # Controlled fixture: terminal failed purity evidence for optimization branches.
    import json
    s=copy.deepcopy(v['m5'])
    for f in s['fractions'].values():f['verdict']={'status':'fail','reason':'Fixture: overloaded/coeluting peak'}
    with app.state.store.connect() as db:db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(s),s['id']))
    return s


@pytest.mark.parametrize('diagnosis,expected',[('overload','reduce_load'),('coelution','halve_gradient')])
def test_optimization_routes_preserve_evidence(tmp_path,diagnosis,expected):
    c,u,v,app=completed(tmp_path,False);v['m5']=fail_all(app,v);old=copy.deepcopy(v['m5'])
    v,_=review(c,u,v,diagnosis);assert v['workflow']['status']==expected
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    if diagnosis=='overload':assert v['m5']['load']['load_mg']==old['load']['load_mg']/2
    else:
        a=c.get(u.replace('/m5','/m3')).json()['m3'];assert a['context']['run_kind']=='focused_verify'
        assert v['sample']['state']=='FOCUSING'
    history=c.get(u).json()['history'];assert next(s for s in history if s['id']==old['id'])==old


def test_passing_formal_load_locks_only_after_its_own_review_and_locked_mutation(tmp_path):
    c,u,v,app=completed(tmp_path);first=v['m5']['load']['load_mg'];v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_for_production'
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    formal=v['m5']['load']['load_mg'];assert formal>first and not v['workflow']['locked_method']
    v=purity(c,u,collect(c,u,v));v,_=review(c,u,v)
    v=action(c,u,v,'/m7/lock')
    assert v['workflow']['locked_method']['load_mg']==formal
    # Controlled ledger fixture: leave a delivery remainder so the target-aware
    # locked production branch and drift protection are exercised.
    if v['workflow']['qualified_mass_mg']>=v['sample']['registration']['deliver_mg']:
        w=copy.deepcopy(v['workflow'])
        for item in w['qualified'].values():item['estimated_target_mg']*=.4
        w.update(last_action='PRODUCE',status='produce')
        with app.state.store.connect() as db:
            app.state.store.decision(db,v['sample']['id'],v['sample']['config_id'],'PRODUCE','Controlled remaining-target fixture',w,module='M7')
        v=c.get(u.replace('/m5','/m6')).json()
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    from test_m5 import bbody
    bad=bbody(v,collector_delay_min=.9)
    assert c.post(u+'/submit-b',json=bad).status_code==409
    assert c.post(u.replace('/m5','/m3/restart'),json={'expected_revision':v['sample']['revision']}).status_code==409
    v=purity(c,u,collect(c,u,v));v['m5']=fail_all(app,v);v,_=review(c,u,v,'unknown')
    assert v['workflow']['no_pass_streak']==1 and v['workflow']['status']=='produce'
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    v=purity(c,u,collect(c,u,v));v['m5']=fail_all(app,v);v,_=review(c,u,v,'unknown')
    assert v['workflow']['error_code']=='E12'


def test_legacy_m5_rules_can_advance_after_review(tmp_path):
    import json
    c,u,v,app=completed(tmp_path)
    legacy=copy.deepcopy(v['m5'])
    legacy['rules']={'version':'m5-1.1','tube_volume_mL':5,'low_load_fraction':.01,
        'height_min_exclusive':300,'height_max':2000,'tailing':[.8,1.8],
        'max_height_retests':1,'max_no_collection_retries':1}
    legacy['load']={'run_kind':'prep_first','load_mg':legacy['plan']['load_mg']*.01,'low_load':True}
    with app.state.store.connect() as db:
        db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(legacy),legacy['id']))
    v=c.get(u).json();v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_for_production'
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['sample']['state']=='PREP_PLANNED'
    assert v['m5']['load']['load_mg']>legacy['load']['load_mg']
    assert v['m5']['load']['requires_qualification']


def test_gradient_return_can_requalify_and_create_new_m4(tmp_path):
    from test_m3 import submit_payload
    from test_m4 import payload
    c,u,v,app=completed(tmp_path,False);old_plan=v['m5']['plan_id']
    v['m5']=fail_all(app,v);v,_=review(c,u,v,'coelution');v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    aurl=u.replace('/m5','/m3');a=c.get(aurl).json()
    app.state.instrument_a.seconds=0
    r=c.post(aurl+'/submit',json=submit_payload(a));assert r.status_code==202,r.text
    a=c.post(aurl+'/poll').json();assert a['m3']['status']=='ready_m4'
    m4url=u.replace('/m5','/m4');m4=c.get(m4url).json()
    r=c.post(m4url+'/save',json=payload(m4,accepted_assumptions=True));assert r.status_code==200,r.text
    assert r.json()['plan']['id']!=old_plan


def test_insufficient_remaining_crude_stops_before_dispatch(tmp_path):
    import json
    c,u,v,app=completed(tmp_path);v,_=review(c,u,v)
    s=v['m5'];s['reserved_crude_mg']=v['sample']['registration']['crude_mg']
    with app.state.store.connect() as db:db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(s),s['id']))
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['workflow']['error_code']=='E09' and v['m5']['id']==s['id']


def test_selectivity_return_and_exhaustion(tmp_path):
    import json
    c,u,v,app=completed(tmp_path,False)
    v['m5']=fail_all(app,v);v,_=review(c,u,v,'coelution')
    # Simulate the second reviewed coelution decision while retaining the real A candidate list.
    # Append-only decision fixture, as the production route itself would record.
    w=copy.deepcopy(v['workflow']);w['last_action']='SWITCH_SELECTIVITY';w['status']='switch_selectivity'
    with app.state.store.connect() as db:app.state.store.decision(db,v['sample']['id'],v['sample']['config_id'],'SWITCH_SELECTIVITY','Fixture second coelution',w,module='M6')
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['sample']['state'] in ['SCREENING','ESCALATED']
    if v['sample']['state']=='SCREENING':
        a=c.get(u.replace('/m5','/m3')).json()['m3']
        assert len(a['context']['tried'])==2 and a['context']['run_kind']=='screening'
    else:assert v['workflow']['error_code']=='E08'
