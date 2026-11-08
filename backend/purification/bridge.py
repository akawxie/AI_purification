"""Reuse syn_chemist in place, without modifying or copying its source tree."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("PURIFICATION_DATA_DIR", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)
SYN_ROOT = Path(os.environ.get("SYN_CHEMIST_ROOT", ROOT.parent / "syn_chemist"))
if not (SYN_ROOT / "backend/app/pipeline/naming.py").is_file():
    raise RuntimeError("Set SYN_CHEMIST_ROOT to the existing syn_chemist checkout.")
sys.path.insert(0, str(SYN_ROOT / "backend"))
# Keep the reused provider cache in this application's data directory.
os.environ["SQLITE_PATH"] = str(DATA / "syn_chemist_cache.sqlite3")

from app.pipeline.verify import detect_functional_groups, FUNCTIONAL_GROUPS  # noqa: E402
from app.pipeline.naming import OpsinWebProvider, to_canonical_smiles  # noqa: E402
from app.llm.gemini_vision import GeminiVisionOCR  # noqa: E402
from app.api.molecule_image import _validate_image  # noqa: E402


async def resolve_opsin_name(value):
    # Reuse the upstream HTTP/retry implementation while bypassing its legacy
    # naive-datetime SQLModel cache (incompatible with current SQLAlchemy).
    # No mutation or monkey-patch of the sibling repository is needed.
    provider = OpsinWebProvider()
    return await OpsinWebProvider.to_smiles.__wrapped__(provider, value)


def capabilities():
    from app.config import settings
    return {
        "source": str(SYN_ROOT),
        "canonicalization": "syn_chemist.app.pipeline.naming.to_canonical_smiles",
        "name_resolution": "OPSIN / PubChem (internet required)",
        "image_ocr_configured": bool(settings.google_api_key),
        "image_ocr_model": settings.gemini_vision_model,
        "pka": "MolGpKa local pretrained models",
        "logd": "Monoprotic Henderson-Hasselbalch estimate; otherwise manual import",
        "acd": "manual_import_only",
    }
