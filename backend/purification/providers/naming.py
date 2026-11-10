"""Adapted from syn_chemist; see LICENSE.syn_chemist and THIRD_PARTY.md."""
import httpx
from rdkit import Chem
from .settings import settings
from .retry import with_retry

def _looks_like_mol_block(text: str) -> bool:
    """Detect CTfile / MDL MOL block by structural markers, regardless of header line."""
    if "\n" not in text:
        return False
    return "V2000" in text or "V3000" in text or "M  END" in text

def to_canonical_smiles(text: str) -> str | None:
    """Accept SMILES, InChI, or MOL block; return canonical SMILES or None on parse failure."""
    if not text:
        return None
    mol = None
    if _looks_like_mol_block(text):
        # MOL block: keep original whitespace — RDKit needs the 3 fixed header lines
        mol = Chem.MolFromMolBlock(text)
        if mol is None:
            return None
        try:
            return Chem.MolToSmiles(mol, canonical=True)
        except Exception:
            return None
    text = text.strip()
    if text.lower().startswith("inchi="):
        mol = Chem.MolFromInchi(text)
    if mol is None:
        # Last resort: try as SMILES. RDKit will log a parse error if it fails;
        # we silence the global RDKit logger to keep server logs clean on bad input.
        from rdkit import RDLogger
        RDLogger.DisableLog("rdApp.error")
        try:
            mol = Chem.MolFromSmiles(text)
        finally:
            RDLogger.EnableLog("rdApp.error")
    if mol is None:
        return None
    try:
        return Chem.MolToSmiles(mol, canonical=True)
    except Exception:
        return None

class OpsinWebProvider:
    """Public OPSIN web service. Retries on network / 5xx / 429."""

    async def to_smiles(self, iupac: str) -> str | None:
        url = f"{settings.opsin_web_url}/{iupac}.smi"

        async def _fetch() -> str | None:
            # The Cambridge service redirects to EMBL-EBI. Follow that move
            # while bounding redirect chains, including for configured mirrors.
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, max_redirects=5) as client:
                r = await client.get(url)
                if r.status_code == 404:
                    return None
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"OPSIN {r.status_code}", request=r.request, response=r
                    )
                if r.status_code != 200:
                    return None
                return r.text.strip() or None

        try:
            result, _retries = await with_retry(_fetch)
            return result
        except Exception:
            return None
