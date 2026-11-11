"""Catalogue of the numeric rules a user may tune, in SOP order.

One entry per row of SOP Appendix D (plus the few values the app adds).  The
catalogue is the single link between three things: the sentence shown in the
rule editor, the stored ``dictionaries.thresholds[key]`` value, and the engine
setting that value drives.  Configurations published before a key existed
simply fall back to the module default.
"""
from copy import deepcopy
from math import isfinite

GROUPS = [
    {'id': 'step1', 'title': 'Step 1 · Registration and structure', 'sop': 'SOP 2'},
    {'id': 'step2', 'title': 'Step 2 · First screening condition', 'sop': 'SOP 3'},
    {'id': 'step3', 'title': 'Step 3 · Analytical screening', 'sop': 'SOP 4'},
    {'id': 'step4', 'title': 'Step 4 · Transfer to preparative', 'sop': 'SOP 5'},
    {'id': 'step5', 'title': 'Step 5 · Collection and fraction purity', 'sop': 'SOP 6'},
    {'id': 'step6', 'title': 'Step 6 · Evaluation and optimization', 'sop': 'SOP 7'},
    {'id': 'app', 'title': 'Added by the app · not in the SOP', 'sop': 'Specification §6'},
]

# advanced: kept out of the guided editor (rarely changed, fixed, or unused); still editable as JSON.
# kind: number | integer | range (two increasing numbers) | pair (two independent numbers)
# engine: the module rule key(s) the value is copied to; None = read directly from thresholds.
CATALOG = [
    dict(key='double_charge_mw', advanced=True, label='Doubly charged ion cutoff', group='step1', sop='SOP 2.3', module='M1', used='Target ions', kind='number', default=800, min=0, status='to_tune',
         text='Add the [M+2H]²⁺ target ion when the molecular weight is above {0} Da.'),
    dict(key='strongest_base_pka', label='Basic cutoff', group='step2', sop='SOP 3.1', module='M2', used='Mobile-phase line', kind='number', default=6, status='to_tune',
         text='A compound is basic when its strongest base pKa is {0} or higher.'),
    dict(key='strongest_acid_pka', label='Acidic cutoff', group='step2', sop='SOP 3.1', module='M2', used='Mobile-phase line', kind='number', default=5, status='to_tune',
         text='A compound is acidic when it has an acid pKa of {0} or lower.'),
    dict(key='logd_range', label='logD limits', group='step2', sop='SOP 3.2', module='M2', used='Retention risk', kind='range', default=[0, 5], status='to_tune',
         text='Expect early elution when logD is below {0}, and late elution when it is above {1}.'),
    dict(key='tpsa', label='TPSA limit', group='step2', sop='SOP 3.2', module='M2', used='Retention risk', kind='number', default=140, min=0, status='to_tune',
         text='Also expect early elution when TPSA is above {0} Å².'),
    dict(key='aromatic_rings', label='Aromatic ring count', group='step2', sop='SOP 3.2', module='M2', used='Backup columns', kind='number', default=3, min=0, status='to_tune',
         text='Try the phenyl backup column first when there are {0} or more aromatic rings.'),
    dict(key='uv_eic_pair_min', advanced=True, label='UV–MS pairing window', group='step3', sop='SOP 4.1', module='M3', engine='pair_tolerance_min', used='Target-peak matching', kind='number', default=0.05, min=0, positive=True, status='to_tune',
         text='A UV peak and an MS peak are the same peak when they are within {0} min of each other.'),
    dict(key='screen_rt_min', label='Screening retention time', group='step3', sop='SOP 4.2', module='M3', engine='rt', used='Pass check', kind='range', default=[0.8, 1.8], min=0, status='to_tune',
         text='Retention time is acceptable between {0} and {1} min.'),
    dict(key='screen_tailing', label='Screening tailing factor', group='step3', sop='SOP 4.2', module='M3', engine='tailing', used='Pass check', kind='range', default=[0.5, 2.0], min=0, status='to_tune',
         text='Tailing factor is acceptable between {0} and {1}.'),
    dict(key='screen_height_mAU', label='Screening peak height', group='step3', sop='SOP 4.2', module='M3', engine='height', used='Pass check', kind='range', default=[500, 2000], min=0, status='to_tune',
         text='Peak height is acceptable above {0} and up to {1} mAU.'),
    dict(key='screen_attempts', label='Screening attempts', group='step3', sop='SOP 4.5', module='M3', engine='max_conditions', used='Stop rule', kind='integer', default=3, min=1, max=6, status='original',
         text='Stop and hand over (E03) after {0} screening conditions have failed.'),
    dict(key='focus_window_pct', label='Focused gradient window', group='step3', sop='SOP 4.6.1', module='M3', engine=['window_B_below', 'window_B'], used='Focused gradient', kind='pair', default=[20, 10], min=0, positive=True, status='to_tune',
         text='The focused gradient runs from {0} %B below the elution point to {1} %B above it.'),
    dict(key='focus_slope', label='Focused gradient slope', group='step3', sop='SOP 4.6.1', module='M3', engine='slope_B_per_Vm', used='Focused gradient', kind='number', default=1, min=0, positive=True, status='to_tune',
         text='The focused gradient rises {0} %B per column dead volume.'),
    dict(key='verify_rs', label='Resolution target', group='step3', sop='SOP 4.6.2', module='M3', engine='rs', used='Verification run', kind='number', default=1.5, min=0, positive=True, status='to_tune',
         text='No further verification is needed when resolution from the nearest impurity is {0} or higher.'),
    dict(key='neighbor_window_min', advanced=True, label='Neighbouring-peak window', group='step3', sop='SOP 4.6.2', module='M3', engine='neighbor_min', used='Verification run', kind='number', default=0.2, min=0, positive=True, status='to_tune',
         text='When no resolution is reported, verify if another UV peak lies within {0} min of the target.'),
    dict(key='analytical_capacity_mg', label='Analytical load', group='step4', sop='SOP 4.6', module='M4', engine='analytical_capacity_mg', used='Preparative load', kind='number', default=0.5, min=0, positive=True, status='to_tune',
         text='Assume the 4.6 × 50 mm analytical column can take {0} mg; the preparative load is scaled from this.'),
    dict(key='recovery_fraction', label='Recovery', group='step4', sop='SOP 5.7', module='M4', engine='recovery_fraction', used='Injection estimate', kind='number', default=0.8, min=0, max=1, positive=True, scale=100, status='to_tune',
         text='Assume {0} % recovery when estimating crude needed and the number of injections.'),
    dict(key='low_load_min_multiple', label='Low-load entry', group='step5', sop='SOP 6.1', module='M5', engine='low_load_min_capacity_multiple', used='First injection', kind='number', default=2, min=0, positive=True, status='to_tune',
         text='Make a low-load first injection when the crude is at least {0} × the preparative load.'),
    dict(key='low_load_fraction', label='Low-load amount', group='step5', sop='SOP 6.1', module='M5', engine='low_load_fraction', used='First injection', kind='number', default=0.01, min=0, max=1, positive=True, scale=100, status='to_tune',
         text='That first injection carries {0} % of the preparative load.'),
    dict(key='tube_volume_mL', advanced=True, label='Tube volume', group='step5', sop='SOP 6.2', module='M5', engine='tube_volume_mL', used='Collection', kind='number', default=5, min=0, positive=True, status='original',
         text='Collect {0} mL per tube.'),
    dict(key='fraction_purity', advanced=True, label='Fraction purity', group='step5', sop='SOP 6.3', module='M5', fixed=True, used='Tube verdict', status='original',
         text='A tube passes when its purity meets the target registered for the sample, at both 220 and 254 nm. Set per sample at registration.'),
    dict(key='fraction_tailing', label='Fraction tailing factor', group='step5', sop='SOP 6.3', module='M5', engine='tailing', used='Tube verdict', kind='range', default=[0.8, 1.8], min=0, status='to_tune',
         text='Fraction tailing factor is acceptable between {0} and {1}.'),
    dict(key='fraction_height_mAU', label='Fraction peak height', group='step5', sop='SOP 6.3', module='M5', engine=['height_min_exclusive', 'height_max'], used='Tube verdict', kind='range', default=[300, 2000], min=0, status='to_tune',
         text='Fraction main-peak height is acceptable above {0} and up to {1} mAU.'),
    dict(key='purity_gradient', advanced=True, label='Purity method', group='step5', sop='SOP 6.3', module='M5', fixed=True, used='Not adjustable yet', status='to_tune',
         text='The purity method uses a 10 min gradient on two columns. Fixed in the mock Instrument C profile.'),
    dict(key='opt_rounds', advanced=True, label='Optimization rounds', group='step6', sop='SOP 7', module='M6', used='Not used yet', kind='integer', default=2, min=0, max=10, status='to_tune',
         text='Hand over (E08) after {0} optimization rounds. Recorded only: optimization is not implemented.'),
    dict(key='mw_tolerance_da', advanced=True, label='Molecular-weight tolerance', group='app', sop='App policy', module='M1', used='Identity check', kind='number', default=0.5, min=0, status='proposed',
         text='An entered molecular weight must be within {0} Da of the calculated mass.'),
]
BY_KEY = {entry['key']: entry for entry in CATALOG}


def _finite(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and isfinite(value)


def validate_thresholds(thresholds):
    """Reject values the engines cannot use. Keys absent from an older configuration are skipped."""
    for entry in CATALOG:
        if entry.get('fixed') or entry['key'] not in thresholds:
            continue
        value, name = thresholds[entry['key']]['value'], entry['key']
        values = value if entry['kind'] in ('range', 'pair') else [value]
        if entry['kind'] in ('range', 'pair') and (not isinstance(value, list) or len(value) != 2):
            raise ValueError(f'{name} needs two numbers.')
        if not all(map(_finite, values)):
            raise ValueError(f'{name} must be a finite number.')
        if entry['kind'] == 'integer' and int(value) != value:
            raise ValueError(f'{name} must be a whole number.')
        if entry['kind'] == 'range' and values[0] >= values[1]:
            raise ValueError(f'{name}: the lower limit must be below the upper limit.')
        for item in values:
            if 'min' in entry and (item < entry['min'] or (entry.get('positive') and item <= entry['min'])):
                raise ValueError(f"{name} must be {'above' if entry.get('positive') else 'at least'} {entry['min']}.")
            if 'max' in entry and item > entry['max']:
                raise ValueError(f"{name} must be at most {entry['max']}.")


def module_rules(config, module, defaults):
    """Module defaults overlaid with the values published in this configuration version."""
    rules = deepcopy(defaults)
    thresholds = config.get('dictionaries', {}).get('thresholds', {})
    for entry in CATALOG:
        engine = entry.get('engine')
        if entry['module'] != module or not engine or entry['key'] not in thresholds:
            continue
        value = thresholds[entry['key']]['value']
        if isinstance(engine, list):
            rules.update(zip(engine, value))
        else:
            rules[engine] = deepcopy(value)
    return rules


def catalog():
    return {'groups': deepcopy(GROUPS), 'rules': deepcopy(CATALOG)}
