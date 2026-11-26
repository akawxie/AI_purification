"""Pure M5 preparation, automatic load selection and per-tube verdicts."""
from copy import deepcopy
from math import isfinite
from .load_policy import plan_load

RULES = {'version':'m5-1.4','tube_volume_mL':5,
         'height_min_exclusive':300,'height_max':2000,
         'tailing':[.8,1.8],'max_height_retests':1,'max_no_collection_retries':1,
         'purity_policy':'Every column and both UV channels must pass (provisional).',
         'boundary_policy':'Height exactly 300 mAU requires retest, consistent with >300 acceptance.',
         'source':'Revised SOP §6; dictionary-based first-load selection and bounded dilution are provisional implementation policies'}
PURITY_PROFILE = {'id':'C-MOCK-1','kind':'purity','instrument':'C','synthetic':True,
    'columns':[{'id':'PC1','name':'Mock C18','selectivity':'C18'},
               {'id':'PC2','name':'Mock phenyl','selectivity':'phenyl'}],
    'column_id':'PC1+PC2','column':{'name':'Mock C18 + mock phenyl','id_mm':4.6,'length_mm':150,'particle_um':5},
    'flow_mL_min':1,'column_temp_C':40,
    'gradient':[{'t_min':0,'B_pct':5},{'t_min':10,'B_pct':95},{'t_min':12,'B_pct':95}],
    'detection':{'uv_nm':[220,254]},'execution_enabled':False,
    'status':'Illustrative two-selectivity mock profile; not a validated customer purity method'}


def select_load(plan, available_crude_mg, remaining_target_mg, nominal_fraction, run_kind, rules=None, basis='method_dictionary',reviewed_max_load_mg=None):
    return plan_load(plan,available_crude_mg,remaining_target_mg,nominal_fraction,run_kind,basis,reviewed_max_load_mg)


def initial_load(plan, crude_mg, rules=None):
    registration=plan['calc_trace']['registration']
    return select_load(plan,crude_mg,registration['deliver_mg'],.01,
                       'qualification_production',rules,'dictionary_first_1_percent')


def tube_verdict(item, target_purity, columns, attempt=0, rules=None):
    r=rules or RULES
    def out(status, reason, **kw):return dict(status=status,reason=reason,**kw)
    if item.get('status')!='completed':return out('indeterminate','Instrument C did not complete this tube.')
    data=item.get('by_column',[])
    if len(data)!=len(columns) or {x.get('column') for x in data}!=set(columns):
        return out('indeterminate','Missing, duplicate or unexpected purity column.')
    values=[]
    for row in data:
        peak=row.get('main_peak') or {}
        keys=['area_pct_220','area_pct_254','height_mAU','tailing']
        if any(isinstance(peak.get(k),bool) or not isinstance(peak.get(k),(int,float)) or not isfinite(peak[k]) for k in keys):
            return out('indeterminate','Required purity, height or tailing data is missing or invalid.')
        if peak.get('tailing_type')!='USP' or not all(0<=peak[k]<=100 for k in keys[:2]) or peak['height_mAU']<0 or peak['tailing']<=0:
            return out('indeterminate','Invalid area/height or unsupported tailing convention.')
        values.append(peak)
    low=any(p['height_mAU']<=r['height_min_exclusive'] for p in values)
    high=any(p['height_mAU']>r['height_max'] for p in values)
    if low or high:
        if low and high:return out('indeterminate','Conflicting low and saturated signals across columns; manual review.')
        if attempt>=r['max_height_retests']:return out('indeterminate','Signal remains outside the acceptance range after one retest.')
        return out('retest','Increase injection once.' if low else 'Dilute twofold and retest once.',adjustment='increase' if low else 'dilute')
    pure=all(p['area_pct_220']>=target_purity and p['area_pct_254']>=target_purity for p in values)
    shape=all(r['tailing'][0]<=p['tailing']<=r['tailing'][1] for p in values)
    return out('pass' if pure and shape else 'fail',
               'Both UV channels and all columns satisfy purity, USP tailing and height criteria.' if pure and shape else 'Purity or USP tailing fails on at least one column/channel.',
               minimum_purity_pct=min(p[k] for p in values for k in ['area_pct_220','area_pct_254']))


def purity_method(line):
    return {**deepcopy(PURITY_PROFILE),'mobile_phase_id':line}
