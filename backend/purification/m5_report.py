"""Read-only, printable presentation of recorded M5 evidence."""
from html import escape


def display(value):
    return format(value, '.6g') if isinstance(value, float) else ('—' if value is None else str(value))


def text(value):
    return escape(display(value), quote=True)


def table(headers, rows):
    head=''.join(f'<th scope="col">{text(h)}</th>' for h in headers)
    body=''.join('<tr>'+''.join(f'<td>{text(v)}</td>' for v in row)+'</tr>' for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def render_report(sample, session):
    s=session
    fractions=list(s['fractions'].values())
    rules=s['rules']
    summary=table(['Sample','Session','M4 plan','Status'],[[sample['id'],s['id'],s['plan_id'],s['status']]])
    counts={status:sum(f['verdict']['status']==status for f in fractions) for status in ['pass','fail','indeterminate','retest','pending']}
    summary+=table(['Passing','Below criteria','Needs review','Retest required','Awaiting results'],[list(counts.values())])
    summary+=f'<p>{text(s.get("last_decision",{}).get("reason"))}</p>'
    method=s['plan']['method'];column=method['column']
    method_table=table(['Column','Dimensions (mm)','Mobile phase','Flow (mL/min)','Planned load (mg)','Reserved crude in session (mg)'],[[
        column.get('name'),f'{column.get("id_mm")} × {column.get("length_mm")}',method.get('mobile_phase_id'),method.get('flow_mL_min'),s['load']['load_mg'],s['reserved_crude_mg']]])
    method_table+=table(['Gradient time (min)','B (%)'],[[g['t_min'],g['B_pct']] for g in method['gradient']])
    criteria=table(['Target purity in both UV channels (%)','USP tailing','Peak height (mAU)','Saved rules'],[[
        s['target_purity_pct'],f'{rules["tailing"][0]}–{rules["tailing"][1]}',f'>{rules["height_min_exclusive"]} and ≤{rules["height_max"]}',rules['version']]])
    criteria+=f'<p>{text(rules["purity_policy"])}</p>'
    overview=table(['Tube','Source B run','Rack / position','Collection (min)','Volume (mL)','Current verdict','Reason'],[[
        f['tube_id'],f['source_run_id'],f'{f["rack"]} / {f["position"]}',f'{display(f["t_start_min"])}–{display(f["t_end_min"])}',f['volume_mL'],f['verdict']['status'],f['verdict']['reason']] for f in fractions]) if fractions else '<p>No fractions recorded yet.</p>'
    evidence=[]
    for f in fractions:
        evidence.append(f'<h3>Tube {text(f["tube_id"])}</h3>')
        if not f['attempts']:evidence.append('<p>Awaiting purity measurements.</p>')
        for a in f['attempts']:
            q=a['request_item']
            evidence.append(f'<h4>Attempt {text(q["attempt"]+1)} · {text(a["run_id"])}</h4>')
            evidence.append(table(['C position','Injection (µL)','Dilution factor','Attempt verdict','Reason'],[[q['position'],q['injection_uL'],q['dilution'],a['verdict']['status'],a['verdict']['reason']]]))
            rows=[]
            data=a['result'].get('by_column',[])
            for row in data if isinstance(data,list) else []:
                if not isinstance(row,dict):continue
                peak=row.get('main_peak') or {}
                if not isinstance(peak,dict):peak={}
                rows.append([row.get('column'),peak.get('area_pct_220'),peak.get('area_pct_254'),peak.get('tailing'),peak.get('tailing_type'),peak.get('height_mAU')])
            evidence.append(table(['Column','UV220 area (%)','UV254 area (%)','Tailing','Convention','Height (mAU)'],rows) if rows else '<p>No column measurements recorded for this attempt.</p>')
    runs=table(['Submitted run','Instrument','Accepted evidence','Decision'],[[r['submitted_run_id'],r['request']['instrument'],'Yes' if r['accepted'] else 'No',r['decision']['reason']] for r in s['runs']]) if s['runs'] else '<p>No instrument runs recorded yet.</p>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>M5 fraction review · {text(sample['id'])}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#faf9fc;color:#30283f;font:14px/1.6 system-ui,sans-serif}}main{{max-width:1120px;margin:auto;padding:32px 20px}}h1{{font-size:28px}}h2{{margin-top:32px;font-size:20px}}h3{{margin-top:24px}}.notice{{background:#f2ecfb;border-left:4px solid #8054bd;padding:16px}}.table-wrap{{overflow-x:auto;margin:16px 0}}table{{width:100%;border-collapse:collapse;background:white}}th,td{{text-align:left;vertical-align:top;border:1px solid #e7e0ef;padding:9px;overflow-wrap:anywhere}}th{{background:#f2ecfb}}.hint{{color:#766784}}@media print{{body{{background:white;font-size:10px}}main{{max-width:none;padding:0}}.print-hint{{display:none}}.table-wrap{{overflow:visible}}thead{{display:table-header-group}}tr{{break-inside:avoid}}h2,h3,h4{{break-after:avoid}}}}
</style></head><body><main><p class="hint">PURIFICATION · M5 PREP &amp; PURITY</p><h1>Fraction review report</h1><p class="notice"><strong>SIMULATED RESULTS — NOT A CERTIFICATE OF ANALYSIS</strong><br>All B/C measurements are synthetic. This report presents saved results; it does not establish recovered mass, authorize pooling or certify delivery purity.</p><p class="hint print-hint">Use your browser’s Print command to print or save as PDF. This report reflects the saved session at the time it is opened.</p><h2>Session summary</h2>{summary}<h2>Preparative method</h2>{method_table}<h2>Saved acceptance criteria</h2>{criteria}<h2>Collected fractions</h2>{overview}<h2>Purity measurements and retests</h2>{''.join(evidence) or '<p>No purity attempts recorded yet.</p>'}<h2>Instrument run record</h2>{runs}<p class="hint">Original per-attempt JSON reports and the complete evidence export remain available in M5. Missing measurements are shown as —; earlier attempts remain separate from current verdicts.</p></main></body></html>'''
