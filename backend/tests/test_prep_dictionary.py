"""Dictionary publication, immutable profiles and actual first-load integration."""
from copy import deepcopy
import pytest
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.prep_dictionary import validate_profile, default_profile
from test_m2 import registered, reviewed
from test_m3 import submit_payload
from test_m4 import payload


def test_published_prep_profile_drives_new_sample_and_remains_snapshotted(tmp_path):
    store=Store(tmp_path/'profile.sqlite');app=create_app(store);client=TestClient(app)
    app.state.instrument_a.seconds=0
    old=client.get('/api/config').json();new=deepcopy(old)
    column=new['dictionaries']['columns'][0]
    column['name']='User maintained C18'
    column['preparative'].update(reference_load_mg=240,max_injection_uL=150)
    response=client.post('/api/configs',json={'expected_active_config_id':old['config_version_id'],
        'config':new,'published_by':'AUTOMATED TEST ACTOR','change_reason':'Maintain measured preparative reference and volume limit'})
    assert response.status_code==201,response.text
    published=response.json()
    sample=reviewed(client,registered(client));sid=sample['id'];base=f'/api/samples/{sid}'
    sample=client.post(base+'/m2/select',json={'expected_revision':sample['revision'],
        'property_set_id':sample['properties']['id']}).json()
    value=client.post(base+'/m3/start',json={'expected_revision':sample['revision'],
        'dead_time_min':.28,'dwell_volume_mL':.15,'uv_ms_delay_min':.02}).json()
    assert client.post(base+'/m3/submit',json=submit_payload(value)).status_code==202
    value=client.post(base+'/m3/poll').json()
    result=client.post(base+'/m4/save',json=payload(value,accepted_assumptions=True))
    assert result.status_code==200,result.text
    value=result.json();plan=value['plan']
    assert plan['load_mg']==240
    assert plan['method']['column']['name']=='User maintained C18'
    assert plan['source']['prep_dictionary_config_id']==published['config_version_id']
    assert not any('pairing requires confirmation' in x for x in plan['warnings'])
    result=client.post(base+'/m5/start',json={'expected_revision':value['sample']['revision'],'collector_delay_min':0})
    assert result.status_code==200,result.text
    # 1% would be 2.4 mg; the configured 150 µL at 10 mg/mL caps it at 1.5 mg.
    assert result.json()['m5']['load']['load_mg']==pytest.approx(1.5)
    current=deepcopy(published);current['dictionaries']['columns'][0]['preparative']['reference_load_mg']=500
    assert client.post('/api/configs',json={'expected_active_config_id':published['config_version_id'],
        'config':current,'published_by':'AUTOMATED TEST ACTOR','change_reason':'Next sample reference'}).status_code==201
    assert client.get(base+'/m4').json()['plan']==plan
    assert store.config(old['config_version_id'])==old


@pytest.mark.parametrize('value',[0,-1,True,'100',None,float('nan'),float('inf')])
def test_prep_profile_rejects_invalid_values(value):
    profile=default_profile('C01');profile['reference_load_mg']=value
    with pytest.raises(ValueError):validate_profile(profile)


def test_restart_adds_only_missing_legacy_profiles(tmp_path):
    store=Store(tmp_path/'legacy.sqlite');legacy=store.config()
    legacy['config_version_id']='LEGACY-PREP'
    legacy['dictionaries']['columns'][0]['preparative']['reference_load_mg']=345
    del legacy['dictionaries']['columns'][1]['preparative']
    import json
    with store.connect() as db:
        db.execute('INSERT INTO configs VALUES (?,?)',('LEGACY-PREP',json.dumps(legacy)))
        db.execute("UPDATE settings SET value='LEGACY-PREP' WHERE key='active_config'")
    restored=Store(store.path)
    assert restored.config_id!='LEGACY-PREP'
    assert restored.config()['dictionaries']['columns'][0]['preparative']['reference_load_mg']==345
    assert restored.config()['dictionaries']['columns'][1]['preparative']==default_profile('C02')
    assert restored.config('LEGACY-PREP')==legacy


def test_researched_seed_defaults_and_old_seed_upgrade_preserve_user_changes(tmp_path):
    for cid in ['C01','C02','C03','C04','C05','C06']:
        p=default_profile(cid)
        assert p['reference_load_mg']==(150 if cid=='C02' else 100)
        assert p['max_injection_uL']==(1200 if cid=='C02' else 800)
    import json
    from purification.chemistry import digest
    store=Store(tmp_path/'seed.sqlite');old=store.config();old.pop('config_version_id')
    for c in old['dictionaries']['columns']:c['preparative'].update(reference_load_mg=100,max_injection_uL=1000)
    old_id='CFG-'+digest(old)[:12];old['config_version_id']=old_id
    with store.connect() as db:
        db.execute('INSERT INTO configs VALUES (?,?)',(old_id,json.dumps(old)))
        db.execute("UPDATE settings SET value=? WHERE key='active_config'",(old_id,))
    restored=Store(store.path)
    assert restored.config_id!=old_id and restored.config(old_id)==old
    custom=deepcopy(old);custom['dictionaries']['columns'][0]['preparative']['max_injection_uL']=750
    custom['config_version_id']='CUSTOM'
    with restored.connect() as db:
        db.execute('INSERT INTO configs VALUES (?,?)',('CUSTOM',json.dumps(custom)))
        db.execute("UPDATE settings SET value='CUSTOM' WHERE key='active_config'")
    assert Store(store.path).config()==custom
