"""Exercise the shared provider through M1, using HTTP-level redirect fixtures."""
import httpx
import pytest

from purification.chemistry import Resolver, resolve_inputs
from purification.models import CompoundInputs
from purification.storage import Store
from purification.providers import naming


def install_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(naming.httpx, 'AsyncClient',
                        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(naming.settings, 'opsin_web_url', 'https://opsin.ch.cam.ac.uk/opsin')


@pytest.mark.parametrize('status', [301, 302, 307, 308])
async def test_opsin_redirect_resolves_without_pubchem(monkeypatch, status):
    visited = []

    def handler(request):
        visited.append(str(request.url))
        if request.url.host == 'opsin.ch.cam.ac.uk':
            return httpx.Response(status, headers={'location': 'https://www.ebi.ac.uk/opsin/ws/ethanol.smi'})
        assert request.url.host == 'www.ebi.ac.uk'
        return httpx.Response(200, text='CCO\n')

    install_transport(monkeypatch, handler)
    smiles, source = await Resolver().name('ethanol')
    assert smiles == 'CCO'
    assert source == 'OPSIN (bundled provider)'
    assert len(visited) == 2


async def test_redirected_not_found_still_falls_back(monkeypatch):
    visited = []

    def handler(request):
        visited.append(request.url.host)
        if request.url.host == 'opsin.ch.cam.ac.uk':
            return httpx.Response(301, headers={'location': 'https://www.ebi.ac.uk/opsin/ws/trade-name.smi'})
        if request.url.host == 'www.ebi.ac.uk':
            return httpx.Response(404)
        assert request.url.host == 'pubchem.ncbi.nlm.nih.gov'
        return httpx.Response(200, json={'PropertyTable': {'Properties': [{'SMILES': 'CCO'}]}})

    install_transport(monkeypatch, handler)
    assert await Resolver().name('trade-name') == ('CCO', 'PubChem PUG REST')
    assert visited == ['opsin.ch.cam.ac.uk', 'www.ebi.ac.uk', 'pubchem.ncbi.nlm.nih.gov']


@pytest.mark.parametrize('extra', [{'smiles': 'CCN'}, {'smiles': 'CCO', 'molecular_weight': 180.16}])
async def test_redirect_does_not_bypass_consistency(monkeypatch, tmp_path, extra):
    def handler(request):
        if request.url.host == 'opsin.ch.cam.ac.uk':
            return httpx.Response(301, headers={'location': 'https://www.ebi.ac.uk/opsin/ws/ethanol.smi'})
        assert request.url.host == 'www.ebi.ac.uk'
        return httpx.Response(200, text='CCO')

    install_transport(monkeypatch, handler)
    result = await resolve_inputs(CompoundInputs(name='ethanol', **extra).model_dump(),
                                  Store(tmp_path / 'test.sqlite3').config())
    assert not result['consistent']
    assert any(c['status'] == 'fail' for c in result['checks'])
    assert any(e['source'] == 'OPSIN (bundled provider)' for e in result['evidence'])
