"""Shared B loading policy: physical/configured limits are independent of goals."""
from math import isfinite

VERSION='load-policy-2.0'
LEGACY_MAX_INJECTION_UL=1000


def reviewed_load_ceiling(load=None,locked=None):
    """Retain explicit overload decisions, never ordinary per-injection edits."""
    load=load or {};locked=locked or {};selection=load.get('selection',{})
    values=[]
    value=selection.get('reviewed_max_load_mg')
    if value is None and selection.get('basis')=='reviewed_overload_reduction':
        value=load.get('operator_adjustment',{}).get('recommended_load_mg',load['load_mg'])
    if value is not None:values.append(value)
    if locked.get('production_max_load_mg') is not None:values.append(locked['production_max_load_mg'])
    return min(values) if values else None


def hard_load_limits(plan,available_crude_mg,reviewed_max_load_mg=None,vial_volume_mL=None):
    """No target or yield argument: neither can become a submission ceiling."""
    policy=plan.get('load_policy',{})
    reference=policy.get('reference_load_mg',plan['load_mg'])
    volume=policy.get('max_injection_uL',LEGACY_MAX_INJECTION_UL)
    concentration=plan['calc_trace']['registration']['conc_mg_mL']
    for value in [reference,volume,concentration]:
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or value<=0:
            raise ValueError('Reference load, volume limit and concentration must be finite and positive.')
    constraints=[('dictionary_reference','Dictionary reference load',reference),
                 ('dictionary_volume','Dictionary injection-volume limit',volume/1000*concentration),
                 ('unreserved_material','Unreserved crude material',max(0,available_crude_mg))]
    if reviewed_max_load_mg is not None:
        constraints.append(('reviewed_overload','Reviewed overload ceiling',max(0,reviewed_max_load_mg)))
    if vial_volume_mL is not None:
        constraints.append(('vial_volume','Available solution in this vial',max(0,vial_volume_mL)*concentration))
    maximum=min(value for _,_,value in constraints)
    return {'policy_version':VERSION,'max_load_mg':maximum,'max_injection_uL':maximum/concentration*1000,
            'reference_load_mg':reference,'dictionary_max_injection_uL':volume,
            'constraints':[{'key':key,'label':label,'max_load_mg':value,'max_injection_uL':value/concentration*1000}
                           for key,label,value in constraints],
            'binding_constraints':[key for key,_,value in constraints if abs(value-maximum)<=1e-9]}


def plan_load(plan,available_crude_mg,remaining_target_mg,nominal_fraction,run_kind,basis,
              reviewed_max_load_mg=None):
    """A goal shrinks the recommendation; it never shrinks hard_load_limits."""
    hard=hard_load_limits(plan,available_crude_mg,reviewed_max_load_mg)
    trace=plan['calc_trace'];yield_fraction=trace['area_pct']/100*trace['recovery_fraction']
    if yield_fraction<=0:raise ValueError('A positive target-content × recovery estimate is required.')
    needed=max(0,remaining_target_mg)/yield_fraction
    reference=hard['reference_load_mg'];phase_recommendation=reference*nominal_fraction
    load=max(0,min(phase_recommendation,needed,hard['max_load_mg']))
    selection={'basis':basis,'policy_version':VERSION,'nominal_load_mg':reference,
        'nominal_fraction_cap':nominal_fraction,'reference_cap_mg':phase_recommendation,
        'remaining_target_mg':max(0,remaining_target_mg),'estimated_yield_fraction':yield_fraction,
        'target_required_crude_mg':needed,'available_crude_mg':available_crude_mg,
        'max_injection_uL':hard['dictionary_max_injection_uL'],'hard_limits':hard}
    if reviewed_max_load_mg is not None:selection['reviewed_max_load_mg']=reviewed_max_load_mg
    return {'run_kind':run_kind,'load_mg':load,'load_fraction_of_nominal':load/reference,'selection':selection}
