"""Independent hard constraints and goal-aware recommendations across load phases."""
from copy import deepcopy
import pytest
from purification.load_policy import hard_load_limits, plan_load, reviewed_load_ceiling


def plan():
    return {'load_mg':100,'load_policy':{'reference_load_mg':100,'max_injection_uL':800},
            'calc_trace':{'registration':{'conc_mg_mL':20},'area_pct':85,'recovery_fraction':.8}}


@pytest.mark.parametrize('available,reviewed,vial,expected,binding',[
    (100,None,None,16,'dictionary_volume'),(100,12,None,12,'reviewed_overload'),
    (5,None,None,5,'unreserved_material'),(100,None,.3,6,'vial_volume'),
    (0,None,None,0,'unreserved_material'),(100,12,.3,6,'vial_volume')])
def test_hard_limits_report_the_binding_physical_or_reviewed_constraint(available,reviewed,vial,expected,binding):
    p=plan();before=deepcopy(p)
    limits=hard_load_limits(p,available,reviewed,vial)
    assert limits['max_load_mg']==expected
    assert limits['max_injection_uL']==pytest.approx(expected/20*1000)
    assert binding in limits['binding_constraints']
    assert p==before


def test_reference_mass_is_a_separate_ceiling_and_goal_never_changes_hard_limits():
    p=plan();p['load_policy']['reference_load_mg']=10
    assert hard_load_limits(p,100)['binding_constraints']==['dictionary_reference']
    for fraction,phase in [(.01,'qualification_production'),(1,'production')]:
        for goal in [0,.01,8.44,100]:
            selected=plan_load(p,100,goal,fraction,phase,'test')
            assert selected['selection']['hard_limits']['max_load_mg']==10
            assert selected['load_mg']==pytest.approx(min(10*fraction,goal/.68))


def test_reviewed_overload_ceiling_survives_replan_and_manual_reduction_without_becoming_last_load():
    reduced={'load_mg':3,'selection':{'basis':'replanned_production','reviewed_max_load_mg':4},
             'operator_adjustment':{'recommended_load_mg':4}}
    assert reviewed_load_ceiling(reduced)==4
    assert reviewed_load_ceiling(reduced,{'production_max_load_mg':2})==2
    assert reviewed_load_ceiling({'load_mg':3,'operator_adjustment':{'recommended_load_mg':8}}) is None
    legacy={'load_mg':3,'selection':{'basis':'reviewed_overload_reduction'},
            'operator_adjustment':{'recommended_load_mg':4}}
    assert reviewed_load_ceiling(legacy)==4
