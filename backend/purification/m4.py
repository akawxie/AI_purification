"""Pure SOP §5 method transfer. No storage or instrument access."""
from copy import deepcopy
from math import ceil, isfinite
from .load_policy import hard_load_limits, plan_load

DEFAULTS = {'version': 'm4-1.1', 'source': 'SOP v0.1 §5 and Appendix A',
            'recovery_fraction': 0.8,
            'status': 'Dictionary reference load; equal porosity assumed for timing'}
PAIRS = {
    'C01': ('Kinetex EVO C18', 100, 'original'),
    'C02': ('Luna Omega Polar C18', 150, 'original'),
    'C03': ('Kinetex Phenyl-Hexyl', 100, 'to_confirm'),
    'C04': ('Kinetex C8', 100, 'to_confirm'),
    'C05': ('Gemini NX-C18', 100, 'to_confirm'),
    'C06': ('Gemini C6-Phenyl', 100, 'proposed'),
}


def paired_column(analytical, dictionary_column=None):
    cid = analytical['column_id']
    if cid not in PAIRS or (dictionary_column is None and analytical['column']['name'] != PAIRS[cid][0]):
        raise ValueError('No SOP preparative pairing for this analytical column; review column identity.')
    name, length, status = PAIRS[cid]
    from .prep_dictionary import default_profile, validate_profile
    profile=(dictionary_column or {}).get('preparative') or default_profile(cid)
    validate_profile(profile)
    return {'name':(dictionary_column or {}).get('name',name),**deepcopy(profile),
            'source':'Method dictionary'}


def positive(value, label, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0 or (maximum is not None and value > maximum):
        raise ValueError(f'{label} must be a finite positive number' + (f' ≤ {maximum}.' if maximum else '.'))
    return value


def calculate(analytical, prep_column, timing, registration, area_pct, recovery=0.8, rules=None):
    rules = deepcopy(rules or DEFAULTS)
    a = analytical['column']; p = prep_column
    for col in [a, p]:
        for key in ['id_mm', 'length_mm', 'particle_um']:positive(col[key], key)
    flow = positive(analytical['flow_mL_min'], 'Analytical flow')
    area = positive(area_pct, 'Target UV area percentage', 100) / 100
    recovery = positive(recovery, 'Recovery fraction', 1)
    mass = positive(registration['crude_mg'], 'Crude mass')
    deliver = positive(registration['deliver_mg'], 'Delivery mass')
    concentration = positive(registration['conc_mg_mL'], 'Concentration')
    for key in ['analytical_dwell_mL', 'prep_dwell_mL']:
        value = timing[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
            raise ValueError('Dwell volumes must be finite and nonnegative.')
    area_scale = (p['id_mm'] / a['id_mm']) ** 2
    time_scale = p['length_mm'] / a['length_mm']
    volume_scale = area_scale * time_scale
    prep_flow = flow * area_scale
    capacity = positive(p['reference_load_mg'], 'Preparative reference load')
    max_injection_uL=positive(p['max_injection_uL'], 'Preparative injection volume limit')
    # Equal porosity: Vc,p / Vc,a = geometric bed-volume ratio.
    signed_hold = (timing['analytical_dwell_mL'] * volume_scale - timing['prep_dwell_mL']) / prep_flow
    hold = max(0, signed_hold)
    gradient = []
    previous = -1
    for point in analytical['gradient']:
        t, b = point['t_min'], point['B_pct']
        if not isfinite(t) or t < 0 or t <= previous or not isfinite(b) or not 0 <= b <= 100:
            raise ValueError('Invalid analytical gradient.')
        gradient.append({'t_min': t * time_scale + hold, 'B_pct': b})
        previous = t
    if len(gradient) < 2 or analytical['gradient'][0]['t_min'] != 0:
        raise ValueError('An analytical gradient starting at zero is required.')
    if hold > 0:gradient.insert(0, {'t_min': 0, 'B_pct': gradient[0]['B_pct']})
    required = deliver / (area * recovery)
    loading_plan={'load_mg':capacity,'load_policy':{'reference_load_mg':capacity,'max_injection_uL':max_injection_uL},
                  'calc_trace':{'registration':registration,'area_pct':area_pct,'recovery_fraction':recovery}}
    production_load=hard_load_limits(loading_plan,mass)['max_load_mg']
    first_load=plan_load(loading_plan,mass,deliver,.01,'qualification_production','dictionary_first_1_percent')['load_mg']
    remaining_required=max(0,required-first_load)
    production_injections=ceil(max(0,remaining_required/production_load-1e-12))
    injections=1+production_injections
    last_load=(remaining_required-production_load*(production_injections-1)
               if production_injections else first_load)
    feasible = required <= mass + 1e-9 * max(1, mass)
    warnings = ['Synthetic M3 evidence: this plan is for simulation only.',
                'UV area fraction is a content proxy, not a measured mass fraction.',
                'Reference load is maintained in the method dictionary; recovery is a planning assumption.',
                'Pressure, injection-volume limits and re-equilibration require instrument validation.']
    if signed_hold < 0:warnings.append('Prep gradient arrives later; no negative hold is added. Review the residual delay.')
    if analytical['mobile_phase_id'] == 'M01':warnings.append('TFA may suppress ESI and affect MS-triggered collection.')
    return {'status': 'ready' if feasible else 'blocked', 'error_code': None if feasible else 'E09',
            'reason': 'Preparative method calculated; awaiting M5 preparation and execution.' if feasible else 'Estimated recoverable target mass is below the requested delivery mass.',
            'method': {'kind': 'prep', 'instrument': 'B', 'column_id': analytical['column_id'], 'column': deepcopy(p),
                       'mobile_phase_id': analytical['mobile_phase_id'], 'flow_mL_min': prep_flow,
                       'column_temp_C': analytical['column_temp_C'], 'gradient': gradient,
                       'detection': deepcopy(analytical.get('detection', {})), 'execution_enabled': False},
            'load_mg': capacity, 'injection_mL': capacity / concentration,
            'load_policy':{'basis':'method_dictionary','reference_load_mg':capacity,
                           'initial_fraction':.01,'max_injection_uL':max_injection_uL},
            'estimated_injections': injections, 'required_crude_mg': required,
            'initial_load_mg':first_load,'initial_injection_mL':first_load/concentration,
            'production_candidate_cap_mg':production_load,
            'production_candidate_cap_mL':production_load/concentration,
            'estimated_available_target_mg': mass * area * recovery,
            'last_injection_load_mg': last_load,
            'hold_min': hold, 'uncompensated_delay_min': max(0, -signed_hold),
            'warnings': warnings, 'rules': rules,
            'calc_trace': {'analytical_method': deepcopy(analytical), 'prep_column': deepcopy(p),
                           'timing': deepcopy(timing), 'registration': deepcopy(registration),
                           'area_pct': area_pct, 'recovery_fraction': recovery,
                           'area_scale': area_scale, 'volume_scale': volume_scale, 'time_scale': time_scale,
                           'signed_hold_min': signed_hold,
                           'formulas': {'flow': 'F_a × (ID_p/ID_a)^2', 'load': 'Preparative reference load from method dictionary',
                                        'time': 't_a × L_p/L_a (equal porosity and linear velocity)',
                                        'hold': '(VD_a × volume_scale − VD_p) / F_p',
                                        'injections': '1 + ceil((required_crude − initial_load) / min(reference_load, max_injection_mL × concentration)); assumes every run passes'}}}
