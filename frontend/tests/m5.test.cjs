const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
function context(extra={}){
  const c={num:v=>v==null?'—':Number(v).toFixed(2),...extra};vm.createContext(c);
  const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
  vm.runInContext(app.slice(app.indexOf('const esc ='),app.indexOf('const form ='))+
    fs.readFileSync(path.join(__dirname,'../trial-history.js'),'utf8')+
    fs.readFileSync(path.join(__dirname,'../m5.js'),'utf8'),c);return c;
}
function session(){
  const method={column_id:'C01',column:{name:'C18'},mobile_phase_id:'M01',gradient:[]};
  return {id:'S1',status:'awaiting_b',runs:[],load:{run_kind:'prep_first',load_mg:5},
    plan:{method,calc_trace:{registration:{conc_mg_mL:10}}},purity_method:method,pending_items:[]};
}
test('locked production returns to M7 review while qualification belongs to M6',()=>{
 const c=context();const data={sample:{decisions:[{module:'M7',output:{locked_method:{id:'L'}}}]},m5:{load:{run_kind:'production'}}};
 assert.equal(c.m5ReviewModule(data),'M7');
 data.m5.load.requires_qualification=true;assert.equal(c.m5ReviewModule(data),'M6');
 data.m5.load.requires_qualification=false;data.sample.decisions.push({module:'M6',output:{locked_method:null}});
 assert.equal(c.m5ReviewModule(data),'M6');
});
test('M5 history keeps completed, unrun, archived and submitted identities without mutations',()=>{
  const c=context();const s=session();const old=session();old.id='OLD';
  s.runs.push({submitted_run_id:'B1',request:{instrument:'B',method:s.plan.method,scenario:'pass',payload:{run_kind:'prep_first',injection_mL:.5}},response:{run_id:'WRONG',result:{fractions:[{}]}},accepted:false,decision:{error_code:'M5_METHOD_MISMATCH',reason:'Mismatch'}});
  const data={m5:s,history:[old,s]},before=JSON.stringify(data);
  const rows=c.m5TrialRows(data);assert.equal(rows.length,3);
  assert.match(rows[0].session_label,/archived/);assert.equal(rows[0].result_summary,'Not run');
  assert.equal(rows[1].run_id,'B1');assert.match(rows[1].result_summary,/rejected/);
  assert.equal(rows[2].outcome,'Recommended · not run');assert.equal(JSON.stringify(data),before);
  rows[1].reason='<script>alert(1)</script>';
  assert.doesNotMatch(c.renderTrialHistory(rows),/<script>/);
});
test('M5 batch history does not substitute purity results for pending runs',()=>{
  const c=context(),s=session();s.status='running_c';s.active_run='C1';
  s.pending_request={instrument:'C',method:s.purity_method,payload:{items:[{injection_uL:10}]}};
  const rows=c.m5TrialRows({m5:s,history:[s]});assert.equal(rows.length,1);
  assert.equal(rows[0].run_id,'C1');assert.equal(rows[0].injection_uL,10);
  assert.equal(rows[0].result_summary,'Awaiting instrument result');
});
test('late polling response cannot overwrite a different sample or restart polling',async()=>{
  let callback,resolve,calls=[];const timer=[];
  const c=context({step:6,sample:{id:'ONE'},setTimeout:fn=>{callback=fn;timer.push(fn);return 1;},clearTimeout:()=>{},
    api:async(path)=>{calls.push(path);return new Promise(r=>resolve=r);}});
  vm.runInContext("m5Data={m5:{status:'running_b'}};scheduleM5Polling();",c);
  const running=callback();c.sample={id:'TWO'};vm.runInContext('stopM5Polling()',c);
  resolve({sample:{id:'ONE'},m5:{status:'complete'}});await running;
  assert.equal(c.sample.id,'TWO');assert.equal(timer.length,1);assert.deepEqual(calls,['/samples/ONE/m5/poll']);
});
