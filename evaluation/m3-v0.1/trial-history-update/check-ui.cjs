const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('frontend/app.js','utf8');
const ctx={num:(x,n=2)=>x==null?'—':Number(x).toFixed(n)};vm.createContext(ctx);
vm.runInContext(source.slice(source.indexOf('const esc ='),source.indexOf('const form ='))+fs.readFileSync('frontend/trial-history.js','utf8'),ctx);
const cases=JSON.parse(fs.readFileSync('evaluation/m3-v0.1/fixtures.json'));
const pass=cases.find(c=>c.case==='pass'),early=cases.find(c=>c.case==='early');
const first=structuredClone(early.request),second=structuredClone(pass.request);second.method.column_id='C02';second.method.column.name='Luna Omega Polar C18';
const record={decisions:[]};
const s={id:'S1',status:'awaiting_load',method:first.method,context:{run_kind:'screening',injection_uL:5},runs:[]};
const rows=()=>ctx.m3TrialRows(record,s,null);
assert.equal(rows().length,1);assert.equal(rows()[0].result_summary,'Not run');
function complete(rid,req,result,verdict){record.decisions.push({module:'M3',next_action:'CONFIRM_LOAD_A',output:{request:structuredClone(req)}},{module:'M3',next_action:'SUBMIT_MOCK_A',output:{run_id:rid}},{module:'M3',output:{run:{run_id:rid,request:structuredClone(req),result,status:'completed'},verdict}});}
s.status='running';s.runs=['R1'];s.active_run='R1';s.pending_request=first;
assert.equal(rows().length,1);assert.equal(rows()[0].result_summary,'Awaiting instrument result');
complete('R1',first,early.result,early.verdict);s.status='awaiting_load';s.method=second.method;
assert.equal(rows().length,2);assert(rows()[0].result_summary.includes('0.50'));assert.equal(rows()[0].method.column_id,'C01');assert.equal(rows()[1].method.column_id,'C02');assert.equal(rows()[1].result_summary,'Not run');
s.status='running';s.runs.push('R2');s.active_run='R2';s.pending_request=second;
assert.equal(rows().length,2);assert.equal(rows()[1].result_summary,'Awaiting instrument result');
complete('R2',second,pass.result,pass.verdict);s.status='ready_m4';
assert.equal(rows().length,2);assert(rows()[1].result_summary.includes('1.20'));assert.equal(rows()[1].outcome,'Passed · M4 handoff ready');
const html=ctx.renderTrialHistory(rows(),'M3 trial history');assert(html.includes('C01')&&html.includes('C02'));assert(!html.includes('class="method-summary"'));assert(html.includes('RT 0.50')&&html.includes('tailing 1.10')&&html.includes('Rs 2.00'));
const restart={...structuredClone(s),id:'S2',status:'awaiting_load',method:first.method,runs:[],previous_sessions:[structuredClone(s)]};
let history=ctx.m3TrialRows(record,restart,null);assert.equal(history.length,3);assert(history[0].session_label.includes('archived'));assert.equal(history[2].result_summary,'Not run');
restart.previous_sessions.push({...structuredClone(restart),previous_sessions:[],id:'UNRUN'});assert.equal(ctx.m3TrialRows(record,restart,null).length,4);
// Mismatch does not overwrite the original recommendation with the returned method.
record.decisions.at(-1).output.run.request.method.column_id='WRONG';record.decisions.at(-1).output.verdict={action:'escalate',rule:'M3_METHOD_MISMATCH',reason:'Mismatch'};
history=rows();assert.equal(history[1].method.column_id,'C02');assert(history[1].result_summary.includes('not accepted'));
history[0].method.column.name='<script>alert(1)</script>';assert(!ctx.renderTrialHistory(history).includes('<script>'));
console.log('PASS: pending / unrun / two completed methods, peak summaries, restart archives, mismatch provenance, HTML escaping; no duplicate full method cards.');
// Run the actual action-bar logic and registered click handler against UI stubs.
const elements=new Map();let entered=0;
const ui={$:selector=>{if(!elements.has(selector))elements.set(selector,{hidden:false,disabled:false,classList:{toggle(){}},addEventListener:(event,fn)=>elements.get(selector).handler=fn});return elements.get(selector);},document:{querySelectorAll:()=>[]},step:3,busy:false,dirty:false,sample:{id:'S',condition:{column_id:'C01'},state:'SCREENING'},m3State:null,m2Preview:{status:'ready'},esc:x=>String(x),canEnterM2:()=>true,m2Locked:()=>Boolean(ui.sample.condition)||ui.sample.state==='ESCALATED',openM3:()=>entered++,window:{location:{href:''}}};
vm.createContext(ui);vm.runInContext(source.slice(source.indexOf('function refreshActions()'),source.indexOf('\nfunction refresh()')),ui);
vm.runInContext(source.slice(source.indexOf("$('#primary-button').addEventListener"),source.indexOf("$('#history-button').addEventListener")),ui);
ui.refreshActions();assert.equal(ui.$('#primary-button').innerHTML,'Continue to M3 →');assert.equal(ui.$('#primary-button').disabled,false);ui.$('#primary-button').handler();assert.equal(entered,1);assert.equal(ui.window.location.href,'');
ui.sample.condition=null;ui.sample.state='ESCALATED';ui.refreshActions();assert(ui.$('#primary-button').disabled);ui.$('#primary-button').handler();assert.equal(entered,1);
ui.sample.state='PROPERTIES_REVIEWED';ui.refreshActions();assert.equal(ui.$('#primary-button').innerHTML,'Save first-condition decision →');
console.log('PASS: M2 saved condition navigates to M3; no-condition escalation stays blocked; unsaved condition still requires saving.');
