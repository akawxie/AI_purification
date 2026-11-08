from purification.chemistry import functional_group_analysis
from purification.bridge import detect_functional_groups
from purification.m2 import decide_m2
from test_m2 import props, config, STABLE


def test_upstream_reuse_and_counts():
    for smiles in ['OCCO', 'CC(=O)Oc1ccccc1C(=O)O', 'CC', 'Nc1ccccc1']:
        result = functional_group_analysis(smiles)
        assert result['groups'] == detect_functional_groups(smiles)
        assert result['used_for_condition_selection'] is False
        assert len(result['rules_sha256']) == 64
    assert next(g['count'] for g in functional_group_analysis('OCCO')['groups'] if g['name']=='alcohol') == 2
    assert functional_group_analysis('CC')['groups'] == []


def test_analysis_does_not_change_m2():
    p = props(base=9)
    before = decide_m2(p, STABLE, config())
    p['functional_group_analysis'] = functional_group_analysis('OCCO')
    assert decide_m2(p, STABLE, config()) == before
