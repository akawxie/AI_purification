import json
import pytest
import httpx
from purification.providers.settings import settings
from purification.providers.vision import create_ocr, ocr_options
from purification.models import CompoundInputs

@pytest.mark.asyncio
@pytest.mark.parametrize('provider', ['qwen', 'deepseek'])
async def test_selected_provider_receives_image(monkeypatch, provider):
    monkeypatch.setattr(settings, f'{provider}_api_key', 'test-secret')
    real_client = httpx.AsyncClient
    def handler(request):
        payload = json.loads(request.content)
        assert payload['model'] == getattr(settings, f'{provider}_vision_model')
        assert str(request.url) == getattr(settings, f'{provider}_base_url') + '/chat/completions'
        assert request.headers['authorization'] == 'Bearer test-secret'
        assert payload['messages'][0]['content'][1]['image_url']['url'] == 'data:image/png;base64,aW1hZ2U='
        return httpx.Response(200, json={'choices': [{'message': {'content': 'CCO'}}]})
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    assert (await create_ocr(provider).smiles_from_image(b'image', 'image/png')).smiles == 'CCO'
    assert 'test-secret' not in json.dumps(ocr_options())

@pytest.mark.asyncio
async def test_missing_key_does_not_send(monkeypatch):
    monkeypatch.setattr(settings, 'deepseek_api_key', '')
    with pytest.raises(ValueError, match='DEEPSEEK_API_KEY'):
        await create_ocr('deepseek').smiles_from_image(b'image', 'image/png')

def test_saved_selection_and_legacy_default():
    assert CompoundInputs().ocr_provider == 'gemini'
    assert CompoundInputs(ocr_provider='qwen').model_dump()['ocr_provider'] == 'qwen'
    with pytest.raises(ValueError):
        CompoundInputs(ocr_provider='unknown')
