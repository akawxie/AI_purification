import copy
import pytest
from purification.m3 import target,DEFAULTS
from test_m3 import app_case


def result():
    return {'executed_method':{'detection':{'target_basis':'largest_uv_area','uv_nm':[230]}},
        'peak_tables':[{'channel':'UV230','peaks':[{'peak_no':1,'area':20,'height_mAU':900},{'peak_no':2,'area':100,'height_mAU':600}]},
                       {'channel':'UV254','peaks':[{'peak_no':3,'area':1000}]}]}


def test_area_not_height_and_only_selected_wavelength():
    r=result();before=copy.deepcopy(r);p,ch=target(r,None,DEFAULTS)
    assert p['peak_no']==2 and ch=='UV230' and r==before


@pytest.mark.parametrize('area',[20,None,-1,float('nan'),True])
def test_ties_or_invalid_area_require_review(area):
    r=result();r['peak_tables'][0]['peaks'][1]['area']=area
    assert target(r,None,DEFAULTS)==(None,None)


def test_missing_selected_channel_requires_review():
    r=result();r['peak_tables'].pop(0)
    assert target(r,None,DEFAULTS)==(None,None)


def test_editable_wavelength_saved_in_submitted_and_returned_method(tmp_path):
    from fastapi.testclient import TestClient
    from purification.main import create_app
    from purification.storage import Store
    from test_m3 import reviewed,registered,submit_payload
    app=create_app(Store(tmp_path/'uv.sqlite'));app.state.instrument_a.seconds=0;c=TestClient(app)
    s=reviewed(c,registered(c));s=c.post(f"/api/samples/{s['id']}/m2/select",json={'expected_revision':s['revision'],'property_set_id':s['properties']['id']}).json()
    u=f"/api/samples/{s['id']}/m3"
    body={'expected_revision':s['revision'],'dead_time_min':.28,'dwell_volume_mL':.15,'uv_wavelength_nm':230}
    bad={**body,'uv_wavelength_nm':180};assert c.post(u+'/start',json=bad).status_code==422
    v=c.post(u+'/start',json=body).json();assert v['m3']['method']['detection']['uv_nm']==[230]
    assert c.post(u+'/submit',json=submit_payload(v)).status_code==202
    v=c.post(u+'/poll').json();r=v['m3']['last_run']
    assert r['result']['peak_tables'][0]['channel']=='UV230'
    assert not r['request']['targets'] and 'eic' not in r['result']
    assert v['m3']['status']=='ready_m4'
    assert TestClient(create_app(Store(app.state.store.path))).get(u).json()['m3']['method']['detection']['uv_nm']==[230]


def test_review_page_wavelength_edit_is_dispatched_and_frozen(tmp_path):
    from test_m3 import submit_payload
    c,u,v,app=app_case(tmp_path)
    body={**submit_payload(v,'early'),'uv_wavelength_nm':220}
    bad={**body,'uv_wavelength_nm':450}
    assert c.post(u+'/submit',json=bad).status_code==422
    assert c.post(u+'/submit',json=body).status_code==202
    v=c.post(u+'/poll').json();run=copy.deepcopy(v['m3']['last_run'])
    assert run['request']['method']['detection']['uv_nm']==[220]
    assert run['result']['peak_tables'][0]['channel']=='UV220'
    assert v['m3']['screen_method']['detection']['uv_nm']==[220]
    assert v['m3']['method']['detection']['uv_nm']==[220]
    assert c.post(u+'/submit',json={**submit_payload(v),'uv_wavelength_nm':230}).status_code==409
    assert c.get(u).json()['m3']['last_run']==run
    assert c.post(u+'/submit',json={**submit_payload(v),'uv_wavelength_nm':220}).status_code==202
