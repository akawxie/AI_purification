"""User-maintained preparative column profiles and additive legacy defaults."""
from copy import deepcopy
from math import isfinite

LENGTHS={'C01':100,'C02':150,'C03':100,'C04':100,'C05':100,'C06':100}

def default_profile(column_id):
    # Rounded planning values for small-molecule RP gradient purification.
    # Source calculations and strong-solvent scope: docs/Prep-column-defaults.md.
    length=LENGTHS[column_id]
    return {'id_mm':21.2,'length_mm':length,'particle_um':5,
            'reference_load_mg':float(length),'max_injection_uL':8.0*length}

def validate_profile(profile):
    if not isinstance(profile,dict):raise ValueError('Preparative profile must be an object.')
    for key in ['id_mm','length_mm','particle_um','reference_load_mg','max_injection_uL']:
        value=profile.get(key)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value) or value<=0:
            raise ValueError(f'Preparative column {key} must be a finite positive number.')
        if key=='max_injection_uL' and value>1e6:
            raise ValueError('Preparative max_injection_uL must not exceed 1000000 µL (software request limit).')

def with_prep_defaults(config):
    """Add only missing profiles, preserving user edits and other settings."""
    result=deepcopy(config)
    for column in result['dictionaries']['columns']:
        if column['column_id'] in LENGTHS:
            column.setdefault('preparative',default_profile(column['column_id']))
    return result
