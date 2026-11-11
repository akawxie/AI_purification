import io
import pytest
import httpx
from PIL import Image
from purification.providers.images import _validate_image
from purification.providers.vision import ocr_failure_message, GeminiVisionOCR
from purification.providers.settings import settings

@pytest.mark.parametrize('size', [(100, 80), (370, 254)])
def test_small_structure_images_are_accepted(size):
    stream = io.BytesIO()
    Image.new('RGB', size, 'white').save(stream, format='PNG')
    raw, mime = _validate_image(stream.getvalue())
    assert mime == 'image/png'
    assert Image.open(io.BytesIO(raw)).size == size

@pytest.mark.parametrize('code, expected', [(400, 'rejected'), (401, 'authentication'), (403, 'access denied'), (404, 'model'), (429, 'quota'), (503, 'unavailable')])
def test_api_errors_are_distinct_and_redacted(code, expected):
    error = RuntimeError('secret-key-and-provider-body')
    error.code = code
    message = ocr_failure_message(error)
    assert expected in message
    assert str(code) in message
    assert 'secret' not in message

def test_transport_errors_and_missing_key(monkeypatch):
    assert 'timed out' in ocr_failure_message(httpx.ReadTimeout('secret'))
    assert 'connection failed' in ocr_failure_message(httpx.ConnectError('secret'))
    monkeypatch.setattr(settings, 'google_api_key', '')
    ocr = GeminiVisionOCR()
    assert not ocr.is_configured
    assert 'No API request was sent' in ocr.configuration_error
