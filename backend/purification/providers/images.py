"""Adapted from syn_chemist; see LICENSE.syn_chemist and THIRD_PARTY.md."""
import io
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
_ALLOWED_PIL_FORMATS={"PNG","JPEG","WEBP"}
_PIL_FORMAT_TO_MIME={"PNG":"image/png","JPEG":"image/jpeg","WEBP":"image/webp"}
_MAX_BYTES=5*1024*1024
_MIN_DIM=200
_MAX_DIM=4096

def _validate_image(raw: bytes) -> tuple[bytes, str]:
    """Validate by content (PIL), not header. Returns (raw_or_downscaled, mime)."""
    if len(raw) > _MAX_BYTES:
        raise HTTPException(status_code=413, detail="image too large (max 5 MB)")
    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()  # detect corrupt files
    except (UnidentifiedImageError, Exception) as e:  # noqa: BLE001
        raise HTTPException(status_code=415, detail=f"not a recognized image: {e}") from e
    # PIL.verify() requires a fresh open for further ops
    img = Image.open(io.BytesIO(raw))
    fmt = (img.format or "").upper()
    if fmt not in _ALLOWED_PIL_FORMATS:
        raise HTTPException(
            status_code=415,
            detail=f"unsupported image format: {fmt or 'unknown'} (allowed: PNG/JPEG/WEBP)",
        )
    w, h = img.size
    short = min(w, h)
    long_side = max(w, h)
    if short < _MIN_DIM:
        raise HTTPException(
            status_code=400,
            detail=f"image too small (min {_MIN_DIM}px on shortest side, got {short}px)",
        )
    if long_side > _MAX_DIM:
        # Downscale to <=2048 on long side
        scale = 2048 / long_side
        img = img.convert("RGB" if fmt == "JPEG" else "RGBA" if fmt == "PNG" else "RGB")
        new_size = (int(w * scale), int(h * scale))
        img = img.resize(new_size, Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        raw = buf.getvalue()
    return raw, _PIL_FORMAT_TO_MIME[fmt]
