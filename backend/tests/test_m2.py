import copy
import json

import pytest
from fastapi.testclient import TestClient
from purification.m2 import decide_m2, replay_m2, validate_config
from purification.storage import Store
from purification.main import create_app
from purification.bridge import ROOT


def config():
    c=json.loads((ROOT/'config/m1.json').read_text());c['config_version_id']='TEST-CONFIG';return c


def props(acid=None, base=None, low=2, high=3, tpsa=50, rings=1):
    sites=[]
    if acid is not None:sites.append({'type':'acid','value':acid})
    if base is not None:sites.append({'type':'base','value':base})
    return {'id':'PROP-TEST','pka_sites':sites,'strongest_acid_pka':acid,'strongest_base_pka':base,
            'logd_ph2_0':low,'logd_ph10_5':high,'tpsa':tpsa,'aromatic_rings':rings,
            'status':'reviewed','ready_for_m2':True,'target_ions':[{'adduct':'[M+H]+','mz':101,'polarity':'pos'}]}

STABLE={'acid':'stable','base':'stable','heat':'unknown','light':'unknown'}


@pytest.mark.parametrize('p,line,rule',[
    (props(base=6),'M02','L1'), (props(base=5.999),'M01','L4'),
    (props(acid=5),'M01','L2'),(props(acid=5.001),'M01','L4'),
    (props(acid=5,base=6),'M01','L3'),(props(),'M01','L4'),
])
def test_line_boundaries(p,line,rule):
    r=decide_m2(p,STABLE,config());assert r['status']=='ready'
    assert r['first_condition']['line']==line and rule in r['rule_ids']
    assert r['first_condition']['column_id']=='C01'


@pytest.mark.parametrize('p,risk,candidates',[
    (props(low=-.001),'C-a',['C02']), (props(low=0),'C-b',[]),
    (props(low=5),'C-b',[]),(props(low=5.001),'C-c',['C04','C03']),
    (props(low=6,rings=3),'C-c',['C03','C04']),
    (props(low=6,tpsa=140.001),'C-a',['C02']),
    (props(low=2,tpsa=140),'C-b',[]),
    (props(base=9,low=-5,high=3),'C-b',[]),
    (props(base=9,low=2,high=-1),'C-a',['C05']),
    (props(base=9,high=6,rings=4),'C-c',['C06']),
])
def test_risk_thresholds_selected_ph_and_candidates(p,risk,candidates):
    r=decide_m2(p,STABLE,config());assert r['diagnostics']['risk_rule']==risk
    assert r['first_condition']['column_id']=='C01'
    assert [x['column_id'] for x in r['candidates']]==candidates


def test_stability_overrides_and_both_blocked():
    r=decide_m2(props(base=9,low=-2,high=6),{**STABLE,'base':'sensitive'},config())
    assert r['diagnostics']['line']=='M01' and r['diagnostics']['risk_rule']=='C-a'
    assert r['rule_ids'][:2]==['L5','L1']
    r=decide_m2(props(acid=4),{**STABLE,'acid':'sensitive'},config())
    assert r['first_condition']['line']=='M02'
    r=decide_m2(props(),{**STABLE,'acid':'sensitive','base':'sensitive'},config())
    assert r['error_code']=='M2_NO_ALLOWED_LINE' and r['first_condition'] is None


@pytest.mark.parametrize('edit',[
    {'pka_sites':None}, {'logd_ph2_0':None}, {'logd_ph2_0':float('nan')},
    {'ready_for_m2':False}, {'status':'partial'}, {'target_ions':[]},
    {'strongest_base_pka':8}, {'aromatic_rings':True}, {'tpsa':-1},
])
def test_incomplete_unreviewed_or_inconsistent_properties_block(edit):
    r=decide_m2({**props(),**edit},STABLE,config());assert r['error_code']=='E02'
    assert r['first_condition'] is None


def test_absent_acid_base_is_not_missing_prediction():
    assert decide_m2(props(),STABLE,config())['diagnostics']['line_rule']=='L4'
    assert decide_m2({**props(),'pka_sites':None},STABLE,config())['error_code']=='E02'


def test_pure_deterministic_replay_and_candidate_option():
    c=config();p=props(low=5.5);before=copy.deepcopy((c,p,STABLE))
    assert decide_m2(p,STABLE,c)==decide_m2(p,STABLE,c)
    assert (c,p,STABLE)==before
    new=copy.deepcopy(c);new['config_version_id']='NEW';new['dictionaries']['thresholds']['logd_range']['value'][1]=6
    result=replay_m2(p,STABLE,c,new);assert result['changed']
    assert result['before']['diagnostics']['risk_rule']=='C-c' and result['after']['diagnostics']['risk_rule']=='C-b'
    c['dictionaries']['rules']['m2']['start_with_candidate']=True
    r=decide_m2(p,STABLE,c);assert r['first_condition']['column_id']=='C04'
    assert [x['column_id'] for x in r['candidates']]==['C01','C03']


def test_column_compatibility_config_validation():
    c=config();c['dictionaries']['rules']['m2']['candidate_rules'][1]['columns']=['C02']
    with pytest.raises(ValueError,match='incompatible'):validate_config(c)
    assert decide_m2(props(base=8),STABLE,c)['error_code']=='M2_CONFIG_INVALID'
    c=config();c['dictionaries']['mobile_phases'][1]['ph']=9
    with pytest.raises(ValueError,match='PropertySet'):validate_config(c)


def registered(client, stability=STABLE):
    p={'task_name':'M2 synthetic contract test','salt_form':'free','crude_mg':100,'solvent':'DMSO','conc_mg_mL':10,
       'stability':stability,'target_purity_pct':95,'deliver_mg':10,'inputs':{'smiles':'CC(=O)Oc1ccccc1C(=O)O'}}
    s=client.post('/api/samples',json=p).json()
    s=client.post(f"/api/samples/{s['id']}/resolve",json={'expected_revision':s['revision']}).json()
    s=client.post(f"/api/samples/{s['id']}/confirm",json={'expected_revision':s['revision'],'resolution_id':s['resolution']['id'],'confirmed_by':'AUTOMATED TEST ACTOR','reviewed_structure':True}).json()
    return s


def reviewed(client,s):
    p={'expected_revision':s['revision'],'parent_smiles':s['compound']['parent_smiles'],'engine_name':'Synthetic test','engine_version':'1',
       'source_reference':'Contract fixture, not scientific evidence','entered_by':'AUTOMATED TEST ACTOR','all_sites_reviewed':True,
       'pka_sites':[{'type':'acid','value':4,'label':'test acid'}],'logd_ph2_0':2,'logd_ph10_5':-3}
    r=client.post(f"/api/samples/{s['id']}/properties/import",json=p);assert r.status_code==200;return r.json()


def test_selection_is_persisted_once_tasks_export_and_restart(tmp_path):
    store=Store(tmp_path/'test.sqlite3');c=TestClient(create_app(store));s=reviewed(c,registered(c))
    req={'expected_revision':s['revision'],'property_set_id':s['properties']['id'],'selected_by':'Test operator'}
    url=f"/api/samples/{s['id']}/m2/select";r=c.post(url,json=req);assert r.status_code==200
    v=r.json();assert v['state']=='SCREENING' and v['condition']['column_id']=='C01'
    assert v['registration']['counters']['screen_attempts']==1
    assert len(v['tasks'])==1 and v['tasks'][0]['type']=='prepare_solution'
    assert v['m2_decision']['module']=='M2' and v['m2_decision']['input_refs']['property_set_id']==s['properties']['id']
    assert c.post(url,json=req).status_code==409
    assert Store(store.path).get(s['id'])['condition']==v['condition']
    assert c.get(f"/api/samples/{s['id']}/export").json()['m2_decision']==v['m2_decision']


def test_missing_properties_and_stability_escalation(tmp_path):
    c=TestClient(create_app(Store(tmp_path/'test.sqlite3')));s=registered(c)
    r=c.post(f"/api/samples/{s['id']}/m2/select",json={'expected_revision':s['revision'],'property_set_id':s['properties']['id'],'selected_by':'test'}).json()
    assert r['state']=='STRUCTURE_CONFIRMED' and r['m2_decision']['error_code']=='E02'
    assert r['condition'] is None and not r['tasks']
    s=reviewed(c,registered(c,{**STABLE,'acid':'sensitive','base':'sensitive'}))
    r=c.post(f"/api/samples/{s['id']}/m2/select",json={'expected_revision':s['revision'],'property_set_id':s['properties']['id'],'selected_by':'test'}).json()
    assert r['state']=='ESCALATED' and r['m2_decision']['error_code']=='M2_NO_ALLOWED_LINE'


def test_publish_config_binding_replay_and_restart(tmp_path):
    store=Store(tmp_path/'test.sqlite3');c=TestClient(create_app(store));s=reviewed(c,registered(c));old=store.config_id
    target=store.config();target['dictionaries']['thresholds']['logd_range']['value'][1]=1
    req={'expected_active_config_id':old,'published_by':'tester','change_reason':'Synthetic threshold replay, not calibrated','config':target}
    r=c.post('/api/configs',json=req);assert r.status_code==201,r.text;new=r.json()['config_version_id']
    assert c.get(f"/api/samples/{s['id']}").json()['config_id']==old
    assert c.get(f'/api/configs/{old}').json()['dictionaries']['thresholds']['logd_range']['value'][1]==5
    replay=c.post(f"/api/samples/{s['id']}/m2/replay",json={'target_config_id':new}).json()
    assert replay['changed'] and replay['before']['diagnostics']['risk_rule']=='C-b' and replay['after']['diagnostics']['risk_rule']=='C-c'
    assert Store(store.path).config_id==new
    assert c.post('/api/configs',json=req).status_code==409
    assert c.get(f"/api/samples/{s['id']}").json()['revision']==s['revision']


def test_legacy_config_is_not_silently_upgraded(tmp_path):
    c=config();del c['dictionaries']['rules']['m2']
    assert decide_m2(props(),STABLE,c)['error_code']=='M2_LEGACY_CONFIG'


def test_dictionary_publication_validation_and_saved_binding(tmp_path):
    store=Store(tmp_path/'dictionary.sqlite');client=TestClient(create_app(store));sample=registered(client)
    old=store.config_id;cfg=store.config();cfg['dictionaries']['columns'][0]['analytical_dimensions']['id_mm']=-1
    request={'expected_active_config_id':old,'published_by':'client-provided-name','change_reason':'Test dictionary','config':cfg}
    assert client.post('/api/configs',json=request).status_code==422
    assert store.config_id==old
    cfg['dictionaries']['columns'][0]['analytical_dimensions']['id_mm']=4.6
    cfg['dictionaries']['columns'][0]['name']='Test column label'
    result=client.post('/api/configs',json=request);assert result.status_code==201
    assert result.json()['created_by'].startswith('local-os:')
    assert store.get(sample['id'])['config_id']==old
    assert store.config(old)['dictionaries']['columns'][0]['name']=='Kinetex EVO C18'


def test_previous_bundled_solvent_default_advances_without_rewriting_history(tmp_path):
    from purification.chemistry import digest
    import json
    store = Store(tmp_path/'upgrade.sqlite')
    current_id = store.config_id
    previous = store.config()
    previous.pop('config_version_id')
    next(p for p in previous['dictionaries']['mobile_phases'] if p['id']=='M02')['b']='Acetonitrile; ammonia addition unconfirmed'
    old_id = 'CFG-'+digest(previous)[:12]
    previous['config_version_id']=old_id
    with store.connect() as db:
        db.execute('INSERT INTO configs VALUES (?,?)',(old_id,json.dumps(previous)))
        db.execute("UPDATE settings SET value=? WHERE key='active_config'",(old_id,))
    reopened = Store(store.path)
    assert reopened.config_id == current_id
    assert reopened.config(old_id) == previous
    assert next(p for p in reopened.config()['dictionaries']['mobile_phases'] if p['id']=='M02')['b']=='Acetonitrile'
