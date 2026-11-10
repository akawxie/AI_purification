"""Adapted from syn_chemist; see LICENSE.syn_chemist and THIRD_PARTY.md."""
from rdkit import Chem

FUNCTIONAL_GROUPS: list[tuple[str, str, str]] = [
    # (name, SMARTS, severity: 'low'|'medium'|'high')
    # nitro: matches both neutral [NX3](=O)=O and charged [N+](=O)[O-] forms (RDKit keeps charges explicit)
    ("nitro", "[$([NX3](=O)=O),$([NX3+](=O)[O-])]", "high"),
    ("azide", "[N-]=[N+]=N", "high"),
    ("diazo", "[N+]#N", "high"),
    ("nitrile", "C#N", "low"),
    ("aldehyde", "[CX3H1](=O)[#6]", "low"),
    ("ketone", "[CX3](=O)[#6]", "low"),
    ("carboxylic_acid", "[CX3](=O)[OX2H1]", "low"),
    ("ester", "[CX3](=O)[OX2][#6]", "low"),
    ("amide", "[NX3][CX3](=O)[#6]", "low"),
    ("primary_amine", "[NX3;H2;!$(NC=O)]", "low"),
    ("aniline", "c[NX3;H2,H1]", "low"),
    ("phenol", "c[OX2H]", "low"),
    ("alcohol", "[CX4][OX2H]", "low"),
    ("alkene", "[CX3]=[CX3]", "low"),
    ("alkyne", "[CX2]#[CX2]", "low"),
    ("epoxide", "C1OC1", "high"),
    ("aziridine", "C1NC1", "high"),
    ("peroxide", "[OX2][OX2]", "high"),
    ("acyl_chloride", "[CX3](=O)Cl", "high"),
    ("sulfonyl_chloride", "S(=O)(=O)Cl", "high"),
    ("isocyanate", "N=C=O", "high"),
    ("boronic_acid", "B(O)O", "low"),
    ("aryl_halide", "[c][F,Cl,Br,I]", "low"),
    # nitroso N=O, but excluding nitro context (nitro N has degree 3, so [NX2] excludes it)
    ("nitroso", "[NX2]=O", "medium"),
    ("hydrazine", "N-N", "medium"),
    ("thiol", "[SX2H]", "medium"),
]


def detect_functional_groups(smiles: str) -> list[dict]:
    """Return list of {name, severity, count} for groups present."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return []
    hits = []
    for name, smarts, severity in FUNCTIONAL_GROUPS:
        patt = Chem.MolFromSmarts(smarts)
        if patt is None:
            continue
        matches = mol.GetSubstructMatches(patt)
        if matches:
            hits.append({"name": name, "severity": severity, "count": len(matches)})
    return hits

