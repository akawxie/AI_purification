"""MolGpKa inference with the published weights and unchanged atom features.

The old upstream GCN requires torch_scatter; this small compatibility runner uses
native PyTorch index_add for exactly the same normalized sum, with CPU tensors.
It does not retrain weights or substitute a different prediction model.
"""
import hashlib
import math
import sys
from functools import lru_cache

from rdkit import Chem

from .bridge import ROOT

UPSTREAM_COMMIT = "4dc835219baad18c2e705274ac54d49597703966"
MODEL_ROOT = ROOT / "vendor/MolGpKa"


@lru_cache(maxsize=1)
def runtime():
    import torch
    sys.path.insert(0, str(MODEL_ROOT / "src"))
    from utils import ionization_group
    from utils.descriptor import mol2vec
    ionization_group.smarts_file = str(MODEL_ROOT / "src/utils/smarts_pattern.tsv")
    torch.set_num_threads(2)
    weights = {kind: torch.load(MODEL_ROOT / f"models/weight_{kind}.pth", map_location="cpu", weights_only=True)
               for kind in ("acid", "base")}
    hashes = {kind: hashlib.sha256((MODEL_ROOT / f"models/weight_{kind}.pth").read_bytes()).hexdigest()
              for kind in weights}
    return torch, ionization_group.get_ionization_aid, mol2vec, weights, hashes


def forward(data, weights, torch):
    import torch.nn.functional as F
    x = data.x
    count = x.shape[0]
    # Upstream bond graph has both directed edges; add one self-loop per atom.
    loops = torch.arange(count)
    src = torch.cat((data.edge_index[0], loops))
    dst = torch.cat((data.edge_index[1], loops))
    degree = torch.zeros(count).index_add_(0, src, torch.ones(len(src)))
    norm = degree[src].rsqrt() * degree[dst].rsqrt()
    for layer in range(1, 6):
        projected = x @ weights[f"conv{layer}.weight"]
        aggregate = torch.zeros_like(projected).index_add_(0, dst, projected[src] * norm[:, None])
        x = F.relu(aggregate + weights[f"conv{layer}.bias"])
        prefix = f"bn{layer}."
        x = F.batch_norm(x, weights[prefix + "running_mean"], weights[prefix + "running_var"],
                         weights[prefix + "weight"], weights[prefix + "bias"], training=False, eps=1e-5)
    attention = F.linear(x, weights["att.gate_nn.weight"], weights["att.gate_nn.bias"]).softmax(dim=0)
    x = (x * attention).sum(dim=0, keepdim=True)
    for layer in (2, 3, 4):
        x = F.linear(x, weights[f"fc{layer}.weight"], weights[f"fc{layer}.bias"])
        if layer != 4:
            x = F.relu(x)
    return float(x.item())


def predict_sites(parent_smiles):
    torch, get_sites, mol2vec, weights, hashes = runtime()
    mol = Chem.MolFromSmiles(parent_smiles)
    if any(a.GetSymbol() not in {"C", "H", "O", "N", "S", "Cl", "F", "Br", "P", "I"} for a in mol.GetAtoms()):
        raise ValueError("MolGpKa does not support an element in this molecule.")
    if Chem.GetFormalCharge(mol) != 0:
        raise ValueError("Permanent charge remains; manual property review is required.")
    mol = Chem.AddHs(mol)
    sites = []
    with torch.inference_mode():
        for kind in ("acid", "base"):
            for atom_idx in sorted(set(get_sites(mol, acid_or_base=kind))):
                value = forward(mol2vec(mol, atom_idx), weights[kind], torch)
                if not math.isfinite(value):
                    raise ValueError("MolGpKa produced a non-finite prediction.")
                atom = mol.GetAtomWithIdx(atom_idx)
                center = atom.GetNeighbors()[0] if atom.GetSymbol() == "H" else atom
                if any(s["type"] == kind and s["atom_index"] == center.GetIdx() for s in sites):
                    continue  # Equivalent attached protons are one ionizable site.
                sites.append({"type": kind, "value": round(value, 4), "atom_index": center.GetIdx(), "model_atom_index": atom_idx,
                              "label": f"{center.GetSymbol()} atom {center.GetIdx()} (0-based parent index)",
                              "method": "MolGpKa microscopic prediction"})
    return sites, {"name": "MolGpKa", "version": UPSTREAM_COMMIT, "weight_sha256": hashes,
                   "runtime": "native PyTorch GCN compatibility 1.0", "torch_version": torch.__version__}


def hh_logd(logp, site, ph):
    exponent = ph - site["value"] if site["type"] == "acid" else site["value"] - ph
    # Stable log10(1 + 10**exponent).
    correction = max(0, exponent) + math.log10(1 + 10 ** (-abs(exponent)))
    return round(logp - correction, 4)


def enrich_properties(properties, config):
    try:
        sites, provenance = predict_sites(properties["parent_smiles"])
        properties.update(pka_sites=sites, pka_engine=provenance)
        acids = [s["value"] for s in sites if s["type"] == "acid"]
        bases = [s["value"] for s in sites if s["type"] == "base"]
        properties.update(strongest_acid_pka=min(acids) if acids else None,
                          strongest_base_pka=max(bases) if bases else None)
        properties["warnings"].append("MolGpKa predictions need experimental validation for your chemical series; no per-molecule accuracy bound is available.")
        mol = Chem.MolFromSmiles(properties["parent_smiles"])
        flags = []
        for rule in config["dictionaries"]["property_engine"].get("sanity_checks", []):
            matches = {m[0] for m in mol.GetSubstructMatches(Chem.MolFromSmarts(rule["smarts"]))}
            for site in sites:
                if site["type"] == rule["type"] and site["atom_index"] in matches and not rule["min_pka"] <= site["value"] <= rule["max_pka"]:
                    flags.append({"site":site, "reason":rule["reason"], "status":rule["status"]})
        if flags:
            properties["validation_flags"] = flags
            properties["warnings"].append("E02: pKa sanity check failed. The model prediction is retained for traceability, but logD and M2 handoff are blocked. Import independently reviewed values.")
            return properties
        if len(sites) == 1:
            properties.update(logd_ph2_0=hh_logd(properties["logp"], sites[0], 2),
                              logd_ph10_5=hh_logd(properties["logp"], sites[0], 10.5),
                              logd_method="RDKit Crippen logP + monoprotic Henderson–Hasselbalch estimate")
            properties["warnings"].append("Estimated logD assumes one independent ionizable site and negligible partitioning of charged species; it is not a measured value.")
            properties["status"] = "estimated_review_required"
        else:
            properties["warnings"].append("logD is withheld for zero or multiple detected sites: absence of a match does not prove neutrality, and microscopic pKa values cannot be substituted for sequential macroscopic constants.")
    except Exception:
        properties["warnings"].append("E02: Local pKa prediction unavailable or outside supported chemistry. Import reviewed values with their source.")
    return properties
