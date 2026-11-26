"""Read-only document presentation of saved A/B/C methods and M6/M7 evidence."""
import json
from datetime import datetime
from .m5_report import display, table, text


def paragraph(value, css=''):
    return f'<p class="{css}">{text(value)}</p>'


def readable(value):
    return str(value).replace('_',' ') if value is not None else 'Not recorded'


def date_label(value):
    if not value:return 'Not recorded'
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).strftime('%d %b %Y, %H:%M:%S %Z').strip()
    except (ValueError,TypeError,AttributeError):return str(value)


def analytical_trials(sample, session):
    """Use saved dispatch identities; never fetch or reclassify instrument data."""
    trials={};pending=None;submitted=None;session_id=None
    for decision in sample.get('decisions',[]):
        if decision['module']!='M3':continue
        output=decision.get('output',{});action=decision.get('next_action')
        if action=='PREPARE_AND_LOAD_A':session_id=output.get('id')
        if action=='RESTART_MOCK_A':session_id=output.get('new_session_id')
        if action=='CONFIRM_LOAD_A':pending=output.get('request')
        if action=='SUBMIT_MOCK_A':
            submitted=output.get('run_id')
            if submitted:
                trials[submitted]={'id':submitted,'request':pending or output.get('request',{}),
                                   'session_id':session_id,'status':output.get('status','submitted')}
            pending=None
        if isinstance(output.get('run'),dict):
            run=output['run'];rid=output.get('submitted_run_id') or submitted or run.get('run_id')
            trial=trials.setdefault(rid,{'id':rid,'session_id':session_id})
            trial.setdefault('request',{} if output.get('verdict',{}).get('rule')=='M3_METHOD_MISMATCH' else run.get('request',{}))
            trial.update(status=run.get('status'),response=run,decision=output.get('verdict',{}))
    sessions=[*(session or {}).get('previous_sessions',[])]
    if session:sessions.append(session)
    for saved in sessions:
        last=saved.get('last_run',{})
        for rid in saved.get('runs',[]):
            if rid in trials:trials[rid]['session_id']=saved.get('id')
            if rid not in trials:
                run=last if last.get('run_id')==rid else {}
                active=rid==saved.get('active_run')
                trials[rid]={'id':rid,'session_id':saved.get('id'),
                    'request':run.get('request') or (saved.get('pending_request',{}) if active else {}),
                    'response':run,'status':run.get('status',saved.get('status') if active else 'Result not recorded'),
                    'decision':saved.get('last_decision',{}) if run else {}}
        if saved.get('status') in ['awaiting_load','dispatching']:
            trials['pending-'+saved['id']]={'id':None,'session_id':saved['id'],
                'status':'Not submitted' if saved['status']=='awaiting_load' else 'Submission pending',
                'request':saved.get('pending_request') or {'method':saved.get('method',{}),
                    'run_kind':saved.get('context',{}).get('run_kind'),
                    'injection_uL':saved.get('context',{}).get('injection_uL')}}
    return list(trials.values())


class MethodCatalog:
    def __init__(self,dictionaries):
        self.dictionaries=dictionaries;self.entries={}

    def reference(self,instrument,method,config_id):
        if not method:return 'Not recorded'
        key=(instrument,config_id,json.dumps(method,sort_keys=True))
        if key not in self.entries:
            self.entries[key]={'id':f'M{len(self.entries)+1:02d}','instrument':instrument,
                               'method':method,'config_id':config_id}
        return self.entries[key]['id']

    def render(self):
        cards=[]
        for entry in self.entries.values():
            method=entry['method'];column=method.get('column',{})
            phase=next((p for p in self.dictionaries.get(entry['config_id'],{}).get('mobile_phases',[])
                        if p['id']==method.get('mobile_phase_id')),None)
            cards.append(f'<article class="method"><h3 id="method-{entry["id"]}">{entry["id"]} · Instrument {text(entry["instrument"])} · {text(column.get("name") or method.get("column_id"))}</h3>')
            cards.append(paragraph(f"Column {display(method.get('column_id'))}: {display(column.get('name'))}. "
                f"Internal diameter {display(column.get('id_mm'))} mm; length {display(column.get('length_mm'))} mm; "
                f"particle size {display(column.get('particle_um'))} µm. Flow {display(method.get('flow_mL_min'))} mL/min; "
                f"temperature {display(method.get('column_temp_C'))} °C."))
            cards.append(paragraph(f"Mobile phase {display(method.get('mobile_phase_id'))}"+
                (f" ({phase.get('name','')}); A: {phase.get('a','Not recorded')}; B: {phase.get('b','Not recorded')}." if phase else '. Composition not recorded in the saved dictionary.')))
            detection=method.get('detection',{});waves=detection.get('uv_nm',[])
            cards.append(paragraph('UV detection: '+(', '.join(f'{display(w)} nm' for w in waves) if waves else 'Not recorded')+
                                   f". Method type: {readable(method.get('method_kind',method.get('kind')))}. Saved configuration: {display(entry['config_id'])}."))
            if method.get('columns'):
                cards.append(paragraph('Purity column sequence: '+'; '.join(
                    f"{c.get('id','—')}: {c.get('name','—')} ({c.get('selectivity','selectivity not recorded')})" for c in method['columns'])+'.'))
            points=method.get('gradient',[])
            cards.append(table(['Time (min)','Mobile phase B (%)'],[[p.get('t_min'),p.get('B_pct')] for p in points]) if points else paragraph('Gradient not recorded.'))
            cards.append('</article>')
        return ''.join(cards) or paragraph('No saved methods available.')


def method_link(reference):
    return f'<a href="#method-{reference}">{reference}</a>' if reference.startswith('M') and reference[1:].isdigit() else text(reference)


def collection_description(collection):
    ions='; '.join(f"{t.get('adduct','target')} m/z {display(t.get('mz'))}" for t in collection.get('targets',[])) or 'Not recorded'
    return paragraph(f"Collection trigger: {readable(collection.get('trigger'))}. Targets: {ions}. "
        f"m/z window ±{display(collection.get('mz_window'))}; intensity threshold {display(collection.get('intensity_threshold'))}; "
        f"collector delay {display(collection.get('collector_delay_min'))} min; tube volume {display(collection.get('tube_volume_mL'))} mL. "
        f"UV trigger required: {'Yes' if collection.get('require_uv') else 'No'}.")


def analytical_section(trials,catalog,config_id):
    body=[]
    for number,trial in enumerate(trials,1):
        req=trial.get('request',{});method=req.get('method',{});decision=trial.get('decision') or {}
        ref=catalog.reference('A',method,config_id);run=trial.get('response',{})
        body.append(f'<article class="trial"><h3>A{number:02d} · {text(readable(req.get("run_kind")))}</h3>')
        body.append(f'<p>Method {method_link(ref)}. Run {text(trial.get("id") or "Not submitted")}; session {text(trial.get("session_id"))}. Status: <strong>{text(readable(trial.get("status")))}</strong>. Injection {text(req.get("injection_uL"))} µL at {text(req.get("vial",{}).get("conc_mg_mL"))} mg/mL.</p>')
        outcomes={'ready_m4':'Ready for M4 method transfer','verify':'Focused verification required',
                  'halve':'Repeat with reduced gradient slope','switch':'Try the next condition',
                  'reinject':'Reinjection required','dilute':'Reduce injection volume',
                  'wash':'Wash diagnosis required','escalate':'Manual review required'}
        body.append(paragraph(f"Decision: {outcomes.get(decision.get('action'),readable(decision.get('action')))}. {decision.get('reason') or run.get('error',{}).get('message') or 'No evaluated outcome recorded.'}"))
        mismatch=decision.get('rule')=='M3_METHOD_MISMATCH'
        if mismatch:
            body.append(paragraph('Returned run or method did not match the submission. Returned measurements are excluded from this report’s accepted evidence.','notice'))
        result=run.get('result') if not mismatch and run.get('status')=='completed' else None
        peaks=[]
        for channel in (result or {}).get('peak_tables',[]):
            for peak in channel.get('peaks',[]):
                peaks.append([channel.get('channel'),peak.get('peak_no'),peak.get('rt_min'),peak.get('area_pct'),
                              peak.get('height_mAU'),peak.get('tailing'),peak.get('tailing_type'),peak.get('rs_prev'),peak.get('rs_next')])
        body.append(table(['Channel','Peak','RT (min)','Area (%)','Height (mAU)','Tailing','Type','Rs previous','Rs next'],peaks) if peaks else paragraph('No accepted peak measurements recorded.'))
        body.append('</article>')
    return ''.join(body) or paragraph('No analytical runs recorded.')


def bc_section(sessions,catalog,instrument):
    body=[];number=0
    for session in sessions:
        for run in session.get('runs',[]):
            req=run.get('request',{})
            if req.get('instrument')!=instrument:continue
            number+=1;payload=req.get('payload',{});response=run.get('response') or {};decision=run.get('decision') or {}
            ref=catalog.reference(instrument,req.get('method',{}),session.get('config_id'))
            body.append(f'<article class="trial"><h3>{instrument}{number:02d} · {text(readable(payload.get("run_kind","fraction purity")))}</h3>')
            body.append(f'<p>Method {method_link(ref)}. Run {text(run.get("submitted_run_id"))}; session {text(session.get("id"))}. Status: <strong>{text(readable(response.get("status")))}</strong>. Evidence accepted: <strong>{"Yes" if run.get("accepted") else "No"}</strong>.</p>')
            body.append(paragraph(decision.get('reason') or response.get('error',{}).get('message') or 'No evaluated outcome recorded.'))
            result=(response.get('result') or {}) if run.get('accepted') else {}
            if instrument=='B':
                volume=payload.get('injection_mL')
                body.append(paragraph(f"Submitted injection: {display(volume*1000 if volume is not None else None)} µL; "
                    f"total crude {display(payload.get('load_mg'))} mg at {display(payload.get('conc_mg_mL'))} mg/mL. "
                    f"Vial {display(payload.get('position'))}; rack {display(payload.get('rack'))}."))
                policy=session.get('plan',{}).get('load_policy',{})
                body.append(paragraph(f"Saved reference crude load: {display(policy.get('reference_load_mg',session.get('plan',{}).get('load_mg')))} mg; "
                    f"configured injection-volume limit: {display(policy.get('max_injection_uL'))} µL."))
                adjustment=session.get('load',{}).get('operator_adjustment')
                if adjustment:body.append(paragraph(f"Load adjustment: {display(adjustment.get('recommended_load_mg'))} mg recommended; "
                    f"{display(adjustment.get('adjusted_load_mg'))} mg submitted. Reason: {adjustment.get('reason','Not recorded')}."))
                body.append(collection_description(payload.get('collection',{})))
                fractions=result.get('fractions',[])
                body.append(table(['Tube','Rack / position','Start (min)','End (min)','Volume (mL)','Trigger m/z'],[
                    [f.get('tube_id'),f"{f.get('rack','—')} / {f.get('position','—')}",f.get('t_start_min'),f.get('t_end_min'),f.get('volume_mL'),f.get('trigger_mz')] for f in fractions]) if fractions else paragraph('No accepted collected fractions recorded.'))
            else:
                body.append(paragraph(f"Source preparative run: {display(payload.get('source_run_id'))}. Each row below is a saved tube/column measurement; earlier retests remain separate."))
                rules=session.get('rules',{});tailing=rules.get('tailing',[None,None])
                body.append(paragraph(f"Saved acceptance criteria: both UV channels ≥{display(session.get('target_purity_pct'))}%; "
                    f"USP tailing {display(tailing[0])}–{display(tailing[1])}; height >{display(rules.get('height_min_exclusive'))} "
                    f"and ≤{display(rules.get('height_max'))} mAU. Rule version {display(rules.get('version'))}."))
                requested={i['tube_id']:i for i in payload.get('items',[])};measurements=[]
                body.append(table(['Requested tube','C position','Attempt','Injection (µL)','Dilution factor'],[
                    [i.get('tube_id'),i.get('position'),i.get('attempt')+1 if i.get('attempt') is not None else None,
                     i.get('injection_uL'),i.get('dilution')] for i in requested.values()]))
                for item in result.get('items',[]):
                    body.append(paragraph(f"Tube {display(item.get('tube_id'))}: instrument item status {readable(item.get('status'))}."))
                    columns=item.get('by_column',[])
                    for row in columns if isinstance(columns,list) else []:
                        if not isinstance(row,dict):continue
                        peak=row.get('main_peak') or {}
                        if not isinstance(peak,dict):peak={}
                        measurements.append([item.get('tube_id'),row.get('column'),peak.get('rt_min'),peak.get('area_pct_220'),
                            peak.get('area_pct_254'),f"{display(peak.get('tailing'))} ({display(peak.get('tailing_type'))})",peak.get('height_mAU')])
                body.append(table(['Tube','Column','RT (min)','UV220 (%)','UV254 (%)','Tailing (type)','Height (mAU)'],measurements) if measurements else paragraph('No accepted purity measurements recorded.'))
                # Verdicts are saved per attempt, not inferred from the latest tube status.
                verdicts=[]
                for fraction in session.get('fractions',{}).values():
                    for attempt in fraction.get('attempts',[]):
                        if attempt.get('run_id')==run.get('submitted_run_id'):
                            verdict=attempt.get('verdict',{})
                            verdicts.append([fraction['tube_id'],verdict.get('status'),verdict.get('reason')])
                if verdicts:body.append(table(['Tube','Attempt verdict','Reason'],verdicts))
            body.append('</article>')
        pending=session.get('pending_request',{})
        if session.get('status','').startswith(('running_','dispatching_')) and pending.get('instrument')==instrument:
            ref=catalog.reference(instrument,pending.get('method',{}),session.get('config_id'))
            body.append(f'<p>Session {text(session["id"])}: method {method_link(ref)} is {text(readable(session["status"]))}. Results are not yet recorded.</p>')
        if instrument=='B' and session.get('status') in ['awaiting_b','superseded'] and not session.get('runs'):
            ref=catalog.reference('B',session.get('plan',{}).get('method',{}),session.get('config_id'))
            body.append(f'<p>Session {text(session["id"])}: method {method_link(ref)}, planned load {text(session.get("load",{}).get("load_mg"))} mg. Not submitted{ "; plan superseded" if session["status"]=="superseded" else "" }; no experimental results.</p>')
    return ''.join(body) or paragraph(f'No Instrument {instrument} runs recorded.')


def completion_section(workflow,catalog,config_id):
    locked=workflow.get('locked_method');body=[]
    if locked:
        ref=catalog.reference('B',locked.get('method',{}),config_id)
        body.append(f'<h3>Locked preparative method</h3><p>Method {method_link(ref)} was locked as {text(locked.get("id"))} by {text(locked.get("locked_by"))} at {text(date_label(locked.get("locked_at")))}. Qualification session: {text(locked.get("source_session_id"))}. The actual qualifying crude load was {text(locked.get("qualification_load_mg",locked.get("load_mg")))} mg.</p>')
        body.append(paragraph('Subsequent automatic injections are planned from the saved dictionary limits and remaining target. Manual changes apply to one injection. '+
            (f"A reviewed overload ceiling of {display(locked['production_max_load_mg'])} mg remains binding." if locked.get('production_max_load_mg') is not None else 'No separate reviewed overload ceiling is recorded.')))
        body.append(collection_description(locked.get('collection',{})))
        purity_ref=catalog.reference('C',locked.get('purity_method',{}),config_id)
        body.append(f'<p>Locked purity test method: {method_link(purity_ref)}.</p>')
    else:body.append('<h3>Locked preparative method</h3><p>No method has been locked.</p>')
    for previous in workflow.get('previous_locked_methods',[]):
        ref=catalog.reference('B',previous.get('method',{}),config_id)
        body.append(f'<p>Earlier lock {text(previous.get("id"))}, method {method_link(ref)}, qualification load {text(previous.get("load_mg"))} mg, is retained as historical evidence and is no longer the current lock.</p>')
    pool=workflow.get('pool');body.append('<h3>Pooling record</h3>')
    if pool:
        body.append(paragraph(f"Qualified fractions were pooled into receiving vessel {display(pool.get('vessel'))}. "
            f"The pooled target mass is estimated at {display(pool.get('estimated_mass_mg',pool.get('mass_mg')))} mg "
            f"({pool.get('mass_confidence','low')} confidence). Transfer was confirmed by {display(pool.get('confirmed_by'))} at {date_label(pool.get('at'))}."))
        body.append(paragraph('Pooled tubes: '+', '.join(pool.get('tube_ids',[]))+'.'))
    else:body.append(paragraph('Pooling has not been recorded.'))
    delivery=workflow.get('delivery');body.append('<h3>Drying and delivery record</h3>')
    if delivery:
        body.append(paragraph(f"The recorded drying method is {readable(delivery.get('drying_method'))}. "
            f"Final dry mass entered: {display(delivery.get('dry_mass_mg'))} mg. Delivered salt form: {display(delivery.get('salt_form'))}. "
            f"Difference from the pooled planning estimate: {display(delivery.get('variance_vs_estimate_mg'))} mg."))
        body.append(paragraph(f"Salt conversion confirmed: {'Yes' if delivery.get('salt_conversion_confirmed') else 'No'}. "
            f"Drying, weighing and delivery confirmation: {'Yes' if delivery.get('drying_and_weighing_confirmed') else 'Not recorded'}. "
            f"Recorded by {display(delivery.get('recorded_by'))} at {date_label(delivery.get('at'))}."))
        body.append('<h4>Drying and weighing evidence</h4>'+paragraph(delivery.get('evidence_note'),'evidence'))
    else:body.append(paragraph('Final drying, weighing and delivery have not been recorded.'))
    return ''.join(body)


STYLE='''
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#e8ebef;color:#202b36;font:11pt/1.55 Georgia,"Times New Roman",serif}
.toolbar{position:sticky;top:0;z-index:2;background:#172d41;color:white;display:flex;justify-content:space-between;align-items:center;gap:16px;padding:12px 24px;font:14px/1.4 system-ui,sans-serif}.report-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.toolbar button,.toolbar .word-download{background:white;color:#172d41;border:0;border-radius:4px;padding:10px 16px;font:600 14px system-ui;cursor:pointer}.toolbar .word-download{background:#dcebf7}
main{width:210mm;max-width:calc(100% - 24px);margin:24px auto;background:white;padding:20mm 17mm;box-shadow:0 3px 20px #182b3e18}
.masthead{font:10pt system-ui,sans-serif;letter-spacing:.15em;color:#526b80;border-bottom:2px solid #254c6a;padding-bottom:10px}.title{font:700 26pt/1.2 Georgia,serif;margin:20px 0 12px;color:#173b58}.subtitle{font:11pt/1.5 system-ui;color:#526372}h2{font:700 16pt/1.25 Georgia,serif;border-bottom:1px solid #a8b7c4;padding-bottom:7px;margin:30px 0 14px;color:#173b58}h3{font-size:12pt;margin:22px 0 8px}h4{font-size:11pt;margin-bottom:6px}p{margin:8px 0;overflow-wrap:anywhere}.notice{border-left:3px solid #708ca2;background:#f0f4f7;padding:10px 14px;font:10pt/1.5 system-ui}.metadata{font:10pt/1.6 system-ui;color:#526372}.contents{font:10pt/1.8 system-ui;padding:12px 18px;border:1px solid #dae1e7}.contents a{display:block}a{color:#245b85;text-decoration:none}table{border-collapse:collapse;width:100%;font:8.5pt/1.45 system-ui,sans-serif;margin:12px 0;table-layout:fixed}th,td{border:1px solid #cbd5dd;padding:7px 6px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#edf2f6;color:#28455e;font-weight:650}thead{display:table-header-group}tr{break-inside:avoid}.trial,.method{border-bottom:1px solid #e1e6eb;padding-bottom:12px}.evidence{white-space:pre-wrap;border:1px solid #dbe2e8;padding:12px}.footer{margin-top:32px;border-top:1px solid #a8b7c4;padding-top:10px;font:9pt/1.5 system-ui;color:#617180}section{scroll-margin-top:70px}
@page{size:A4;margin:18mm 16mm 20mm;@bottom-right{content:"Page " counter(page) " of " counter(pages);font:9pt sans-serif;color:#617180}}
@media print{body{background:white;font-size:10pt}.toolbar{display:none}main{width:auto;max-width:none;margin:0;padding:0;box-shadow:none}h2,h3,h4{break-after:avoid}h2{margin-top:22px}table{font-size:8pt}.table-wrap{overflow:visible}.notice,.contents{break-inside:avoid}a{color:inherit}.contents a{color:#245b85}}
@media screen and (max-width:700px){main{padding:24px 16px}.toolbar{padding:10px 12px}.toolbar span{display:none}table{font-size:8pt}th,td{padding:5px 3px}}
'''


def render_report(sample,workflow,accounting,sessions,analytical_session,dictionaries,generated_at):
    config_id=sample.get('config_id');catalog=MethodCatalog(dictionaries)
    trials=analytical_trials(sample,analytical_session)
    analytical=analytical_section(trials,catalog,config_id)
    preparative=bc_section(sessions,catalog,'B');purity=bc_section(sessions,catalog,'C')
    locked=workflow.get('locked_method',{}) or {}
    source=next((s for s in sessions if s['id']==locked.get('source_session_id')),None)
    completion=completion_section(workflow,catalog,source.get('config_id') if source else config_id)
    reg=sample['registration'];parts=[]
    parts.append(f'<header><p class="masthead">PURIFICATION · EXPERIMENT RECORD</p><h1 class="title">Purification development<br>and delivery report</h1><p class="subtitle">{text(reg.get("task_name"))}</p><p class="metadata">Sample {text(sample["id"])} · Revision {text(sample.get("revision"))}<br>Report generated {text(date_label(generated_at))} · Saved workflow status: {text(readable(workflow.get("status")))}</p></header>')
    parts.append('<p class="notice"><strong>SIMULATED RESULTS · SOFTWARE VERIFICATION</strong><br>Instrument A/B/C results are synthetic. Fraction target masses are low-confidence planning estimates. The final dry mass is an operator-entered record; this report does not independently verify weighing or issue a customer certificate.</p>')
    headings=[('summary','1  Sample and outcome'),('completion','2  Locked method, pooling and delivery'),('methods','3  Method details and references'),('analytical','4  Analytical screening and verification'),('preparative','5  Preparative runs and collection'),('purity','6  Purity measurements and retests'),('accounting','7  Target mass accounting'),('ledger','8  Fraction disposition and review history')]
    parts.append('<nav class="contents" aria-label="Report contents">'+''.join(f'<a href="#{key}">{label}</a>' for key,label in headings)+'</nav>')
    def section(key,label,body):return f'<section id="{key}"><h2>{label}</h2>{body}</section>'
    summary=paragraph(f"Starting crude material: {display(reg.get('crude_mg'))} mg in {display(reg.get('solvent'))}, "
        f"registered total concentration {display(reg.get('conc_mg_mL'))} mg/mL. Requested delivery: {display(reg.get('deliver_mg'))} mg "
        f"at ≥{display(reg.get('target_purity_pct'))}% purity, as {display(reg.get('salt_form'))}.")
    summary+=paragraph(f"Cumulative accepted target estimate: {display(workflow.get('qualified_mass_mg'))} mg. "
        f"Optimization rounds: {display(workflow.get('rounds'))}. {workflow.get('reason') or ''}")
    summary+=paragraph('This report includes all saved A/B/C trials, including earlier sessions, failed runs and retests. Unsubmitted recommendations are explicitly identified and have no experimental result.')
    parts.append(section('summary',headings[0][1],summary));parts.append(section('completion',headings[1][1],completion))
    parts.append(section('methods',headings[2][1],paragraph('Method references identify the exact saved settings used by the trials below. Repeated runs share a reference only when their method and saved configuration match. No current dictionary edits are substituted for historical settings.')+catalog.render()))
    parts.append(section('analytical',headings[3][1],analytical));parts.append(section('preparative',headings[4][1],preparative));parts.append(section('purity',headings[5][1],purity))
    mass=paragraph('Injection volumes below are actual saved Instrument B submissions. Collection-tube volumes and Instrument C aliquot injections are separate. Accepted target estimates are counted in full, including amounts above the requested goal.')
    mass+=table(['B run','B injection (µL)','Crude (mg)','Expected target (mg)','Accepted target (mg)','Cumulative target (mg)'],[
        [r['source_run_id'],r['injection_uL'],r['injected_total_mass_mg'],r['expected_target_mg'],r['accepted_target_mg'],r['cumulative_target_mg']] for r in accounting['rows']])
    if not accounting['consistent']:mass+=paragraph('Mass-accounting mismatch: review saved evidence before using these totals.','notice')
    parts.append(section('accounting',headings[6][1],mass))
    fractions={tid:f for s in sessions for tid,f in s.get('fractions',{}).items()}
    fractions.update(workflow.get('qualified',{}))
    disposition=table(['Tube','Disposition','Rack / position','Estimated target (mg)','Confidence','Minimum purity (%)'],[
        [tid,'Qualified' if tid in workflow.get('qualified',{}) else 'Held separately' if tid in workflow.get('secondary',[]) else readable(f.get('verdict',{}).get('status','Not reviewed')),
         f"{f.get('rack','—')} / {f.get('position','—')}",f.get('estimated_target_mg',f.get('recovered_mg')),
         f.get('mass_confidence','Not recorded'),f.get('purity_pct',f.get('verdict',{}).get('minimum_purity_pct'))]
        for tid,f in fractions.items()])
    for number,review in enumerate(workflow.get('reviews',[]),1):
        disposition+=f'<h3>Review {number} · {text(review.get("session_id"))}</h3>'
        disposition+=paragraph(f"Phase: {readable(review.get('run_phase','legacy'))}. Diagnosis: {readable(review.get('diagnosis'))}. "
            f"Estimated passing target {display(review.get('estimated_passing_mass_mg',review.get('recovered_mg')))} mg; "
            f"expected {display(review.get('expected_recovery_mg'))} mg. "
            f"Counts toward delivery: {'No' if review.get('counts_toward_delivery') is False else 'Yes'}. "
            f"Reviewed by {display(review.get('actor'))} at {date_label(review.get('created_at'))}.")
        disposition+=paragraph(review.get('evidence_note'))
    links=''.join(f'<p><a href="/api/samples/{text(sample["id"])}/m5/sessions/{text(s["id"])}/report">Fraction evidence for session {text(s["id"])}</a></p>' for s in sessions)
    parts.append(section('ledger',headings[7][1],disposition+'<h3>Source session reports</h3>'+links))
    parts.append(paragraph('End of report · Generated from saved sample records. Missing values are shown as —. Report generation does not submit instrument work or alter experiment history.','footer'))
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Purification report · {text(sample["id"])}</title><style>{STYLE}</style></head><body><div class="toolbar"><span>Purification experiment report · A4 document</span><div class="report-actions"><a class="word-download" href="/api/samples/{text(sample["id"])}/m7/report.docx" download>Download Word (.docx)</a><button type="button" onclick="window.print()">Print / Save PDF</button></div></div><main>{"".join(parts)}</main></body></html>'
