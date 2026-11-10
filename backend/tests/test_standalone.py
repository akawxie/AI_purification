"""Regression: source checkout boots without sibling code or configuration."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def test_isolated_checkout_without_sibling(tmp_path):
    root=Path(__file__).resolve().parents[2]
    for name in ['backend/purification','frontend','config']:
        shutil.copytree(root/name,tmp_path/name,ignore=shutil.ignore_patterns('__pycache__'))
    script='''
import importlib.abc, sys
class NoSibling(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'app' or fullname.startswith('app.'):
            raise AssertionError('Sibling import attempted: '+fullname)
sys.meta_path.insert(0, NoSibling())
from purification.main import create_app
from purification.providers.settings import settings
from purification.bridge import to_canonical_smiles, detect_functional_groups
from fastapi.testclient import TestClient
assert settings.google_api_key == ''
assert to_canonical_smiles('OCC') == 'CCO'
assert detect_functional_groups('CCO')
with TestClient(create_app()) as c:
    assert c.get('/api/health').status_code == 200
    assert c.get('/').status_code == 200
    assert c.get('/m5.js').status_code == 200
    assert c.get('/api/config').status_code == 200
assert not any('syn_chemist' in p for p in sys.path)
'''
    env={k:v for k,v in os.environ.items() if k not in ['GOOGLE_API_KEY','GEMINI_VISION_MODEL','PYTHONPATH','SQLITE_PATH']}
    env.update(PYTHONPATH=str(tmp_path/'backend'),PURIFICATION_DATA_DIR=str(tmp_path/'data'),SYN_CHEMIST_ROOT='/missing-sibling')
    subprocess.run([sys.executable,'-c',script],cwd=tmp_path,env=env,check=True,capture_output=True,text=True)


def test_ocr_parser_and_project_settings(monkeypatch):
    from purification.providers.vision import parse_ocr_response, NotAMoleculeError, GeminiVisionOCR
    from purification.providers.settings import settings
    import pytest
    assert parse_ocr_response('```smiles\nCCO\n```').smiles=='CCO'
    assert not parse_ocr_response('UNCERTAIN').smiles
    assert not parse_ocr_response('This is ethanol').smiles
    with pytest.raises(NotAMoleculeError):parse_ocr_response('NOT_A_MOLECULE')
    monkeypatch.setattr(settings,'google_api_key','')
    assert not GeminiVisionOCR().is_configured
