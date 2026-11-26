"""Production qualification, explicit volume changes and legacy pending plans."""
from copy import deepcopy
import pytest
from test_m5 import setup,collect,purity,bbody
from test_m6 import review,action,fail_all


def replan(c,u,v,**kwargs):
    r=c.post(u.replace('/m5','/m6/replan-load'),json={'expected_revision':v['sample']['revision'],
        'parameters_reviewed':True,'change_reason':'Reviewed sample-specific injection limit',**kwargs})
    assert r.status_code==200,r.text
    return r.json()


def first_reviewed(tmp_path):
    c,u,v,app=setup(tmp_path)
    v=purity(c,u,collect(c,u,v));v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_for_production'
    return c,u,v,app


def test_initial_replan_preserves_one_percent_and_supersedes_only_unsubmitted_plan(tmp_path):
    c,u,v,app=setup(tmp_path);old=deepcopy(v['m5']);revision=v['sample']['revision']
    v=replan(c,u,v,max_injection_uL=5000)
    assert v['m5']['load']['load_mg']==old['load']['load_mg']==1
    assert v['m5']['plan']['load_policy']['max_injection_uL']==5000
    archived=next(s for s in v['history'] if s['id']==old['id'])
    assert archived['status']=='superseded' and archived['runs']==old['runs']
    assert all(s['reserved_crude_mg']==0 for s in v['history'])
    assert any(t.get('cancels_task_id')==old['pending_task']['id'] for t in v['sample']['tasks'])
    assert c.post(u.replace('/m5','/m6/replan-load'),json={'expected_revision':revision,
        'parameters_reviewed':True,'change_reason':'Stale edit','max_injection_uL':6000}).status_code==409


@pytest.mark.parametrize('limit',[0,-1,1000001])
def test_invalid_replan_limit_is_rejected_without_changes(tmp_path,limit):
    c,u,v,app=setup(tmp_path);before=c.get(u).json()
    assert c.post(u.replace('/m5','/m6/replan-load'),json={'expected_revision':v['sample']['revision'],
        'parameters_reviewed':True,'change_reason':'Invalid limit','max_injection_uL':limit}).status_code==422
    assert c.get(u).json()==before


def test_formal_candidate_replans_to_target_and_is_not_qualified_until_c_review(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);first=deepcopy(v['m5'])
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==8
    v=replan(c,u,v,max_injection_uL=5000)
    assert v['m5']['load']['load_mg']==pytest.approx((10-.68)/.68)
    assert v['m5']['load']['requires_qualification']
    assert c.post(u.replace('/m5','/m7/lock'),json={'expected_revision':v['sample']['revision']}).status_code==409
    assert c.post(u+'/submit-b',json=bbody(v,actual_volume_mL=.1)).status_code==422
    v=collect(c,u,v);before=c.get(u).json()
    assert c.post(u.replace('/m5','/m6/replan-load'),json={'expected_revision':v['sample']['revision'],
        'parameters_reviewed':True,'change_reason':'Too late','max_injection_uL':6000}).status_code==409
    assert c.get(u).json()==before
    v=purity(c,u,v);v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_to_lock'
    v=action(c,u,v,'/m7/lock')
    assert v['workflow']['locked_method']['load_mg']==pytest.approx((10-.68)/.68)
    assert next(s for s in c.get(u).json()['history'] if s['id']==first['id'])==first


def test_explicit_adoption_of_latest_dictionary_does_not_rewrite_m4_or_first_run(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);m4=c.get(u.replace('/m5','/m4')).json()['plan']
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    config=c.get('/api/config').json();old_config=deepcopy(config)
    config['dictionaries']['columns'][0]['preparative'].update(max_injection_uL=5000,reference_load_mg=200)
    r=c.post('/api/configs',json={'expected_active_config_id':config['config_version_id'],'config':config,
        'published_by':'Test operator','change_reason':'Update prep load profile'})
    assert r.status_code==201,r.text
    v=replan(c,u,v,use_current_dictionary=True)
    policy=v['m5']['plan']['load_policy']
    assert policy['max_injection_uL']==5000 and policy['reference_load_mg']==200
    assert policy['dictionary_config_id']==r.json()['config_version_id']
    assert c.get(u.replace('/m5','/m4')).json()['plan']==m4
    assert app.state.store.config(old_config['config_version_id'])==old_config


def test_legacy_one_mg_lock_can_be_replanned_but_is_retained_in_audit(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);first=deepcopy(v['m5'])
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    # Emulate a saved old-version lock and an already-created, unsubmitted 1 mg production plan.
    import json
    session=deepcopy(v['m5']);session['load']={'run_kind':'production','load_mg':1}
    w=deepcopy(v['workflow']);legacy={'id':'OLD-LOCK','method':first['plan']['method'],
        'load_mg':1,'collection':first['collection'],'purity_method':first['purity_method'],'source_session_id':first['id']}
    w['locked_method']=legacy
    with app.state.store.connect() as db:
        db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(session),session['id']))
        app.state.store.decision(db,v['sample']['id'],v['sample']['config_id'],'RETURN_B','Legacy fixture',w,module='M7')
    v=c.get(u).json();v=replan(c,u,v,max_injection_uL=5000)
    workflow=c.get(u.replace('/m5','/m6')).json()['workflow']
    assert workflow['locked_method'] is None
    assert workflow['previous_locked_methods']==[legacy]
    assert v['m5']['load']['load_mg']>1 and v['m5']['load']['requires_qualification']
    assert sum(s['reserved_crude_mg'] for s in v['history'])==1


def test_failed_formal_candidate_reduces_and_requires_requalification(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    v=purity(c,u,collect(c,u,v));v['m5']=fail_all(app,v);v,_=review(c,u,v,'overload')
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==4 and v['m5']['load']['requires_qualification']
    v=purity(c,u,collect(c,u,v));v,_=review(c,u,v)
    assert v['workflow']['status']=='ready_to_lock'
    v=action(c,u,v,'/m7/lock');assert v['workflow']['locked_method']['load_mg']==4
    assert v['workflow']['locked_method']['production_max_load_mg']==4
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==4
    assert c.get(u).json()['b_load_edit']['reviewed_max_load_mg']==4


def test_formal_load_edit_is_audited_and_qualifies_the_actual_submitted_load(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);first=deepcopy(v['m5'])
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    before=c.get(u).json();limits=before['b_load_edit']
    assert limits['editable'] and limits['max_load_mg']==8 and limits['max_injection_uL']==800
    assert c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=600)).status_code==422
    assert c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=801,load_adjustment_reason='Over volume limit')).status_code==422
    assert c.get(u).json()==before
    result=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=600,load_adjustment_reason='Review lower formal load'))
    assert result.status_code==202,result.text
    v=result.json();assert v['m5']['load']['requires_qualification']
    assert v['m5']['reserved_crude_mg']==6
    assert v['m5']['pending_request']['payload']['injection_mL']==pytest.approx(.6)
    assert any(d['next_action']=='ADJUST_B_LOAD' for d in v['sample']['decisions'])
    v=c.post(u+'/poll').json();v=purity(c,u,v);v,_=review(c,u,v)
    v=action(c,u,v,'/m7/lock');assert v['workflow']['locked_method']['load_mg']==6
    assert next(s for s in c.get(u).json()['history'] if s['id']==first['id'])==first


def test_production_recommendation_returns_to_dictionary_but_target_is_not_a_hard_limit_after_one_off_reduction(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    r=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=600,load_adjustment_reason='Qualify 6 mg'))
    assert r.status_code==202,r.text
    v=purity(c,u,c.post(u+'/poll').json());v,_=review(c,u,v);v=action(c,u,v,'/m7/lock')
    locked=deepcopy(v['workflow']['locked_method']);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    before=c.get(u).json();assert before['b_load_edit']['qualification_load_mg']==6
    expected=(10-.68-6*.68)/.68
    assert v['m5']['load']['load_mg']==pytest.approx(expected)
    assert before['b_load_edit']['max_injection_uL']==800
    r=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=801,load_adjustment_reason='Exceeds dictionary volume'))
    assert r.status_code==422
    assert c.get(u).json()==before
    r=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=300,load_adjustment_reason='Reduce this production injection'))
    assert r.status_code==202,r.text
    assert r.json()['m5']['load']['load_mg']==3 and r.json()['m5']['reserved_crude_mg']==3
    v=purity(c,u,c.post(u+'/poll').json());v,_=review(c,u,v)
    assert v['workflow']['locked_method']==locked
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==pytest.approx((10-.68-6*.68-3*.68)/.68)
    assert v['m5']['load']['load_mg']>3


def test_edit_cannot_bypass_reviewed_overload_reduction(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    v=purity(c,u,collect(c,u,v));v['m5']=fail_all(app,v);v,_=review(c,u,v,'overload')
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    v=replan(c,u,v,max_injection_uL=5000,use_current_dictionary=True)
    before=c.get(u).json();assert before['b_load_edit']['max_load_mg']==4
    assert before['m5']['load']['selection']['reviewed_max_load_mg']==4
    r=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=500,load_adjustment_reason='Attempt to undo reduction'))
    assert r.status_code==422
    assert c.get(u).json()==before
    # A lower one-off edit after replanning still retains the reviewed 4 mg
    # ceiling when the passing method is locked and production is planned.
    r=c.post(u+'/submit-b',json=bbody(v,injection_volume_uL=300,load_adjustment_reason='Lower this injection only'))
    assert r.status_code==202,r.text
    v=purity(c,u,c.post(u+'/poll').json());v,_=review(c,u,v)
    v=action(c,u,v,'/m7/lock')
    assert v['workflow']['locked_method']['production_max_load_mg']==4
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==4


@pytest.mark.parametrize('constraint,status', [('reference',422),('volume',422),('reviewed',422),('material',409),('vial',422)])
def test_unchanged_recommendation_is_revalidated_at_submission_without_mutating_rejected_history(tmp_path,constraint,status):
    import json
    c,u,v,app=setup(tmp_path);s=deepcopy(v['m5'])
    # Model saved or recovered plans whose default exceeds a current constraint.
    if constraint=='reference':s['plan']['load_policy']['reference_load_mg']=.5
    if constraint=='volume':s['plan']['load_policy']['max_injection_uL']=50
    if constraint=='reviewed':s['load']['selection']['reviewed_max_load_mg']=.5
    with app.state.store.connect() as db:
        if constraint=='material':
            prior=deepcopy(s);prior.update(id='PRIOR',plan_id='prior-plan',status='complete',reserved_crude_mg=99.5)
            db.execute('INSERT INTO m5_sessions VALUES (?,?,?)',(prior['id'],v['sample']['id'],json.dumps(prior)))
        db.execute('UPDATE m5_sessions SET data=? WHERE id=?',(json.dumps(s),s['id']))
    before=c.get(u).json()
    r=c.post(u+'/submit-b',json=bbody(before,actual_volume_mL=.01 if constraint=='vial' else 10))
    assert r.status_code==status,r.text
    assert c.get(u).json()==before


def test_locked_production_overload_archives_recipe_and_requires_requalification(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    v=purity(c,u,collect(c,u,v));v,_=review(c,u,v);v=action(c,u,v,'/m7/lock')
    locked=deepcopy(v['workflow']['locked_method']);v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    attempted=v['m5']['load']['load_mg']
    v=purity(c,u,collect(c,u,v));v['m5']=fail_all(app,v);v,_=review(c,u,v,'overload')
    assert v['workflow']['status']=='reduce_load' and v['workflow']['locked_method'] is None
    assert v['workflow']['previous_locked_methods']==[locked]
    v=action(c,u,v,'/m6/advance',parameters_reviewed=True)
    assert v['m5']['load']['load_mg']==pytest.approx(attempted/2)
    assert v['m5']['load']['requires_qualification']


def test_estimate_is_not_clamped_to_delivery_goal_and_accounting_does_not_mutate_history(tmp_path):
    c,u,v,app=first_reviewed(tmp_path);session=deepcopy(v['m5'])
    from purification.m6_service import M6Service
    # Changing the requested goal does not alter what an already-submitted B run injected.
    baseline=M6Service.estimate(None,session)
    session['plan']['calc_trace']['registration']['deliver_mg']=.1
    assert M6Service.estimate(None,session)==baseline
    assert baseline['estimated_passing_mass_mg']>.1
    actual=c.get(u).json()
    accounting=c.get(u.replace('/m5','/m6')).json()['mass_accounting']
    assert accounting['consistent']
    assert accounting['accepted_target_mg']==pytest.approx(.68)
    assert accounting['rows'][0]['injection_uL']==pytest.approx(100)
    assert c.get(u).json()==actual
