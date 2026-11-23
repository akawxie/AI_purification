"""Pure SOP 4 decisions. Instrument-reported quantities only; never integrate raw signals."""
from copy import deepcopy
from math import isfinite
from .m2 import compatible

DEFAULTS = {'version':'m3-1.1','rt':[0.8,1.8],'tailing':[0.5,2.0],'height':[500,2000],
 'rs':1.5,'pair_tolerance_min':0.05,'neighbor_min':0.2,'window_B':10,'window_B_below':20,'slope_B_per_Vm':1,
 'max_conditions':3,'max_reinject':1,'max_wash':1,'max_halving':1,
 'max_saturation_retries':1,'status':'SOP defaults to tune; saturation retry cap is proposed'}


def target(result, delay, rules):
    detection=result.get('executed_method',{}).get('detection',{})
    if detection.get('target_basis')=='largest_uv_area':
        channel=f"UV{detection['uv_nm'][0]}"
        tables=[t for t in result.get('peak_tables',[]) if t.get('channel')==channel]
        if len(tables)!=1:return None,None
        peaks=tables[0].get('peaks',[])
        if not peaks or any(isinstance(p.get('area'),bool) or not isinstance(p.get('area'),(int,float)) or not isfinite(p['area']) or p['area']<0 for p in peaks):return None,None
        maximum=max(p['area'] for p in peaks)
        largest=[p for p in peaks if p['area']==maximum]
        if maximum<=0 or len(largest)!=1:return None,None
        return largest[0],channel
    tables = result['peak_tables']; ref=result.get('target_peak')
    if ref:
        matches=[p for t in tables if t['channel']==ref['channel'] for p in t['peaks'] if p['peak_no']==ref['peak_no']]
        if len(matches)==1:return matches[0],ref['channel']
        return None,None
    if delay is None:return None,None
    hits=[]
    for t in tables:
        for p in t['peaks']:
            if any(e['found'] and abs(e['rt_min']-delay-p['rt_min'])<=rules['pair_tolerance_min'] for e in result['eic']):hits.append((p,t['channel']))
    # Prefer UV254, but never pick arbitrarily between two peaks in a channel.
    for channel in ['UV254','UV220','UV210']:
        m=[x for x in hits if x[1]==channel]
        if len(m)==1:return m[0]
        if len(m)>1:return None,None
    return None,None


def focused(rt, method, timing, rules, halve=0):
    flow=method['flow_mL_min'];t0=timing['dead_time_min'];td=timing['dwell_volume_mL']/flow
    g=method['gradient']; corrected=rt-t0-td
    if corrected<g[0]['t_min'] or corrected>g[1]['t_min']:raise ValueError('Corrected RT is outside the initial gradient; review timing.')
    be=g[0]['B_pct']+(g[1]['B_pct']-g[0]['B_pct'])*(corrected-g[0]['t_min'])/(g[1]['t_min']-g[0]['t_min'])
    low=max(5,be-rules.get('window_B_below', rules['window_B']));high=min(95,be+rules['window_B'])
    duration=(high-low)*t0/rules['slope_B_per_Vm']*(2**halve)
    return {'elution_B_pct':be,'start_B_pct':low,'end_B_pct':high,'duration_min':duration,
            'gradient':[{'t_min':0,'B_pct':low},{'t_min':duration,'B_pct':high},
                        {'t_min':duration+.1,'B_pct':95},{'t_min':duration+.1+3*t0,'B_pct':95}],
            'dead_volume_mL':t0*flow,'halvings':halve,'timing':deepcopy(timing)}


def decide(result, session, config, properties, stability, candidates):
    rules=session['rules'];ctx=session['context'];condition=ctx['condition'];kind=ctx['run_kind']
    def out(action,rule,reason,**kw):return dict(action=action,rule=rule,reason=reason,**kw)
    def stop(code,reason):return out('escalate',code,reason,error_code=code)
    p,ch=target(result,session['timing'].get('uv_ms_delay_min'),rules)
    def switch(failure):
        line=condition['line'];col=condition['column_id'];base=(properties.get('strongest_base_pka') or -99)>=config['dictionaries']['thresholds']['strongest_base_pka']['value']
        options=[]
        if failure=='F1':
            if line=='M01':
                if col!='C02':options=[('C02','M01')]
                elif base:options=[('C01','M02')]
                else:return stop('E05','Early elution persists on Polar C18; review HILIC manually.')
            elif col!='C05':options=[('C05','M02')]
            else:return stop('E05','Early elution persists on basic polar-compatible column.')
        elif failure=='F2':
            if line=='M01':
                if col in ['C03','C04']:
                    other='C04' if col=='C03' else 'C03'
                    if any(c['column_id']==other and c['line']==line for c in ctx['tried']):return stop('E06','Both acid-line late-elution alternatives exhausted.')
                    options=[(other,line)]
                else:options=[('C03' if properties['aromatic_rings']>=config['dictionaries']['thresholds']['aromatic_rings']['value'] else 'C04',line)]
            else:options=[('C06','M02')] if col!='C06' else [('C01','M01')]
        elif failure=='F3':
            if line=='M01' and base:options=[('C01','M02')]
            elif line=='M02':options=[('C05','M02')]
        options += [(c['column_id'],c['line']) for c in candidates]
        if len(ctx['tried'])>=rules['max_conditions']:return stop('E03','Three screening conditions exhausted.' if rules['max_conditions']==3 else f"{rules['max_conditions']} screening conditions exhausted.")
        columns={c['column_id']:c for c in config['dictionaries']['columns']}
        for col,line in options:
            ph=2 if line=='M01' else 10.5
            if stability['acid' if line=='M01' else 'base']=='sensitive':continue
            if not compatible(columns[col],{'ph':ph},line):continue
            if any(c['column_id']==col and c['line']==line for c in ctx['tried']):continue
            return out('switch',failure,'Use the next untried, pH-compatible condition.',condition={'column_id':col,'line':line,'column_name':columns[col]['name']})
        return stop('M3_NO_CANDIDATE','No untried compatible candidate is specified; manual review required.')
    uv_only=session['method'].get('detection',{}).get('target_basis')=='largest_uv_area' if 'method' in session else result.get('executed_method',{}).get('detection',{}).get('target_basis')=='largest_uv_area'
    if uv_only and p is None:
        channel=f"UV{session['method']['detection']['uv_nm'][0]}"
        tables=[t for t in result.get('peak_tables',[]) if t.get('channel')==channel]
        if len(tables)!=1 or tables[0].get('peaks'):
            return stop('M3_DATA_REVIEW','Missing channel, invalid areas or tied largest UV peaks; manual review required.')
        if kind=='wash_diagnosis' or ctx['wash']>=rules['max_wash']:return stop('E07','No usable UV peak after wash; identity and absence cannot be established by UV alone.')
        return out('wash','F5b','No UV peak at the selected wavelength; one wash diagnosis.')
    if uv_only and kind=='wash_diagnosis':return switch('F2')
    if kind=='wash_diagnosis':
        if any(e['found'] for e in result['eic']):return switch('F2')
        return stop('E07','No target after wash. Review all adducts/polarities, possible degradation and solution turbidity; no degradation identity is inferred.')
    if p is None:
        if result.get('target_peak'):return stop('M3_DATA_REVIEW','Reported target reference is invalid.')
        found=[e for e in result['eic'] if e['found']]
        if found:
            if any(e['rt_min']<=session['timing']['dead_time_min']+rules['pair_tolerance_min'] for e in found):return switch('F1')
            # Existing UV peaks with no unique pairing are not proof of weak UV.
            if any(t['peaks'] for t in result['peak_tables']):return stop('M3_DATA_REVIEW','Ambiguous or unpaired EIC/UV target; review delay and peak assignment.')
            failure='F4'
        else:
            if ctx['wash']>=rules['max_wash']:return stop('E07','No target after wash diagnosis.')
            return out('wash','F5b','One 95% B, three-minute wash diagnosis; does not consume a screening condition.')
    else:
        if p.get('tailing_type')!='USP' or any(p.get(k) is None for k in ['rt_min','tailing','height_mAU']):return stop('M3_DATA_REVIEW','USP tailing, retention and peak height are required; asymmetry is not silently substituted.')
        if kind=='focused_verify':
            rs=[p[k] for k in ['rs_prev','rs_next'] if p.get(k) is not None]
            if not rs:return stop('M3_DATA_REVIEW','Focused verification requires instrument-reported Rs.')
            if min(rs)>=rules['rs']:return out('ready_m4','FOCUSED_PASS','Focused verification passed; ready for M4.',focused=ctx['focused'])
            if ctx['halving']<rules['max_halving']:return out('halve','FOCUSED_RETRY','Halve the gradient slope once.',focused=focused(ctx['screen_rt'],session['screen_method'],session['timing'],rules,1))
            return switch('F3')
        # SOP priority: absent target > retention > shape > low height. Saturation is assessed after retention/shape.
        failure='F1' if p['rt_min']<rules['rt'][0] else 'F2' if p['rt_min']>rules['rt'][1] else 'F3' if p['tailing']>rules['tailing'][1] else 'F3_FRONT' if p['tailing']<rules['tailing'][0] else 'F4' if p['height_mAU']<=rules['height'][0] else 'F6' if p['height_mAU']>rules['height'][1] else None
        if failure in ['F1','F2','F3']:return switch(failure)
        if failure is None:
            try:f=focused(p['rt_min'],session['screen_method'],session['timing'],rules)
            except ValueError as e:return stop('M3_DATA_REVIEW',str(e))
            rs=[p[k] for k in ['rs_prev','rs_next'] if p.get(k) is not None]
            neighbors=[q for t in result['peak_tables'] if t['channel']==ch for q in t['peaks'] if q['peak_no']!=p['peak_no'] and abs(q['rt_min']-p['rt_min'])<=rules['neighbor_min']]
            verify=min(rs)<rules['rs'] if rs else bool(neighbors)
            return out('verify' if verify else 'ready_m4','SCREEN_PASS','Calculate focused gradient; '+('verification required.' if verify else 'verification may be skipped under SOP 4.6.'),focused=f,screen_rt=p['rt_min'])
    if failure=='F6':
        if ctx['saturation']>=rules['max_saturation_retries']:return stop('M3_SATURATION','Saturation persists after dilution; proposed retry cap reached.')
        return out('dilute','F6','Halve injection volume; does not consume a condition.')
    if failure=='F3_FRONT':
        if ctx['reinject']>=rules['max_reinject']:return switch('F3')
        return out('reinject','F3_FRONT','Halve injection volume; if persistent review solvent strength and apply F3.',factor=.5)
    if ctx['reinject']<rules['max_reinject']:return out('reinject','F4','Double injection volume once, within SOP 2–5× range.',factor=2)
    if uv_only:return stop('E04','Weak UV persists at the selected wavelength after one adjustment; review manually.')
    # Re-evaluate the already acquired UV220 channel without an additional injection.
    alternate=next((q for t in result['peak_tables'] if t['channel']=='UV220' for q in t['peaks'] if p and abs(q['rt_min']-p['rt_min'])<=rules['pair_tolerance_min'] and q.get('height_mAU',0)>rules['height'][0]),None)
    if alternate and ch!='UV220':
        revised=deepcopy(result);revised['target_peak']={'channel':'UV220','peak_no':alternate['peak_no'],'matched_by':'paired'}
        return decide(revised,session,config,properties,stability,candidates)
    return stop('E04','Weak UV persists after one load adjustment and available UV220 review; manual MS-led assessment required.')
