"""One isolated API journey from registration through simulated delivery."""
from fastapi.testclient import TestClient
import pytest

from purification.main import create_app
from purification.storage import Store
from test_m2 import registered, reviewed
from test_m3 import submit_payload
from test_m4 import payload
from test_m5 import bbody, cbody


def post_ok(client, url, body):
    response=client.post(url,json=body)
    assert response.status_code in (200,201,202),response.text
    return response.json()


def complete_bc(client, base, value, injection_uL=None):
    reg=value['sample']['registration'];history=client.get(base).json()['history']
    available=(reg['crude_mg']-sum(s['reserved_crude_mg'] for s in history))/reg['conc_mg_mL']
    edit={'injection_volume_uL':injection_uL,'load_adjustment_reason':'One-off formal-load reduction'} if injection_uL is not None else {}
    post_ok(client,base+'/submit-b',bbody(value,actual_volume_mL=available,**edit))
    value=post_ok(client,base+'/poll',{})
    post_ok(client,base+'/submit-c',cbody(value))
    return post_ok(client,base+'/poll',{})


def review(client, base, value):
    session=value['m5']
    workflow=value.get('workflow') or next((d['output'] for d in reversed(value['sample']['decisions']) if d['module'] in ['M6','M7']),{})
    module='m7' if workflow.get('locked_method') and session['load']['run_kind']=='production' and not session['load'].get('requires_qualification') else 'm6'
    result=post_ok(client,base.replace('/m5',f'/{module}/review'),{
        'expected_revision':value['sample']['revision'],'session_id':session['id'],
        'diagnosis':'none','evidence_note':'End-to-end review of automated estimate and purity evidence',
        'estimate_reviewed':True})
    assert result['sample']['decisions'][-1]['module']==module.upper()
    return result


def advance(client, base, value, path):
    return post_ok(client,base.replace('/m5',path),{
        'expected_revision':value['sample']['revision'],'parameters_reviewed':True})


@pytest.mark.parametrize('guide,limit,concentration,formal_volume', [(False,1000,10,None),(True,800,10,None),(True,800,50,None),(True,1000,10,None),(True,5000,10,None),(True,1000,10,900),(True,800,20,700)],
    ids=['standard-delivery','20mg-dilute-five-injections','20mg-default-two-injections','20mg-four-injections','20mg-two-injections','one-off-900-restores-1000','620-recommendation-allows-700-and-counts-overage'])
def test_registration_to_target_aware_delivery(tmp_path, guide, limit, concentration, formal_volume):
    app=create_app(Store(tmp_path/'e2e.sqlite3'))
    app.state.instrument_a.seconds=app.state.instrument_b.seconds=app.state.instrument_c.seconds=0
    client=TestClient(app)
    config=client.get('/api/config').json()
    config['dictionaries']['columns'][0]['preparative']['max_injection_uL']=limit
    post_ok(client,'/api/configs',{'expected_active_config_id':config['config_version_id'],
        'published_by':'AUTOMATED TEST ACTOR','config':config,'change_reason':'End-to-end configured injection limit'})

    if guide:
        sample=post_ok(client,'/api/samples',{'task_name':'Workflow Example isolated verification',
            'salt_form':'Free form','crude_mg':50 if concentration==50 else 100,'solvent':'DMSO','conc_mg_mL':concentration,
            'stability':{'acid':'stable','base':'stable','heat':'unknown','light':'unknown'},
            'target_purity_pct':95,'deliver_mg':20,
            'inputs':{'smiles':'CC[C@]12CC[C@H]3[C@H]([C@@H]1CC[C@]2(C#C)O)CCC4=CC(=O)CC[C@H]34'}})
        sample=post_ok(client,f"/api/samples/{sample['id']}/resolve",{'expected_revision':sample['revision']})
        sample=post_ok(client,f"/api/samples/{sample['id']}/confirm",{'expected_revision':sample['revision'],
            'resolution_id':sample['resolution']['id'],'confirmed_by':'AUTOMATED TEST ACTOR','reviewed_structure':True})
        # Property prediction has its own tests. This journey uses explicitly
        # reviewed fixture properties to test the guide's scheduling path.
        sample=reviewed(client,sample)
    else:
        sample=reviewed(client,registered(client))
    sid=sample['id'];m2=f'/api/samples/{sid}/m2/select'
    sample=post_ok(client,m2,{'expected_revision':sample['revision'],'property_set_id':sample['properties']['id']})

    m3=f'/api/samples/{sid}/m3'
    value=post_ok(client,m3+'/start',{'expected_revision':sample['revision'],'dead_time_min':.28,
        'dwell_volume_mL':.15,'uv_ms_delay_min':.02})
    post_ok(client,m3+'/submit',submit_payload(value))
    value=post_ok(client,m3+'/poll',{})

    m4=f'/api/samples/{sid}/m4'
    value=post_ok(client,m4+'/save',payload(value,accepted_assumptions=True))
    m5=f'/api/samples/{sid}/m5'
    value=post_ok(client,m5+'/start',{'expected_revision':value['sample']['revision'],'collector_delay_min':0})
    first_load=value['m5']['load']
    assert value['plan']['estimated_injections']==(2 if concentration==50 or limit==5000 else 3 if concentration==20 else 5 if limit==800 else 4 if guide else 3)
    assert first_load['run_kind']=='qualification_production'
    assert first_load['load_mg']==value['plan']['load_mg']*.01
    assert first_load['selection']['basis']=='dictionary_first_1_percent'

    value=review(client,m5,complete_bc(client,m5,value))
    loads=[value['m5']['load']['load_mg']]
    totals=[value['workflow']['qualified_mass_mg']]
    assert value['workflow']['qualified_mass_mg']>0
    assert value['workflow']['status']=='ready_for_production'
    value=advance(client,m5,value,'/m6/advance')
    assert value['m5']['load']['requires_qualification'] and not value['workflow']['locked_method']
    value=review(client,m5,complete_bc(client,m5,value,formal_volume if concentration!=20 else None))
    loads.append(value['m5']['load']['load_mg'])
    totals.append(value['workflow']['qualified_mass_mg'])
    assert value['workflow']['status']=='ready_to_lock'

    value=post_ok(client,m5.replace('/m5','/m7/lock'),{'expected_revision':value['sample']['revision']})
    for _ in range(100):
        if value['workflow']['qualified_mass_mg']+1e-9>=value['sample']['registration']['deliver_mg']:
            break
        value=advance(client,m5,value,'/m6/advance')
        assert value['m5']['load']['load_mg']<=min(value['m5']['plan']['load_mg'],limit/1000*concentration)+1e-9
        if concentration==20:
            pending=client.get(m5).json()
            assert pending['m5']['load']['load_mg']/concentration*1000==pytest.approx(620.588235294118)
            assert pending['b_load_edit']['max_injection_uL']==800
            for volume,reason,revision,expected_status in [(801,'Beyond dictionary',pending['sample']['revision'],422),
                                                          (700,'',pending['sample']['revision'],422),
                                                          (700,'Stale edit',pending['sample']['revision']-1,409)]:
                rejected=client.post(m5+'/submit-b',json=bbody(pending,injection_volume_uL=volume,
                    load_adjustment_reason=reason,expected_revision=revision))
                assert rejected.status_code==expected_status,rejected.text
                assert client.get(m5).json()==pending
        value=review(client,m5,complete_bc(client,m5,value,700 if concentration==20 else None))
        loads.append(value['m5']['load']['load_mg'])
        totals.append(value['workflow']['qualified_mass_mg'])
    else:raise AssertionError('Target-aware production did not reach the delivery estimate.')

    if guide:
        expected={800:([1,8,8,8,3/.68],[.68,6.12,11.56,17,20]),
                  1000:([1,10,10,19.32/.68-20],[.68,7.48,14.28,20]),
                  5000:([1,19.32/.68],[.68,20])}
        expected_loads,expected_totals=([1,16,14],[.68,11.56,21.08]) if concentration==20 else ([1,9,10,20/.68-20],[.68,6.8,13.6,20]) if formal_volume else expected[5000 if concentration==50 else limit]
        assert loads==pytest.approx(expected_loads)
        assert totals==pytest.approx(expected_totals)
        if concentration==50:
            assert value['sample']['registration']['crude_mg']==50
            assert sum(loads)==pytest.approx(20/.68)
            assert 50-sum(loads)==pytest.approx(20.5882352941176)
        assert len(value['workflow']['qualified'])==3*len(loads)
        accounting=value['mass_accounting']
        assert accounting['consistent']
        assert [row['injected_total_mass_mg'] for row in accounting['rows']]==pytest.approx(loads)
        assert [row['injection_uL'] for row in accounting['rows']]==pytest.approx([m/concentration*1000 for m in loads])
        assert [row['cumulative_target_mg'] for row in accounting['rows']]==pytest.approx(totals)
        assert accounting['accepted_target_mg']==pytest.approx(expected_totals[-1])
        before_stop=client.get(m5).json()
        assert client.post(m5.replace('/m5','/m6/advance'),json={'expected_revision':value['sample']['revision'],'parameters_reviewed':True}).status_code==409
        assert client.get(m5).json()==before_stop

    qualified=list(value['workflow']['qualified'])
    value=post_ok(client,m5.replace('/m5','/m7/pool'),{'expected_revision':value['sample']['revision'],
        'tube_ids':qualified,'vessel':'E2E-POOL','transfer_confirmed':True})
    registration=value['sample']['registration']
    value=post_ok(client,m5.replace('/m5','/m7/deliver'),{'expected_revision':value['sample']['revision'],
        'dry_mass_mg':registration['deliver_mg'],
        'drying_method':'rotary_evaporation' if registration['stability']['heat']=='stable' else 'freeze_drying',
        'salt_form':registration['salt_form'],'salt_conversion_confirmed':True,
        'evidence_note':'End-to-end final pooled dry weighing record','drying_and_weighing_confirmed':True})
    assert value['sample']['state']=='COMPLETED'
    assert value['workflow']['delivery']['variance_vs_estimate_mg']==pytest.approx(-1.08 if concentration==20 else 0,abs=1e-9)
    assert client.get(m5.replace('/m5','/m7/report')).status_code==200
