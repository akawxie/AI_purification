const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const app=fs.readFileSync(path.join(root,'app.js'),'utf8');
const ctx={num:(v)=>v==null?'—':Number(v).toFixed(2)};
vm.createContext(ctx);
vm.runInContext(app.slice(app.indexOf('const esc ='),app.indexOf('const form ='))+
  fs.readFileSync(path.join(root,'trial-history.js'),'utf8')+
  app.slice(app.indexOf('function m3PeakTable('),app.indexOf('function renderM3(')),ctx);
ctx.methodSummary=(method,title)=>`${title}: ${method.column_id}`;
function fixture(){
  const request={method:{column_id:'C01',column:{name:'Original'},mobile_phase_id:'M01',gradient:[]},injection_uL:5,run_kind:'screening'};
  const run={run_id:'R1',request:structuredClone(request),status:'completed',result:{target_peak:{channel:'UV254',peak_no:1},peak_tables:[{channel:'UV254',peaks:[{peak_no:1,rt_min:1.2,height_mAU:800}]}]}};
  const verdict={action:'ready_m4',rule:'SCREEN_PASS',reason:'Passed'};
  const record={decisions:[{module:'M3',next_action:'CONFIRM_LOAD_A',output:{request}},
    {module:'M3',next_action:'SUBMIT_MOCK_A',output:{run_id:'R1'}},
    {module:'M3',output:{run,verdict}}]};
  const session={id:'S1',status:'ready_m4',runs:['R1'],active_run:'R1',pending_request:request,last_run:run,last_decision:verdict};
  return {record,session,run,verdict,request};
}
test('rejected response retains submitted identity, even after restart and without returned request',()=>{
  for(const modern of [false,true]){
    const {record,session,run,verdict}=fixture();
    run.run_id='UNRELATED';delete run.request;
    run.result={peak_tables:[null]}; // Rejected data must never be parsed as accepted peaks.
    Object.assign(verdict,{action:'escalate',rule:'M3_METHOD_MISMATCH',reason:'Mismatch'});
    session.status='escalated';
    if(modern)record.decisions.at(-1).output.submitted_run_id='R1';
    const restarted={id:'S2',status:'awaiting_load',runs:[],method:session.pending_request.method,context:{run_kind:'screening',injection_uL:5},previous_sessions:[session]};
    const before=JSON.stringify({record,restarted});
    const rows=ctx.m3TrialRows(record,restarted,null);
    assert.equal(rows.length,2);
    assert.equal(rows[0].run_id,'R1');assert.equal(rows[0].method.column_id,'C01');
    assert.match(rows[0].result_summary,/not accepted/);
    assert.match(rows[0].session_label,/archived/);
    assert.equal(rows[1].result_summary,'Not run');
    assert.equal(JSON.stringify({record,restarted}),before);
    const html=ctx.m3StageSummary(session);
    assert.match(html,/execution unverified/);assert.match(html,/Submitted run R1 · returned run UNRELATED/);
    assert.doesNotMatch(html,/MS-confirmed target|Method used for this result/);
  }
});
test('failed and cancelled trials have explicit outcomes without fabricated peaks',()=>{
  for(const status of ['failed','cancelled']){
    const {record,session,run,verdict}=fixture();
    run.status=status;run.result=null;
    Object.assign(verdict,{action:'escalate',rule:'I-001',reason:'Instrument stopped'});
    const [row]=ctx.m3TrialRows(record,session,null);
    assert.match(row.result_summary,new RegExp(status));
    assert.doesNotMatch(row.result_summary,/RT|target not found/);
    assert.equal(row.outcome,'Manual review required');
  }
});
test('focused trials preserve distinct gradients and results on the same column',()=>{
  const {record,session,request}=fixture();
  const next=structuredClone(request);next.run_kind='focused_verify';next.method.gradient=[{t_min:0,B_pct:30},{t_min:10,B_pct:50}];
  record.decisions.push({module:'M3',next_action:'CONFIRM_LOAD_A',output:{request:next}},
    {module:'M3',next_action:'SUBMIT_MOCK_A',output:{run_id:'R2'}});
  session.runs.push('R2');session.active_run='R2';session.pending_request=next;session.status='running';
  const rows=ctx.m3TrialRows(record,session,null);
  assert.equal(rows.length,2);assert.match(rows[0].result_summary,/RT 1.20/);
  assert.equal(rows[1].result_summary,'Awaiting instrument result');
  assert.notDeepEqual(rows[0].method.gradient,rows[1].method.gradient);
  next.method.column.name='<script>alert(1)</script>';
  assert.doesNotMatch(ctx.renderTrialHistory(rows),/<script>/);
});
test('dispatch recovery shows a pending submission with no measurements',()=>{
  const {request}=fixture();
  const rows=ctx.m3TrialRows({decisions:[]},{id:'S',status:'dispatching',pending_request:request,runs:[]},null);
  assert.equal(rows.length,1);assert.equal(rows[0].result_summary,'Submission pending');
  assert.equal(rows[0].run_id,undefined);
});

test('history displays each saved wavelength including legacy multiple channels and missing metadata',()=>{
  const {record,session,request}=fixture();
  request.method.detection={uv_nm:[254,220]};
  const next=structuredClone(request);next.method.detection={uv_nm:[230]};
  const current={id:'S2',status:'awaiting_load',runs:[],method:next.method,context:{run_kind:'screening',injection_uL:5},previous_sessions:[session]};
  const before=JSON.stringify({record,current});
  const rows=ctx.m3TrialRows(record,current,null);
  const html=ctx.renderTrialHistory(rows);
  assert.match(html,/UV wavelength: 254 nm, 220 nm/);
  assert.match(html,/UV wavelength: 230 nm/);
  assert.equal(JSON.stringify({record,current}),before);
  delete rows[0].method.detection;
  const missing=ctx.renderTrialHistory([rows[0]]);
  assert.match(missing,/UV wavelength: Not recorded/);
  assert.doesNotMatch(missing,/UV wavelength: 254/);
});
