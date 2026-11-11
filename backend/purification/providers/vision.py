"""Bundled chemical-structure OCR; see LICENSE.syn_chemist."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal, Protocol

from rdkit import Chem, RDLogger

from .settings import settings


_OCR_PROMPT = """You are a chemical-structure OCR engine.
Look at the image and return ONLY the canonical SMILES for the depicted molecule.

Rules:
- Return ONLY a SMILES string. No markdown fences, no explanation, no quotes, no prose.
- If multiple disconnected molecules appear, join with "."
- If the image clearly is NOT a chemical structure (photo, text-only, blank), return exactly: NOT_A_MOLECULE
- If you can see a structure but cannot determine atoms/bonds confidently, return exactly: UNCERTAIN
""".strip()


class NotAMoleculeError(Exception):
    """Raised when the OCR confidently says the image is not a chemical structure."""


@dataclass
class OCRResult:
    smiles: str  # empty if not extractable
    raw: str
    warning: str | None = None  # populated when SMILES not extractable but image was a structure


class VisionOCR(Protocol):
    async def smiles_from_image(self, image_bytes: bytes, mime: str) -> OCRResult: ...


def _clean_smiles_candidate(raw: str) -> str:
    """Strip code fences, quotes, leading/trailing whitespace."""
    s = (raw or "").strip()
    # Strip ```smiles ... ``` or ``` ... ```
    if s.startswith("```"):
        # remove first line up to newline
        nl = s.find("\n")
        s = s[nl + 1 :] if nl != -1 else s.lstrip("`")
        if s.endswith("```"):
            s = s[:-3]
    s = s.strip().strip('"').strip("'").strip()
    # Some models wrap with `<smiles>` etc.
    if s.lower().startswith("smiles:"):
        s = s[7:].strip()
    return s


def _is_valid_smiles(s: str) -> bool:
    if not s:
        return False
    # SMILES contains no whitespace; reject prose before RDKit (which is
    # surprisingly permissive about spaces in some builds).
    if any(c.isspace() for c in s):
        return False
    RDLogger.DisableLog("rdApp.error")
    try:
        return Chem.MolFromSmiles(s) is not None
    finally:
        RDLogger.EnableLog("rdApp.error")


class GeminiVisionOCR:
    """Gemini Flash Lite vision OCR. Caller is responsible for image validation."""

    name = "gemini-vision"

    def __init__(self) -> None:
        self._configured = False
        self._client = None
        self._model_name: str = ""
        self.configuration_error = "Image OCR not configured: set GOOGLE_API_KEY in this project’s root .env and restart the server. No API request was sent. Alternatively, transcribe the image into the correction field."
        if settings.google_api_key:
            try:
                from google import genai  # type: ignore[import-not-found]

                self._client = genai.Client(api_key=settings.google_api_key)
                self._model_name = settings.gemini_vision_model
                self._configured = True
            except ImportError:
                self.configuration_error = "Image OCR dependency missing: run scripts/setup.sh and restart the server. No API request was sent."
            except Exception:
                self.configuration_error = "Image OCR client initialization failed. Check the local API configuration and restart the server. No API request was sent."

    @property
    def is_configured(self) -> bool:
        return self._configured

    async def smiles_from_image(self, image_bytes: bytes, mime: str) -> OCRResult:
        if not self._configured or self._client is None:
            raise RuntimeError(
                self.configuration_error
            )
        from google.genai import types  # type: ignore[import-not-found]

        from .retry import with_retry

        async def _call():
            return await self._client.aio.models.generate_content(
                model=self._model_name,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime),
                    _OCR_PROMPT,
                ],
                config=types.GenerateContentConfig(temperature=0.0),
            )

        try:
            resp, _retries = await with_retry(_call)
        except Exception as exc:
            raise ValueError(ocr_failure_message(exc)) from exc
        raw = (getattr(resp, "text", "") or "").strip()
        return parse_ocr_response(raw)


def parse_ocr_response(raw: str) -> OCRResult:
    """Pure-function parser — separated so tests can drive it without Gemini."""
    cleaned = _clean_smiles_candidate(raw)
    if not cleaned:
        return OCRResult(smiles="", raw=raw, warning="OCR returned empty response")
    upper = cleaned.upper()
    if upper == "NOT_A_MOLECULE":
        raise NotAMoleculeError("OCR classified image as non-molecule")
    if upper == "UNCERTAIN":
        return OCRResult(smiles="", raw=raw, warning="OCR uncertain about structure")
    if _is_valid_smiles(cleaned):
        return OCRResult(smiles=cleaned, raw=raw)
    return OCRResult(
        smiles="",
        raw=raw,
        warning=f"OCR returned invalid SMILES: {cleaned[:80]}",
    )




def ocr_failure_message(exc):
    """Safe diagnostics: never expose SDK response bodies or credentials."""
    import asyncio
    import httpx
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return "Image OCR timed out. Check connectivity and retry; no structure was recognized."
    code = str(getattr(exc, 'code', '') or getattr(exc, 'status_code', ''))
    reasons = {
        '400': 'request rejected; check the configured model and image format',
        '401': 'authentication failed; check the selected provider API key',
        '403': 'access denied; check API key permissions and project access',
        '404': 'model or endpoint unavailable; check the selected provider model',
        '429': 'quota or rate limit reached; check quota/billing or retry later',
    }
    if code in reasons:
        return f"Image OCR API error (HTTP {code}): {reasons[code]}."
    if code.isdigit() and 500 <= int(code) <= 599:
        return f"Image OCR provider unavailable (HTTP {code}). Retry later."
    if isinstance(exc, (httpx.RequestError, ConnectionError)):
        return "Image OCR connection failed. Check network, proxy and TLS settings, then retry."
    return "Image OCR request failed before a usable response was received. Check provider configuration and connectivity, then retry."


class ChatVisionOCR:
    """Qwen and DeepSeek image input through their Chat Completions APIs."""
    def __init__(self, provider):
        self.name = provider
        self._key = getattr(settings, f'{provider}_api_key')
        self._model_name = getattr(settings, f'{provider}_vision_model')
        self._base_url = getattr(settings, f'{provider}_base_url')
        self.is_configured = bool(self._key)
        self.configuration_error = f"Image OCR not configured: set {provider.upper()}_API_KEY in this project’s root .env and restart. No API request was sent."

    async def smiles_from_image(self, image_bytes, mime):
        import base64
        import httpx
        if not self.is_configured:
            raise ValueError(self.configuration_error)
        body = {'model': self._model_name, 'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': _OCR_PROMPT},
            {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,' + base64.b64encode(image_bytes).decode()}}
        ]}]}
        if self.name == 'qwen':
            body['enable_thinking'] = False
        try:
            async with httpx.AsyncClient(timeout=80) as client:
                response = await client.post(self._base_url.rstrip('/') + '/chat/completions',
                    headers={'Authorization': f'Bearer {self._key}'}, json=body)
                response.raise_for_status()
                raw = response.json()['choices'][0]['message']['content']
                if not isinstance(raw, str):
                    raise ValueError('Unexpected response format')
        except Exception as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                exc.status_code = exc.response.status_code
            raise ValueError(f'{self.name}: {ocr_failure_message(exc)}') from exc
        return parse_ocr_response(raw)


def create_ocr(provider='gemini'):
    if provider == 'gemini':
        return GeminiVisionOCR()
    if provider in ('qwen', 'deepseek'):
        return ChatVisionOCR(provider)
    raise ValueError('Unknown image OCR provider.')


def ocr_options():
    return [{'id': p, 'model': getattr(settings, f'{p}_vision_model'),
             'configured': bool(getattr(settings, 'google_api_key' if p == 'gemini' else f'{p}_api_key'))}
            for p in ('gemini', 'qwen', 'deepseek')]
