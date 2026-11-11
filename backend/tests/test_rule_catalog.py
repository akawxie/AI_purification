import copy
import pytest
from purification.instrument_a import synthetic_result
from purification.m2 import validate_config
from purification.m3 import DEFAULTS as M3, decide
from purification.m4 import DEFAULTS as M4
from purification.m5 import RULES as M5, initial_load
from purification.rule_catalog import CATALOG, module_rules
from test_m2 import config, props, STABLE
from test_m3 import setup_case


def test_seed_config_reproduces_every_module_default():
    c = config()
    assert {e['key'] for e in CATALOG if not e.get('fixed')} == set(c['dictionaries']['thresholds'])
    for module, defaults in [('M3', M3), ('M4', M4), ('M5', M5)]:
        assert module_rules(c, module, defaults) == defaults
    validate_config(c)


def test_configs_published_before_the_catalogue_fall_back_to_defaults():
    c = config()
    for key in ['screen_rt_min', 'fraction_height_mAU', 'recovery_fraction']:
        del c['dictionaries']['thresholds'][key]
    assert module_rules(c, 'M3', M3) == M3 and module_rules(c, 'M5', M5) == M5
    validate_config(c)


def test_published_values_drive_the_engines():
    c, session, request = setup_case()
    result = synthetic_result(request, 'F'); result['peak_tables'][0]['peaks'][0]['rt_min'] = .6
    assert decide(result, session, c, props(), STABLE, [])['rule'] == 'F1'
    t = c['dictionaries']['thresholds']
    t['screen_rt_min']['value'] = [.5, 1.8]; t['focus_window_pct']['value'] = [15, 5]
    t['fraction_height_mAU']['value'] = [250, 1800]; t['low_load_min_multiple']['value'] = 4
    session['rules'] = module_rules(c, 'M3', M3)
    assert (session['rules']['window_B_below'], session['rules']['window_B']) == (15, 5)
    assert decide(result, session, c, props(), STABLE, [])['rule'] == 'SCREEN_PASS'
    m5 = module_rules(c, 'M5', M5)
    assert (m5['height_min_exclusive'], m5['height_max']) == (250, 1800)
    assert initial_load({'load_mg': 20}, 60, True, m5)['low_load'] is False
    assert initial_load({'load_mg': 20}, 60, True, M5)['low_load'] is True
    assert M3['rt'] == [.8, 1.8]


@pytest.mark.parametrize('key,value', [
    ('screen_rt_min', [1.8, .8]), ('screen_rt_min', 1), ('screen_attempts', 2.5), ('screen_attempts', 0),
    ('recovery_fraction', 1.2), ('focus_slope', 0), ('tube_volume_mL', float('nan')), ('verify_rs', True)])
def test_unusable_values_are_rejected_on_publish(key, value):
    c = copy.deepcopy(config()); c['dictionaries']['thresholds'][key]['value'] = value
    with pytest.raises(ValueError):
        validate_config(c)
