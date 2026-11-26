"""Report completeness, historical identity, safe prose and read-only behavior."""
from copy import deepcopy
from io import BytesIO
from docx import Document
from fastapi.testclient import TestClient
from purification.main import create_app
from purification.storage import Store
from purification.production_report import analytical_trials, render_report
from purification.production_report_docx import render_docx, ReportHTML, elements, plain
from test_m3 import app_case, submit_payload
from test_m4 import payload
from test_m5 import bbody, cbody
from test_end_to_end_m1_m7 import post_ok, test_registration_to_target_aware_delivery as run_journey


def test_report_contains_every_archived_a_trial_b_retry_and_c_retest_without_mutation(tmp_path):
    client,base,value,app=app_case(tmp_path)
    app.state.instrument_b.seconds=app.state.instrument_c.seconds=0
    for scenario in ['early','poor_resolution','poor_resolution','pass']:
        post_ok(client,base+'/submit',submit_payload(value,scenario))
        value=post_ok(client,base+'/poll',{})
    assert value['sample']['state']=='PREP_PLANNED'
    value=post_ok(client,base+'/restart',{'expected_revision':value['sample']['revision']})
    post_ok(client,base+'/submit',submit_payload(value))
    value=post_ok(client,base+'/poll',{})
    value=post_ok(client,base.replace('/m3','/m4/save'),payload(value,accepted_assumptions=True))
    base=base.replace('/m3','/m5')
    value=post_ok(client,base+'/start',{'expected_revision':value['sample']['revision'],'collector_delay_min':0})
    post_ok(client,base+'/submit-b',bbody(value,'no_collection'))
    value=post_ok(client,base+'/poll',{})
    post_ok(client,base+'/submit-b',bbody(value,reviewed_collection=True))
    value=post_ok(client,base+'/poll',{})
    post_ok(client,base+'/submit-c',cbody(value,'low_signal'))
    value=post_ok(client,base+'/poll',{})
    post_ok(client,base+'/submit-c',cbody(value))
    value=post_ok(client,base+'/poll',{})
    before=client.get(base.replace('/m5','/export')).json()
    response=client.get(base.replace('/m5','/m7/report'));assert response.status_code==200
    html=response.text
    assert response.headers['cache-control']=='no-store'
    trials=analytical_trials(before,before['m3'])
    assert len([t for t in trials if t['id']])==5
    for trial in trials:assert trial['id'] in html
    for run in value['m5']['runs']:assert run['submitted_run_id'] in html
    assert 'A05' in html and 'B02' in html and 'C02' in html
    assert '200' in html and '800' in html # first low-signal result and retest
    assert 'Attempt' in html and 'No accepted collected fractions recorded.' in html
    assert 'Kinetex EVO C18' in html and 'Luna Omega Polar C18' in html
    assert 'Time (min)' in html and 'UV detection: 254 nm' in html
    assert '<pre' not in html
    word=client.get(base.replace('/m5','/m7/report.docx'))
    assert word.status_code==200
    assert word.headers['content-type']=='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    assert word.headers['content-disposition'].endswith('.docx"')
    assert word.headers['cache-control']=='no-store'
    document=Document(BytesIO(word.content));word_text='\n'.join(document.element.body.xpath('.//w:t/text()'))
    for trial in trials:assert trial['id'] in word_text
    for run in value['m5']['runs']:assert run['submitted_run_id'] in word_text
    assert '200' in word_text and '800' in word_text
    for node in elements(ReportHTML(html).root,'td'):assert plain(node) in word_text
    assert client.get(base.replace('/m5','/export')).json()==before
    # Updating today's dictionary must not replace historical mobile phases.
    config=client.get('/api/config').json()
    config['dictionaries']['mobile_phases'][0]['name']='CURRENT-ONLY-PHASE-NAME'
    post_ok(client,'/api/configs',{'expected_active_config_id':config['config_version_id'],
        'published_by':'Report verification','config':config,'change_reason':'Verify saved report settings'})
    assert 'CURRENT-ONLY-PHASE-NAME' not in client.get(base.replace('/m5','/m7/report')).text


def test_completed_report_has_readable_delivery_and_all_actual_results(tmp_path):
    run_journey(tmp_path,True,800,20,700)
    client=TestClient(create_app(Store(tmp_path/'e2e.sqlite3')))
    sid=client.get('/api/samples').json()[0]['id'];base=f'/api/samples/{sid}'
    before=client.get(base+'/export').json()
    html=client.get(base+'/m7/report').text
    for expected in ['Locked preparative method','Pooling record','Drying and delivery record',
                     'E2E-POOL','freeze drying','20 mg','-1.08 mg','21.08',
                     'End-to-end final pooled dry weighing record','700','9.52',
                     'Analytical screening and verification','Preparative runs and collection',
                     'Purity measurements and retests','Print / Save PDF','size:A4']:
        assert expected in html
    for key in ['<pre',"&#x27;locked_method&#x27;",'variance_vs_estimate_mg',"'drying_method':"]:assert key not in html
    document=Document(BytesIO(client.get(base+'/m7/report.docx').content))
    word_text='\n'.join(document.element.body.xpath('.//w:t/text()'))
    for expected in ['E2E-POOL','freeze drying','20 mg','-1.08 mg','21.08','700','9.52',
                     'End-to-end final pooled dry weighing record']:assert expected in word_text
    assert client.get(base+'/export').json()==before


def test_rejected_returned_method_is_not_reported_as_the_submitted_or_accepted_evidence():
    method={'column_id':'SUBMITTED-COLUMN','column':{'name':'Submitted column'},'gradient':[]}
    request={'method':method,'injection_uL':5,'run_kind':'screening'}
    response={'run_id':'WRONG-RETURNED-ID','status':'completed','request':{'method':{'column_id':'WRONG-RETURNED-COLUMN'}},
              'result':{'peak_tables':[{'channel':'UV254','peaks':[{'height_mAU':987654321}]}]}}
    sample={'id':'S','config_id':'CFG','registration':{},'decisions':[
        {'module':'M3','next_action':'CONFIRM_LOAD_A','output':{'request':request}},
        {'module':'M3','next_action':'SUBMIT_MOCK_A','output':{'run_id':'ACTUAL-SUBMISSION'}},
        {'module':'M3','next_action':'ESCALATE','output':{'run':response,'submitted_run_id':'ACTUAL-SUBMISSION',
           'verdict':{'rule':'M3_METHOD_MISMATCH','reason':'Mismatched result','action':'escalate'}}}]}
    workflow={'status':'delivered','qualified':{},'secondary':[],'reviews':[],
              'delivery':{'evidence_note':'</p><script>bad()</script>\nSecond line'}}
    before=deepcopy((sample,workflow))
    html=render_report(sample,workflow,{'rows':[],'consistent':True},[],None,{},'test time')
    assert 'SUBMITTED-COLUMN' in html and 'ACTUAL-SUBMISSION' in html
    assert 'WRONG-RETURNED-COLUMN' not in html and '987654321' not in html
    assert 'Returned measurements are excluded' in html
    assert '<script>' not in html and '&lt;script&gt;' in html and '\nSecond line' in html
    assert before==(sample,workflow)


def test_empty_report_handles_missing_workflow_records_and_legacy_pool_mass():
    sample={'id':'S','registration':{},'decisions':[]}
    workflow={'qualified':{},'secondary':[],'reviews':[],'pool':{'vessel':'LEGACY-VESSEL','mass_mg':2,'tube_ids':[]}}
    html=render_report(sample,workflow,{'rows':[],'consistent':True},[],None,{},'test time')
    assert 'LEGACY-VESSEL' in html and 'estimated at 2 mg' in html
    assert 'No analytical runs recorded' in html and 'No Instrument B runs recorded' in html
    assert 'Final drying, weighing and delivery have not been recorded' in html


def test_missing_historical_request_does_not_reuse_the_current_method():
    current={'method':{'column_id':'CURRENT-ONLY'},'injection_uL':12}
    session={'id':'ARCHIVED','runs':['OLDER','ACTIVE'],'active_run':'ACTIVE',
             'status':'running','pending_request':current}
    rows=analytical_trials({'decisions':[]},session)
    assert rows[0]['request']=={} and rows[0]['status']=='Result not recorded'
    assert rows[1]['request']==current and rows[1]['status']=='running'


def test_word_is_editable_with_native_tables_navigation_and_literal_unicode_evidence():
    html='''<html><head><style>ignored</style></head><body><div>Download controls</div><main>
    <h1>Purification report</h1><nav><a href="#results">Results</a></nav>
    <section id="results"><h2>Results</h2><p>Purity ≥95%; injection 5 µL; 组分复测。</p>
    <p class="evidence">&lt;script&gt;literal note&lt;/script&gt;\nSecond line\x01</p>
    <table><thead><tr><th>Tube</th><th>Purity</th></tr></thead><tbody><tr><td>B-01</td><td>99.5%</td></tr></tbody></table>
    <p><a href="/api/samples/S/m7/report">Source report</a></p></section></main></body></html>'''
    document=Document(BytesIO(render_docx(html,'S','http://localhost:8765/')))
    body=document.element.body
    content='\n'.join(body.xpath('.//w:t/text()'))
    assert 'Purity ≥95%; injection 5 µL; 组分复测。' in content
    assert '<script>literal note</script>' in content and 'Second line' in content
    assert 'Download controls' not in content and 'ignored' not in content
    assert document.paragraphs[0].style.name=='Title'
    assert document.paragraphs[0].runs[0].font.bold is None # native Title styling
    assert len(document.tables)==1 and document.tables[0].cell(1,1).text=='99.5%'
    assert body.xpath('.//w:tblHeader') and body.xpath('.//w:bookmarkStart[@w:name="r_results"]')
    assert body.xpath('.//w:hyperlink[@w:anchor="r_results"]')
    assert not body.xpath('.//w:altChunk') and not body.xpath('.//w:drawing')
    assert any(r.target_ref=='http://localhost:8765/api/samples/S/m7/report' for r in document.part.rels.values())
    footer=document.sections[0].footer._element
    assert footer.xpath('.//w:fldSimple[@w:instr="PAGE"]') and footer.xpath('.//w:fldSimple[@w:instr="NUMPAGES"]')
    assert abs(document.sections[0].page_width.mm-210)<.1
