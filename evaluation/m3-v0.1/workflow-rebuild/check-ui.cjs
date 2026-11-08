const fs=require('fs'), assert=require('assert'), vm=require('vm');
const source=fs.readFileSync('frontend/app.js','utf8');
const helpers=source.slice(source.indexOf('function m3PeakTable(s){'),source.indexOf('\nfunction renderM3(){'));
const summary=source.slice(source.indexOf('function methodSummary('),source.indexOf('let dictionaryDraft=null;'));
const ctx={esc:x=>String(x??''),num:(x,n=2)=>x==null?'—':Number(x).toFixed(n),sample:null,methodDictionary:null,m3View:'result'};
vm.createContext(ctx);vm.runInContext(helpers+summary,ctx);
const cases=JSON.parse(fs.readFileSync('evaluation/m3-v0.1/fixtures.json','utf8'));
const f=cases.find(x=>x.case==='pass');
const session={last_run:{request:structuredClone(f.request),result:f.result,run_id:'OLD'},rules:{rt:[.8,1.8],tailing:[.5,2],height:[500,2000],rs:1.5},last_decision:f.verdict,status:'ready_m4',method:structuredClone(f.request.method),context:{tried:[{}],run_kind:'screening',injection_uL:5}};
function render(){const html=ctx.m3StageSummary(session);assert.equal((html.match(/class="method-summary"/g)||[]).length,1);return html;}
let html=render();assert(html.includes('Method used for this result'));assert(html.includes('UV254'));assert(!html.includes('id="m3-next"'));
session.status='awaiting_load';session.method.column_id='C02';session.method.column.name='Luna Omega Polar C18';session.last_decision=cases.find(x=>x.case==='early').verdict;
html=render();assert(html.includes('C01 / M01 →'));assert(html.includes('id="m3-next"'));assert(html.includes('has not been run yet'));
ctx.m3View='setup';html=render();assert(html.includes('Recommended method'));assert(html.includes('C02'));assert(!html.includes('C01'));assert(!html.includes('Simulated Instrument A peak table'));assert(html.includes('m3-previous-result'));
session.status='running';session.pending_request={method:session.method,run_kind:'screening',injection_uL:5};session.active_run='NEW';
html=render();assert(html.includes('Method sent to Instrument A'));assert(!html.includes('C01'));assert(!html.includes('UV254'));assert(html.includes('automatically'));
assert(!source.includes('id="m3-poll"'));assert(!source.includes('Check instrument status & evaluate result'));
console.log('PASS: single method card across pass, failure, next preparation and waiting; no stale result in new run; no manual polling control.');
// Verify automatic polling against asynchronous replies without real timers/network.
const poll=source.slice(source.indexOf('function stopM3Polling(){'),source.indexOf('\nasync function m3Action('));
async function pollingCase(){
 const timers=new Map();let id=0,calls=0;const message={};
 const c={window:{scrollTo:()=>{}},m3PollTimer:null,m3PollEpoch:0,m3PollFailures:0,m3ActionBusy:false,step:4,sample:{id:'S'},m3State:{id:'SESSION',status:'running'},methodDictionary:null,m3View:'result',
  clearTimeout:i=>timers.delete(i),setTimeout:(fn,ms)=>{timers.set(++id,{fn,ms});return id;},$:()=>message,renderM3:()=>{},refresh:()=>{},
  api:async()=>{calls++;return {sample:{id:'S'},m3:{id:'SESSION',status:calls===1?'running':'ready_m4'}};}};
 vm.createContext(c);vm.runInContext(poll,c);
 const tick=async()=>{const [i,t]=timers.entries().next().value;timers.delete(i);await t.fn();};
 c.scheduleM3Polling();await tick();assert.equal(calls,1);assert.equal(timers.size,1);await tick();assert.equal(c.m3State.status,'ready_m4');assert.equal(timers.size,0);
 c.m3State.status='running';c.scheduleM3Polling();c.step=3;await tick();assert.equal(calls,2);assert.equal(timers.size,0);
 c.step=4;c.api=async()=>{throw Error('offline');};c.scheduleM3Polling();await tick();assert.equal(c.m3PollFailures,1);assert(message.textContent.includes('no new run'));assert.equal(timers.values().next().value.ms,2000);
 c.stopM3Polling();assert.equal(timers.size,0);
 let resolve;c.api=()=>new Promise(r=>resolve=r);c.scheduleM3Polling();const pending=tick();c.stopM3Polling();c.sample={id:'OTHER'};resolve({sample:{id:'S'},m3:{status:'ready_m4'}});await pending;assert.equal(c.sample.id,'OTHER');assert.equal(timers.size,0);
 console.log('PASS: auto-poll completes and stops; navigation cancels; transient failures retry without resubmission; stale responses ignored.');
}
pollingCase().catch(e=>{console.error(e);process.exitCode=1;});
