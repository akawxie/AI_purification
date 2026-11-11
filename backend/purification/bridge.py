"""Application paths and local chemistry-provider exports."""
import os
from pathlib import Path
from .providers.groups import detect_functional_groups, FUNCTIONAL_GROUPS
from .providers.naming import OpsinWebProvider, to_canonical_smiles
from .providers.vision import GeminiVisionOCR
from .providers.images import _validate_image
from .providers.settings import settings

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get('PURIFICATION_DATA_DIR', ROOT/'data'))
DATA.mkdir(parents=True, exist_ok=True)

async def resolve_opsin_name(value):
    return await OpsinWebProvider().to_smiles(value)

def capabilities():
    from .providers.vision import ocr_options
    return {
        'source': 'purification.providers (bundled)',
        'canonicalization': 'purification.providers.naming.to_canonical_smiles',
        'name_resolution': 'OPSIN / PubChem (internet required)',
        'image_ocr_configured': GeminiVisionOCR().is_configured,
        'image_ocr_connection': 'not_tested',
        'image_ocr_model': settings.gemini_vision_model,
        'image_ocr_providers': ocr_options(),
        'pka': 'MolGpKa local pretrained models',
        'logd': 'Monoprotic Henderson-Hasselbalch estimate; otherwise manual import',
        'acd': 'manual_import_only',
    }
