"""Versioned M2 rule evaluation. Pure functions: no storage, network or instruments."""
from copy import deepcopy
import math

ENGINE_VERSION = 'm2-1.0'
LINES = {'M01', 'M02'}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_config(config):
    """Validate the supported rule language and all referenced dictionary entries."""
    d = config['dictionaries']; rules = d['rules']['m2']; thresholds = d['thresholds']
    cols = {c['column_id']: c for c in d['columns']}
    phases = {p['id']: p for p in d['mobile_phases']}
    if len(cols) != len(d['columns']) or len(phases) != len(d['mobile_phases']):
        raise ValueError('Duplicate column or mobile-phase IDs.')
    if not LINES <= phases.keys():
        raise ValueError('M01 and M02 must be configured.')
    for key in ['strongest_base_pka', 'strongest_acid_pka', 'tpsa', 'aromatic_rings']:
        if not finite(thresholds[key]['value']): raise ValueError(f'Invalid threshold {key}.')
    bounds = thresholds['logd_range']['value']
    if not isinstance(bounds, list) or len(bounds) != 2 or not all(map(finite, bounds)) or bounds[0] >= bounds[1]:
        raise ValueError('logD bounds must be finite and increasing.')
    from .rule_catalog import validate_thresholds
    validate_thresholds(thresholds)
    if thresholds['tpsa']['value'] < 0 or thresholds['aromatic_rings']['value'] < 0:
        raise ValueError('TPSA and aromatic thresholds must be non-negative.')
    for column in cols.values():
        if not isinstance(column.get('name'),str) or not column['name'].strip():raise ValueError('Column name is required.')
        dimensions=column.get('analytical_dimensions',{})
        if any(not finite(dimensions.get(k)) or dimensions[k]<=0 for k in ['id_mm','length_mm','particle_um']):raise ValueError('Positive column dimensions are required.')
        if 'preparative' in column:
            from .prep_dictionary import validate_profile
            validate_profile(column['preparative'])
    for phase in phases.values():
        if any(not isinstance(phase.get(k),str) or not phase[k].strip() for k in ['name','a','b']):raise ValueError('Mobile-phase name and A/B composition are required.')
    patterns = set(); ids = []
    for r in rules['line_rules']:
        w = r['when']; pattern = (w['has_acid'], w['has_base'])
        if any(type(v) is not bool for v in pattern) or pattern in patterns or r['line'] not in LINES:
            raise ValueError('Line rules must cover each acid/base Boolean combination once.')
        if r['class'] not in {'acidic', 'basic', 'amphoteric', 'neutral'}: raise ValueError('Invalid compound class.')
        patterns.add(pattern); ids.append(r['id'])
    if patterns != {(False, False), (False, True), (True, False), (True, True)}:
        raise ValueError('Line rules must cover all four compound classes.')
    stability = rules['stability_rule']
    if stability['exclude'] != {'acid':'M01','base':'M02'} or set(stability['fallback_order']) != LINES or len(stability['fallback_order']) != 2:
        raise ValueError('Stability exclusions must preserve the acid/base line mapping.')
    if rules['overlap_policy']['value'] != 'first_matching_rule': raise ValueError('Unsupported overlap policy.')
    if type(rules['start_with_candidate']) is not bool: raise ValueError('Candidate start option must be Boolean.')
    if rules['first_column'] not in cols: raise ValueError('Unknown first column.')
    risks = rules['risk_rules']
    if len(risks) != 3 or {r['id'] for r in risks} != {'C-a','C-b','C-c'} or not risks[-1].get('default'):
        raise ValueError('Risk rules must contain C-a/C-b/C-c and end with one default.')
    for r in risks:
        ids.append(r['id'])
        if r.get('default'):
            if r is not risks[-1]: raise ValueError('Only the final risk rule may be a default.')
            continue
        if not r.get('any'): raise ValueError('Risk predicate cannot be empty.')
        for pred in r['any']:
            if pred['field'] not in {'selected_logd','tpsa'} or pred['op'] not in {'lt','gt','le','ge'}:
                raise ValueError('Unsupported risk predicate.')
            value = thresholds[pred['threshold']]['value']
            if 'index' in pred:
                if type(pred['index']) is not int or pred['index'] not in [0,1] or not isinstance(value,list): raise ValueError('Invalid threshold index.')
                value = value[pred['index']]
            if not finite(value): raise ValueError('Risk threshold must resolve to a finite number.')
    for r in rules['candidate_rules']:
        ids.append(r['id'])
        if r['line'] not in LINES or r['risk'] not in {'C-a','C-b','C-c'} or not r['columns'] or len(set(r['columns'])) != len(r['columns']):
            raise ValueError('Invalid candidate rule.')
        if 'min_aromatic_threshold' in r and not finite(thresholds[r['min_aromatic_threshold']]['value']): raise ValueError('Invalid aromatic threshold.')
        for cid in r['columns']:
            if cid not in cols: raise ValueError(f'Unknown candidate column {cid}.')
    if len(ids) != len(set(ids)): raise ValueError('Rule IDs must be unique.')
    for p in phases.values():
        if not finite(p['ph']) or not 0 <= p['ph'] <= 14: raise ValueError('Invalid phase pH.')
    # PropertySet contains predictions only for these specific pH values.
    if phases['M01']['ph'] != 2 or phases['M02']['ph'] != 10.5:
        raise ValueError('PropertySet supports pH 2.0 and 10.5 only; recalculate properties before changing pH.')
    for col in cols.values():
        limits = col['ph_range']
        if len(limits) != 2 or not all(map(finite, limits)) or limits[0] > limits[1]: raise ValueError('Invalid column pH range.')
        if not set(col['allowed_lines']) <= LINES: raise ValueError('Unknown allowed line.')
    for line in LINES:
        if not compatible(cols[rules['first_column']], phases[line], line): raise ValueError('First column must support both lines at their configured pH.')
    for r in rules['candidate_rules']:
        for cid in r['columns']:
            if not compatible(cols[cid], phases[r['line']], r['line']): raise ValueError(f'{cid} is incompatible with {r["line"]}.')
    return True


def compatible(column, phase, line):
    return line in column['allowed_lines'] and column['ph_range'][0] <= phase['ph'] <= column['ph_range'][1]


def decide_m2(properties, stability, config):
    result = {'module':'M2', 'engine_version':ENGINE_VERSION, 'config_version_id':config.get('config_version_id'),
              'status':'blocked', 'next_action':'REVIEW_M1_PROPERTIES', 'error_code':None, 'rule_ids':[],
              'first_condition':None, 'candidates':[], 'trace':[], 'warnings':[], 'diagnostics':{}, 'explanation':''}
    def block(code, message, action='MANUAL_REVIEW'):
        result.update(error_code=code, explanation=message, next_action=action)
        return result
    if not config.get('dictionaries',{}).get('rules',{}).get('m2'):
        return block('M2_LEGACY_CONFIG','This sample is bound to an M1-only configuration. Copy its registration into a new sample using the active configuration.')
    try: validate_config(config)
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        return block('M2_CONFIG_INVALID', f'M2 configuration cannot be evaluated: {exc}')
    d = config['dictionaries']; rules = d['rules']['m2']; ts = d['thresholds']
    if any(stability.get(k) not in {'stable','sensitive','unknown'} for k in ['acid','base']):
        return block('E02','Acid and base stability must be explicitly registered.')
    excluded = [line for key,line in rules['stability_rule']['exclude'].items() if stability[key]=='sensitive']
    result['excluded_lines'] = excluded
    if excluded:
        result['rule_ids'].append(rules['stability_rule']['id'])
        result['trace'].append({'rule_id':'L5','excluded_lines':excluded,'reason':'Registered stability has priority over chemical classification.'})
    if len(excluded) == 2:
        return block('M2_NO_ALLOWED_LINE','Both acid and base lines are excluded by registered sensitivity; no condition can be selected.')
    if any(stability[k]=='unknown' for k in ['acid','base']):
        result['warnings'].append('Unknown stability is not evidence of stability; verify compatibility before physical screening.')
    if any(stability.get(k)=='sensitive' for k in ['heat','light']):
        result['warnings'].append('Registered heat/light sensitivity requires handling review; it does not select an acid/base line.')
    sites = properties.get('pka_sites')
    if not isinstance(sites,list) or any(not isinstance(s,dict) or s.get('type') not in {'acid','base'} or not finite(s.get('value')) or not -30<=s['value']<=40 for s in sites):
        return block('E02','A reviewed list of finite acid/base pKa sites is required. Missing sites are not neutral.', 'REVIEW_M1_PROPERTIES')
    acid = min((s['value'] for s in sites if s['type']=='acid'),default=None)
    base = max((s['value'] for s in sites if s['type']=='base'),default=None)
    flags = {'has_acid':acid is not None and acid<=ts['strongest_acid_pka']['value'],
             'has_base':base is not None and base>=ts['strongest_base_pka']['value']}
    lr = next(r for r in rules['line_rules'] if r['when']==flags)
    line = lr['line']
    if line in excluded: line = next(l for l in rules['stability_rule']['fallback_order'] if l not in excluded)
    result['rule_ids'].append(lr['id'])
    result['trace'].append({'rule_id':lr['id'], 'strongest_acid_pka':acid,'strongest_base_pka':base,
                            'acid_threshold':ts['strongest_acid_pka']['value'],'base_threshold':ts['strongest_base_pka']['value'],
                            'has_acid':flags['has_acid'],'has_base':flags['has_base'],'chemical_line':lr['line'],'selected_line':line})
    diag = result['diagnostics']; diag.update(compound_class=lr['class'],line_rule=lr['id'],chemical_line=lr['line'],line=line)
    field = 'logd_ph2_0' if line=='M01' else 'logd_ph10_5'
    values = {'selected_logd':properties.get(field),'tpsa':properties.get('tpsa')}
    if not all(finite(v) for v in values.values()) or values['tpsa']<0 or not isinstance(properties.get('aromatic_rings'),int) or isinstance(properties.get('aromatic_rings'),bool) or properties['aromatic_rings']<0:
        return block('E02',f'{field}, non-negative TPSA and aromatic ring count are required. Line classification is diagnostic only.', 'REVIEW_M1_PROPERTIES')
    matched = []
    for r in rules['risk_rules']:
        if r.get('default'): continue
        hits=[]
        for pred in r['any']:
            threshold = ts[pred['threshold']]['value']
            if 'index' in pred: threshold=threshold[pred['index']]
            val=values[pred['field']]
            ok={'lt':val<threshold,'gt':val>threshold,'le':val<=threshold,'ge':val>=threshold}[pred['op']]
            if ok: hits.append({'field':pred['field'],'value':val,'op':pred['op'],'threshold':threshold})
        if hits: matched.append((r,hits))
    risk,hits=matched[0] if matched else (rules['risk_rules'][-1],[])
    diag.update(risk_rule=risk['id'],risk_label=risk['label'],selected_logd=values['selected_logd'],logd_field=field,tpsa=values['tpsa'],aromatic_rings=properties['aromatic_rings'])
    result['rule_ids'].append(risk['id']);result['trace'].append({'rule_id':risk['id'],'matched_predicates':hits,'overlapping_rules':[r['id'] for r,_ in matched]})
    if len(matched)>1: result['warnings'].append('Multiple risk rules match; configured first-match priority selects '+risk['id']+'.')
    # Diagnostics may be shown, but unreviewed/partial records never yield actionable conditions.
    if properties.get('status') not in {'reviewed','estimated_reviewed'} or properties.get('ready_for_m2') is not True or not properties.get('target_ions'):
        return block('E02','M1 property review is incomplete. Diagnostic labels are not an approved screening condition.', 'REVIEW_M1_PROPERTIES')
    for key,expected in [('strongest_acid_pka',acid),('strongest_base_pka',base)]:
        if properties.get(key)!=expected:
            return block('E02','Property summary does not agree with the full pKa site list.', 'REVIEW_M1_PROPERTIES')
    candidates=[]; candidate_rule=None
    for cr in rules['candidate_rules']:
        if cr['line']!=line or cr['risk']!=risk['id']:continue
        if 'min_aromatic_threshold' in cr and properties['aromatic_rings']<ts[cr['min_aromatic_threshold']]['value']:continue
        candidate_rule=cr; candidates=list(cr['columns']);break
    if candidate_rule:result['rule_ids'].append(candidate_rule['id'])
    first=rules['first_column']; candidates=[c for c in candidates if c!=first]
    if rules['start_with_candidate'] and candidates:
        first,candidates=candidates[0],[first]+candidates[1:]
        result['warnings'].append('Candidate-first option enabled; this differs from the default SOP C01 first screen.')
    cols={c['column_id']:c for c in d['columns']};phase=next(p for p in d['mobile_phases'] if p['id']==line)
    def condition(cid,rule_id):
        return {'line':line,'column_id':cid,'column_name':cols[cid]['name'],'rule_id':rule_id,
                'column_status':cols[cid]['status'],'ph_range':deepcopy(cols[cid]['ph_range'])}
    result['first_condition']=condition(first,candidate_rule['id'] if first!=rules['first_column'] and candidate_rule else 'FIRST_COLUMN')
    result['first_condition']['attempt_no']=1
    result['candidates']=[dict(condition(cid,candidate_rule['id']),rank=i+1,activation='Only after a compatible observed M3 failure') for i,cid in enumerate(candidates)]
    result['candidate_order_deferred']=not candidates
    result['mobile_phase']=deepcopy(phase)
    result['method_reference']=deepcopy(d.get('methods',{}).get('screening'))
    result['warnings'].append('Risk labels and candidates are predictions, not observed retention or a guarantee of separation.')
    if phase.get('status')=='to_confirm' or line=='M02':result['warnings'].append('Basic-phase composition/pH requires lab confirmation; no instrument method is dispatched.')
    result.update(status='ready',error_code=None,next_action='SELECT_FIRST_CONDITION',
                  explanation=f"{lr['id']}: {lr['class']}; selected {line}{' after L5 stability exclusion' if line!=lr['line'] else ''}. {risk['id']}: {risk['label']} retention risk. First {first}; "+('candidates '+', '.join(candidates) if candidates else 'candidate order awaits the M3 failure type')+'.')
    return result


def replay_m2(properties, stability, old_config, new_config):
    before=decide_m2(properties,stability,old_config);after=decide_m2(properties,stability,new_config)
    def signature(d):
        return {k:d.get(k) for k in ['status','error_code','rule_ids','diagnostics','first_condition','candidates','excluded_lines']}
    return {'changed':signature(before)!=signature(after),'before':before,'after':after,
            'from_config_id':old_config.get('config_version_id'),'to_config_id':new_config.get('config_version_id')}
