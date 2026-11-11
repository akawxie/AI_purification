import asyncio
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from purification.chemistry import basic_properties, canonical, parent_structure, resolve_inputs, valid_cas
from purification.main import create_app
from purification.models import CompoundInputs
from purification.predictor import hh_logd
from purification.storage import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "test.sqlite3")


@pytest.fixture
def client(store):
    return TestClient(create_app(store))


@pytest.fixture
def registration():
    return {"task_name":"Aspirin validation", "salt_form":"Free form", "crude_mg":100, "solvent":"DMSO",
            "conc_mg_mL":10, "stability":{"acid":"unknown","base":"sensitive","heat":"unknown","light":"unknown"},
            "target_purity_pct":95, "deliver_mg":20, "inputs":{"smiles":"CC(=O)Oc1ccccc1C(=O)O"}}


class FakeResolver:
    async def name(self, value):
        if value == "unavailable":
            raise ValueError("Name resolution unavailable")
        return {"ethanol":"OCC","aspirin":"CC(=O)Oc1ccccc1C(=O)O","opposite":"C[C@@H](O)C(=O)O"}[value], "test name resolver"

    async def pubchem(self, value):
        return "CCO", "test CAS resolver"

    async def image(self, value):
        return "CCN" if value == "b"*64 else "CCO", "test OCR"


async def resolve(config, **kwargs):
    return await resolve_inputs(CompoundInputs(**kwargs).model_dump(), config, FakeResolver())


@pytest.mark.parametrize("inputs", [{"smiles":"CCO"},{"name":"ethanol"},{"cas":"64-17-5"},{"image_id":"a"*64}])
async def test_any_one_identifier_is_sufficient(store, inputs):
    result = await resolve(store.config(), **inputs)
    assert result["consistent"]
    assert result["parent_smiles"] == "CCO"


async def test_all_evidence_and_mass_agree(store):
    result = await resolve(store.config(), smiles="OCC", name="ethanol", cas="64-17-5", image_id="a"*64, molecular_weight=46.069)
    assert result["consistent"] and len(result["evidence"]) == 4


@pytest.mark.parametrize("inputs", [
    {"smiles":"CCO","image_id":"b"*64}, {"smiles":"CCO","name":"aspirin"},
    {"smiles":"CCO","molecular_weight":180.16}, {"smiles":"CCO","name":"unavailable"},
    {"smiles":"CCO","cas":"64-17-6"}, {"molecular_weight":46.069},
    {"smiles":"C[C@H](O)C(=O)O","name":"opposite"}, {"smiles":"CCO arbitrary title"},
    {"smiles":"CCO.CCN"}, {"smiles":"CC*"}, {"smiles":"CC>>CO"}
])
async def test_bad_or_inconsistent_evidence_blocks(store, inputs):
    result = await resolve(store.config(), **inputs)
    assert not result["consistent"]
    assert any(c["status"] == "fail" for c in result["checks"])


def test_salt_removal_isotope_and_stereo():
    assert parent_structure(canonical("CC[NH3+].[Cl-]")) == "CCN"
    assert parent_structure(canonical("[13CH3]CO")) != parent_structure(canonical("CCO"))
    assert canonical("C[C@H](O)C(=O)O") != canonical("C[C@@H](O)C(=O)O")


async def test_salt_mass_basis(store):
    assert (await resolve(store.config(), smiles="CC[NH3+].[Cl-]", molecular_weight=81.54, mass_basis="submitted_average"))["consistent"]
    assert not (await resolve(store.config(), smiles="CC[NH3+].[Cl-]", molecular_weight=81.54))["consistent"]


def test_descriptors_and_ions(store):
    props = basic_properties("CC(=O)Oc1ccccc1C(=O)O", store.config())
    assert props["formula"] == "C9H8O4"
    assert props["mono_mass"] == pytest.approx(180.042259, abs=1e-5)
    assert props["tpsa"] == pytest.approx(63.60)
    assert props["aromatic_rings"] == 1
    assert props["target_ions"][0]["mz"] == pytest.approx(181.049535, abs=1e-5)
    assert len(basic_properties("C"*60, store.config())["target_ions"]) == 5
    assert basic_properties("C[N+](C)(C)C", store.config())["target_ions"] == []


def test_henderson_hasselbalch_at_pka():
    assert hh_logd(2, {"type":"acid","value":5}, 5) == pytest.approx(1.6990)
    assert hh_logd(2, {"type":"base","value":5}, 5) == pytest.approx(1.6990)
    assert hh_logd(2, {"type":"acid","value":-1000}, 14) < -1000


def resolve_sample(client, registration):
    created = client.post('/api/samples', json=registration)
    assert created.status_code == 201
    value = created.json()
    resolved = client.post(f"/api/samples/{value['id']}/resolve", json={"expected_revision":value["revision"]})
    assert resolved.status_code == 200
    return resolved.json()


def confirm_body(value):
    return {"expected_revision":value["revision"],"resolution_id":value["resolution"]["id"],"confirmed_by":"Test chemist","reviewed_structure":True}


def test_confirmation_cannot_bypass_mismatch(client, registration):
    registration["inputs"]["molecular_weight"] = 46
    value = resolve_sample(client, registration)
    response = client.post(f"/api/samples/{value['id']}/confirm", json=confirm_body(value))
    assert response.status_code == 409
    assert client.get(f"/api/samples/{value['id']}").json()["state"] == "REGISTERED"


def test_edit_invalidates_resolution_and_stale_confirmation(client, registration):
    value = resolve_sample(client, registration)
    registration["inputs"]["smiles"] = "CCO"
    update = client.put(f"/api/samples/{value['id']}", json={**registration,"expected_revision":value["revision"]})
    assert update.status_code == 200 and update.json()["resolution"] is None
    assert client.post(f"/api/samples/{value['id']}/confirm", json=confirm_body(value)).status_code == 409
    assert client.put(f"/api/samples/{value['id']}", json={**registration,"expected_revision":value["revision"]}).status_code == 409


def test_confirmation_import_and_restart(client, store, registration, monkeypatch):
    monkeypatch.setattr("purification.main.enrich_properties", lambda p, config: p)
    value = resolve_sample(client, registration)
    response = client.post(f"/api/samples/{value['id']}/confirm", json=confirm_body(value))
    assert response.status_code == 200
    confirmed = response.json()
    assert confirmed["state"] == "STRUCTURE_CONFIRMED"
    assert not confirmed["properties"]["ready_for_m2"]
    assert client.put(f"/api/samples/{value['id']}", json={**registration,"expected_revision":confirmed["revision"]}).status_code == 409
    data = {"expected_revision":confirmed["revision"],"parent_smiles":confirmed["compound"]["parent_smiles"],"engine_name":"Measured test fixture","engine_version":"1","source_reference":"Fixture, not experimental evidence","entered_by":"Chemist","all_sites_reviewed":True,"pka_sites":[{"type":"acid","value":3.5,"label":"carboxyl"}],"logd_ph2_0":1.1,"logd_ph10_5":-5}
    bad = {**data,"parent_smiles":"CCO"}
    assert client.post(f"/api/samples/{value['id']}/properties/import",json=bad).status_code == 422
    result = client.post(f"/api/samples/{value['id']}/properties/import",json=data)
    assert result.status_code == 200 and result.json()["properties"]["ready_for_m2"]
    restored = Store(store.path).get(value["id"])
    assert restored["properties"]["manual_provenance"]["entered_by"] == "Chemist"
    assert len(restored["decisions"]) == 5
    exported = client.get(f"/api/samples/{value['id']}/export").json()
    assert exported["config_snapshot"]["config_version_id"] == restored["config_id"]


def test_consistent_inputs_proceed_without_visual_approval(client, registration):
    value = resolve_sample(client, registration)
    body = {**confirm_body(value),"reviewed_structure":False}
    body.pop("confirmed_by")
    response = client.post(f"/api/samples/{value['id']}/confirm",json=body)
    assert response.status_code == 200
    assert response.json()["compound"]["confirmed_by"] is None
    assert response.json()["compound"]["confirmation_method"] == "input_consistency"


def test_storage_append_only(store, client, registration):
    value = resolve_sample(client, registration)
    with pytest.raises(sqlite3.IntegrityError):
        with store.connect() as db:
            db.execute("DELETE FROM decisions WHERE sample_id=?",(value["id"],))
    with pytest.raises(sqlite3.IntegrityError):
        with store.connect() as db:
            db.execute("UPDATE configs SET data='{}'")


def test_registration_constraints_and_image_validation(client, registration):
    assert client.post('/api/samples',json={**registration,"deliver_mg":101}).status_code == 422
    assert client.post('/api/samples',json={**registration,"target_purity_pct":101}).status_code == 422
    assert client.post('/api/images',files={'file':('x.png',b'not an image','image/png')}).status_code == 415
    assert client.get('/api/images/not-a-hash').status_code == 404


def test_manual_image_correction_bypasses_ocr(client, registration, tmp_path, monkeypatch):
    import purification.chemistry as chemistry
    monkeypatch.setattr(chemistry, 'DATA', tmp_path)
    (tmp_path / 'images').mkdir()
    image_id = 'a' * 64
    (tmp_path / 'images' / image_id).write_bytes(b'original retained')
    async def no_ocr(*args):
        raise AssertionError('Manual transcription must bypass OCR')
    monkeypatch.setattr(chemistry.Resolver, 'image', no_ocr)
    registration['inputs'] = {'image_id': image_id,
        'image_correction': 'C#CC1(O)CCC2C3CCC4=CC(=O)CCC4C3CCC21CC',
        'image_correction_reason': 'wrong smiles earlier'}
    result = resolve_sample(client, registration)
    assert result['resolution']['consistent']
    assert result['resolution']['evidence'][0]['source'] == 'Operator image transcription'


def test_image_correction_explains_missing_reason(client, registration):
    registration['inputs'] = {'image_id': 'a' * 64, 'image_correction': 'CCO'}
    result = client.post('/api/samples', json=registration)
    assert result.status_code == 422
    assert 'Enter a correction reason' in result.text


def test_edit_properties_save_reload_and_m2_handoff(client, store, registration, monkeypatch):
    monkeypatch.setattr('purification.main.enrich_properties', lambda p, config: p)
    value = resolve_sample(client, registration)
    value = client.post(f"/api/samples/{value['id']}/confirm", json=confirm_body(value)).json()
    original = value['properties']
    url = f"/api/samples/{value['id']}"
    body = dict(expected_revision=value['revision'], property_set_id=original['id'],
                pka_sites=[dict(type='acid', value=4.2, label='Reviewed acid')],
                logd_ph2_0=2.1, logd_ph10_5=-2.3, tpsa=123.4, logp=3.2,
                aromatic_rings=2, all_sites_reviewed=True)
    for invalid in ({'logd_ph2_0':None}, {'logd_ph10_5':31}, {'tpsa':-1},
                    {'aromatic_rings':1.5}, {'all_sites_reviewed':False}):
        assert client.post(url+'/properties/review', json={**body, **invalid}).status_code == 422
    response = client.post(url+'/properties/review', json=body)
    assert response.status_code == 200, response.text
    saved = response.json()
    p = saved['properties']
    assert p['ready_for_m2'] and p['strongest_acid_pka'] == 4.2
    assert p['strongest_base_pka'] is None
    assert p['review']['source_property_set_id'] == original['id']
    assert p['target_ions'] == original['target_ions']
    assert Store(store.path).get(value['id'])['properties'] == p
    with store.connect() as db:
        old = json.loads(db.execute('SELECT data FROM properties WHERE id=?', (original['id'],)).fetchone()[0])
    assert old == original
    assert client.post(url+'/properties/review', json=body).status_code == 409
    selected = client.post(url+'/m2/select', json={'expected_revision':saved['revision'], 'property_set_id':p['id']})
    assert selected.status_code == 200, selected.text
    assert selected.json()['condition']['line'] == 'M01'
    assert client.post(url+'/properties/review', json={**body, 'expected_revision':selected.json()['revision'], 'property_set_id':p['id']}).status_code == 409


def _review_setup(client, registration, monkeypatch, enrich):
    monkeypatch.setattr('purification.main.enrich_properties', enrich)
    value = resolve_sample(client, registration)
    value = client.post(f"/api/samples/{value['id']}/confirm", json=confirm_body(value)).json()
    p = value['properties']
    body = dict(expected_revision=value['revision'], property_set_id=p['id'],
                pka_sites=[dict(type=s['type'], label=s['label'], value=s['value']) for s in p['pka_sites'] or []],
                logd_ph2_0=1.0, logd_ph10_5=-1.0, tpsa=p['tpsa'], logp=p['logp'],
                aromatic_rings=p['aromatic_rings'], all_sites_reviewed=True)
    return f"/api/samples/{value['id']}/properties/review", body, p


def test_review_rejects_missing_pka_prediction_saved_as_no_sites(client, registration, monkeypatch):
    url, body, original = _review_setup(client, registration, monkeypatch, lambda p, config: p)
    assert original['pka_sites'] is None
    response = client.post(url, json=body)
    assert response.status_code == 422 and 'prediction is unavailable' in response.text


def test_review_requires_flagged_pka_to_change_and_keeps_site_provenance(client, registration, monkeypatch):
    flagged = dict(type='base', value=1.7, atom_index=2, model_atom_index=2, label='N atom 2', method='MolGpKa microscopic prediction')
    other = dict(type='acid', value=4.0, atom_index=5, model_atom_index=9, label='O atom 5', method='MolGpKa microscopic prediction')
    def enrich(p, config):
        p.update(pka_sites=[flagged, other], validation_flags=[dict(site=flagged, reason='implausible', status='proposed')])
        return p
    url, body, original = _review_setup(client, registration, monkeypatch, enrich)
    unchanged = client.post(url, json=body)
    assert unchanged.status_code == 422 and 'N atom 2' in unchanged.text and 'sanity check' in unchanged.text
    body['pka_sites'][0]['value'] = 10.7
    saved = client.post(url, json=body)
    assert saved.status_code == 200, saved.text
    p = saved.json()['properties']
    assert p['pka_sites'][0] == {**flagged, 'value': 10.7, 'method': 'User-reviewed value', 'predicted_value': 1.7}
    assert p['pka_sites'][1] == other
    assert p['strongest_base_pka'] == 10.7 and p['ready_for_m2']
    assert 'validation_flags' not in p and p['review']['resolved_validation_flags'][0]['site'] == flagged
    assert sorted(p['review']['changed_fields']) == ['logd_ph10_5', 'logd_ph2_0', 'pka_sites']


def test_review_does_not_report_unchanged_sites_as_changed(client, registration, monkeypatch):
    site = dict(type='acid', value=3.4, atom_index=12, model_atom_index=20, label='O atom 12', method='MolGpKa microscopic prediction')
    url, body, original = _review_setup(client, registration, monkeypatch, lambda p, config: {**p, 'pka_sites': [site]})
    saved = client.post(url, json=body)
    assert saved.status_code == 200, saved.text
    p = saved.json()['properties']
    assert p['pka_sites'] == [site] and 'pka_sites' not in p['review']['changed_fields']
