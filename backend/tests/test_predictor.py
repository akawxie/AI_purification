"""Real pretrained-model execution and equivalence to upstream GCN forward."""
import sys
import types

import pytest
from rdkit import Chem

from purification.chemistry import basic_properties
from purification.predictor import enrich_properties, forward, predict_sites, runtime
from purification.storage import Store


def test_native_runner_matches_upstream(monkeypatch):
    # Replace only the obsolete scatter_add extension in the upstream network;
    # compare the unchanged upstream MessagePassing implementation against ours.
    from torch_geometric.utils import scatter
    shim = types.ModuleType("torch_scatter")
    shim.scatter_add = lambda src,index,dim=0,dim_size=None: scatter(src,index,dim=dim,dim_size=dim_size,reduce="sum")
    monkeypatch.setitem(sys.modules,"torch_scatter",shim)
    torch, get_sites, mol2vec, weights, _ = runtime()
    from utils.net import GCNNet
    for kind in ("acid","base"):
        model = GCNNet()
        model.load_state_dict(weights[kind])
        model.eval()
        for smiles in ("CC(=O)Oc1ccccc1C(=O)O", "c1ccncc1", "NCC(=O)O", "CCN"):
            mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
            for atom in sorted(set(get_sites(mol,acid_or_base=kind))):
                data = mol2vec(mol,atom)
                with torch.inference_mode():
                    assert forward(data,weights[kind],torch) == pytest.approx(model(data).item(),abs=1e-5)


def test_real_predictions_and_guarded_logd(tmp_path):
    config = Store(tmp_path / "prediction.sqlite3").config()
    aspirin = enrich_properties(basic_properties("CC(=O)Oc1ccccc1C(=O)O",config),config)
    assert aspirin["pka_sites"][0]["value"] == pytest.approx(3.3887,abs=0.002)
    assert aspirin["logd_ph2_0"] == pytest.approx(1.2927,abs=0.002)
    assert aspirin["status"] == "estimated_review_required"
    assert not aspirin["ready_for_m2"]
    glycine = enrich_properties(basic_properties("NCC(=O)O",config),config)
    assert len(glycine["pka_sites"]) == 2
    assert glycine["logd_ph2_0"] is None and glycine["logd_ph10_5"] is None
    assert not glycine["ready_for_m2"]
    benzene = enrich_properties(basic_properties("c1ccccc1",config),config)
    assert benzene["pka_sites"] == [] and benzene["logd_ph2_0"] is None
    for smiles in ("CCN", "CN(C)C", "CCN(CC)CC"):
        amine = enrich_properties(basic_properties(smiles,config),config)
        assert amine["validation_flags"] and amine["logd_ph2_0"] is None
        assert not amine["ready_for_m2"]


def test_permanent_ions_rejected():
    with pytest.raises(ValueError,match="Permanent charge"):
        predict_sites("C[N+](C)(C)C")
