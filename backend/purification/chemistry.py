"""M1 chemistry. Resolves each evidence source independently before comparing."""
import asyncio
import hashlib
import json
import re
from urllib.parse import quote

import httpx
from rdkit import Chem, rdBase
from rdkit.Chem import Descriptors, rdMolDescriptors
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Chem.MolStandardize import rdMolStandardize

from .bridge import detect_functional_groups, FUNCTIONAL_GROUPS, DATA, GeminiVisionOCR, resolve_opsin_name, to_canonical_smiles


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def canonical(raw):
    # RDKit accepts text after whitespace as a molecule title; identifiers must not.
    if any(c.isspace() for c in raw.strip()):
        raise ValueError("SMILES must contain one structure and no whitespace or reaction arrows.")
    result = to_canonical_smiles(raw)
    if not result or ">" in raw:
        raise ValueError("Could not parse a valid single-compound SMILES.")
    mol = Chem.MolFromSmiles(result)
    if mol.GetNumHeavyAtoms() > 500:
        raise ValueError("M1 currently supports small molecules with at most 500 heavy atoms.")
    for atom in mol.GetAtoms():
        atom.SetAtomMapNum(0)
        if atom.GetAtomicNum() == 0:
            raise ValueError("Unspecified atoms (R groups or *) must be resolved first.")
    return Chem.MolToSmiles(mol, isomericSmiles=True)


def parent_structure(smiles):
    mol = Chem.MolFromSmiles(smiles)
    # Remove recognized salts only. Do not silently select the largest component
    # of a reaction mixture or co-crystal with ambiguous organic components.
    from rdkit.Chem.SaltRemover import SaltRemover
    stripped = SaltRemover().StripMol(mol, dontRemoveEverything=True)
    fragments = Chem.GetMolFrags(stripped, asMols=True)
    if len(fragments) != 1:
        raise ValueError("Multiple non-salt components remain. Supply a single target structure.")
    parent = rdMolStandardize.Uncharger().uncharge(fragments[0])
    Chem.SanitizeMol(parent)
    if not any(a.GetAtomicNum() == 6 for a in parent.GetAtoms()):
        raise ValueError("M1 supports organic small-molecule targets.")
    return Chem.MolToSmiles(parent, isomericSmiles=True)


def svg(smiles):
    drawer = rdMolDraw2D.MolDraw2DSVG(650, 280)
    drawer.drawOptions().clearBackground = False
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, Chem.MolFromSmiles(smiles))
    drawer.FinishDrawing()
    return drawer.GetDrawingText()


def valid_cas(cas):
    if not re.fullmatch(r"\d{2,7}-\d{2}-\d", cas):
        return False
    digits = cas.replace("-", "")
    return sum(int(n) * i for i, n in enumerate(digits[-2::-1], 1)) % 10 == int(digits[-1])


class Resolver:
    def __init__(self, ocr_provider="gemini"):
        self.ocr_provider = ocr_provider

    async def name(self, value):
        smiles = await resolve_opsin_name(quote(value, safe=""))
        if smiles:
            return smiles, "OPSIN (bundled provider)"
        return await self.pubchem(value)

    async def pubchem(self, value):
        url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{quote(value, safe='')}/property/IsomericSMILES/JSON"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(url)
            if response.status_code != 200:
                raise ValueError("PubChem lookup failed or no match was found. Try SMILES or retry the lookup.")
            records = response.json().get("PropertyTable", {}).get("Properties", [])
        candidates = {canonical(x.get("SMILES") or x.get("IsomericSMILES") or "") for x in records}
        if len(candidates) != 1:
            raise ValueError("The identifier is ambiguous. Supply an explicit stereochemical SMILES.")
        return candidates.pop(), "PubChem PUG REST"

    async def image(self, image_id):
        path = DATA / "images" / image_id
        if not path.is_file():
            raise ValueError("Original image is missing. Upload it again.")
        from .bridge import _validate_image
        raw, mime = _validate_image(path.read_bytes())
        from .providers.vision import create_ocr
        ocr = create_ocr(self.ocr_provider)
        if not ocr.is_configured:
            raise ValueError(ocr.configuration_error)
        try:
            result = await asyncio.wait_for(ocr.smiles_from_image(raw, mime), timeout=90)
        except asyncio.TimeoutError as exc:
            raise ValueError("Image OCR timed out after 90 seconds. Check connectivity and retry; this is not a conflicting-structure result.") from exc
        if not result.smiles:
            raise ValueError(result.warning or "Could not resolve the image.")
        return result.smiles, f"{self.ocr_provider} / {ocr._model_name} (image OCR)"


async def resolve_inputs(inputs, config, resolver=None):
    resolver = resolver or Resolver(inputs.get("ocr_provider", "gemini"))
    evidence, checks, warnings = [], [], []
    for kind in ("smiles", "name", "cas", "image_id"):
        value = inputs.get(kind)
        if not value:
            continue
        label = "image" if kind == "image_id" else kind
        try:
            if kind == "smiles":
                raw, source = value, "RDKit (bundled normalization)"
            elif kind == "name":
                raw, source = await resolver.name(value)
            elif kind == "cas":
                if not valid_cas(value):
                    raise ValueError("CAS format or check digit is invalid.")
                raw, source = await resolver.pubchem(value)
            elif inputs.get("image_correction"):
                if not (DATA / "images" / value).is_file():
                    raise ValueError("Original image is missing. Upload it again.")
                raw, source = inputs["image_correction"], "Operator image transcription"
                warnings.append("Image transcription requires visual comparison with the original; matching SMILES alone does not verify the image.")
            else:
                raw, source = await resolver.image(value)
            smi = canonical(raw)
            parent = parent_structure(smi)
            evidence.append({"type": label, "input_raw": value, "smiles": smi, "parent_smiles": parent,
                             "source": source, "svg": svg(parent), "correction_reason": inputs.get("image_correction_reason") if label == "image" else None})
            checks.append({"field": label, "status": "pass", "message": f"{label.upper()} resolved and chemically validated."})
        except Exception as exc:
            # Provider errors can contain request headers; expose only controlled errors.
            message = str(exc) if isinstance(exc, ValueError) else "Provider unavailable. Retry or use another identifier."
            checks.append({"field": label, "status": "fail", "message": message})
    if not checks:
        checks.append({"field": "structure", "status": "fail", "message": "Supply at least one SMILES, name, CAS number, or structure image. Molecular weight alone cannot identify a compound."})
    reference = evidence[0] if evidence else None
    if reference:
        for item in evidence[1:]:
            match = item["parent_smiles"] == reference["parent_smiles"]
            checks.append({"field": "consistency", "status": "pass" if match else "fail",
                           "message": f"{item['type'].upper()} {'matches' if match else 'conflicts with'} {reference['type'].upper()} after salt removal; stereochemistry is preserved."})
        if any(e["smiles"] != e["parent_smiles"] for e in evidence):
            warnings.append("Recognized counterions were removed and neutralizable charges neutralized. Confirm the free parent and registered salt form.")
        if inputs.get("molecular_weight") is not None:
            basis = inputs["mass_basis"]
            mol = Chem.MolFromSmiles(reference["parent_smiles"] if basis.startswith("parent") else reference["smiles"])
            expected = Descriptors.ExactMolWt(mol) if basis == "parent_monoisotopic" else Descriptors.MolWt(mol)
            threshold = config["dictionaries"]["thresholds"]["mw_tolerance_da"]["value"]
            difference = abs(inputs["molecular_weight"] - expected)
            checks.append({"field": "molecular_weight", "status": "pass" if difference <= threshold else "fail",
                           "message": f"Entered {inputs['molecular_weight']:.4f}; calculated {expected:.4f} ({basis.replace('_', ' ')}). Difference {difference:.4f}; tolerance ±{threshold} Da.",
                           "expected": expected, "difference": difference, "tolerance": threshold})
        stereo = Chem.FindMolChiralCenters(Chem.MolFromSmiles(reference["parent_smiles"]), includeUnassigned=True)
        if any(label == "?" for _, label in stereo):
            warnings.append("The structure has unspecified stereocentres. Confirm that unspecified stereochemistry is intentional.")
    return {"input_hash": digest(inputs), "consistent": bool(reference) and all(c["status"] == "pass" for c in checks),
            "canonical_smiles": reference["smiles"] if reference else None,
            "parent_smiles": reference["parent_smiles"] if reference else None,
            "svg": reference["svg"] if reference else None, "checks": checks, "evidence": evidence, "warnings": warnings}


def basic_properties(parent, config):
    mol = Chem.MolFromSmiles(parent)
    mono = Descriptors.ExactMolWt(mol)
    mw = Descriptors.MolWt(mol)
    ions = []
    charge = Chem.GetFormalCharge(mol)
    if charge == 0:
        for adduct, delta, polarity in [("[M+H]+", 1.007276466621, "pos"), ("[M+Na]+", 22.989218, "pos"),
                                        ("[M+NH4]+", 18.033823, "pos"), ("[M-H]-", -1.007276466621, "neg")]:
            ions.append({"adduct": adduct, "mz": round(mono + delta, 6), "polarity": polarity})
        if mw > config["dictionaries"]["thresholds"]["double_charge_mw"]["value"]:
            ions.append({"adduct": "[M+2H]2+", "mz": round((mono + 2 * 1.007276466621) / 2, 6), "polarity": "pos"})
    return {"engine": {"name": "RDKit", "version": rdBase.rdkitVersion}, "parent_smiles": parent,
            "formula": rdMolDescriptors.CalcMolFormula(mol), "molecular_weight": round(mw, 5),
            "mono_mass": round(mono, 6), "logp": round(Descriptors.MolLogP(mol), 4),
            "tpsa": round(rdMolDescriptors.CalcTPSA(mol), 4), "aromatic_rings": rdMolDescriptors.CalcNumAromaticRings(mol),
            "functional_group_analysis": functional_group_analysis(parent), "target_ions": ions, "pka_sites": None, "strongest_base_pka": None, "strongest_acid_pka": None,
            "logd_ph2_0": None, "logd_ph10_5": None, "status": "partial", "ready_for_m2": False,
            "warnings": ["Target ions are theoretical candidates, not confirmed MS signals."] +
                        (["Permanent charge remains: standard neutral-parent adducts are withheld for manual review."] if charge else [])}


def functional_group_analysis(parent):
    return {
        "source": "purification.providers.groups.detect_functional_groups",
        "rules_sha256": digest(FUNCTIONAL_GROUPS),
        "rdkit_version": rdBase.rdkitVersion,
        "basis": "confirmed free-parent SMILES",
        "parent_smiles": parent,
        "groups": detect_functional_groups(parent),
        "used_for_condition_selection": False,
        "count_definition": "Unique SMARTS substructure matches per upstream rule; categories may overlap. Counts are not a sum of independent chemical groups.",
    }
