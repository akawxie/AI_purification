const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
function context(extra={}){const ctx={num:String,esc:v=>String(v).replaceAll('<','&lt;').replaceAll('>','&gt;'),...extra};vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(__dirname,'../m6.js'),'utf8'),ctx);return ctx;}
test('qualified ledger escapes identities and never includes secondary tubes as qualified',()=>{
 const ctx=context();const w={qualified:{a:{tube_id:'<script>',rack:'R1',position:1,recovered_mg:2,purity_pct:99}},secondary:['FAILED']};
 const before=JSON.stringify(w),html=ctx.m6Ledger(w);assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>|FAILED/);assert.equal(JSON.stringify(w),before);
});
test('late evaluation load cannot overwrite a newly selected sample',async()=>{
 let resolve;const ctx=context({sample:{id:'old'},api:()=>new Promise(r=>resolve=r),notice:()=>{throw Error('unexpected notice');},go:()=>{throw Error('unexpected navigation');}});
 const pending=ctx.openM6();ctx.sample={id:'new'};resolve({sample:{id:'old'}});await pending;assert.equal(ctx.sample.id,'new');
});
test('pending workflow has a state-specific next destination without submitting instruments',()=>{
 const ctx=context();
 for(const [status,label] of [['awaiting_b','prepare and submit Instrument B'],['awaiting_c','transfer and purity testing'],['running_b','monitor Instrument B'],['dispatching_c','monitor Instrument C']]){
  const next=ctx.m6PendingNavigation({status:'awaiting_b'},{status});
  assert.equal(next.target,'b');assert.ok(next.label.includes(label));
 }
 const analytical=ctx.m6PendingNavigation({status:'awaiting_a'},{status:'complete'});
 assert.equal(analytical.target,'a');assert.match(analytical.label,/M3/);
 assert.equal(ctx.m6PendingNavigation({status:'ready_to_lock'},{status:'complete'}),null);
});
test('review belongs to M6 and production/delivery resume in M7',()=>{
 const ctx=context();
 const v={sample:{state:'EVALUATING'},m5:{id:'RUN',status:'complete'},workflow:{status:'ready_to_lock',reviews:[{session_id:'RUN'}]}};
 assert.equal(ctx.m6WorkflowStep(v),7);
 assert.equal(ctx.m6WorkflowStep(v,true),8);
 v.workflow.status='produce';v.workflow.locked_method={id:'LOCK'};
 assert.equal(ctx.m6WorkflowStep(v),8);
 assert.equal(ctx.m6WorkflowStep(v,false),7);
 v.workflow.reviews=[];assert.equal(ctx.m6WorkflowStep(v,true),7);
 v.m5.load={run_kind:'production'};
 assert.equal(ctx.m6WorkflowStep(v),8);
 assert.equal(ctx.m6WorkflowStep(v,true),8);
 assert.equal(ctx.m6WorkflowStep(v,false),7);
 v.m5.load.requires_qualification=true;assert.equal(ctx.m6WorkflowStep(v),7);
 v.m5.load.requires_qualification=false;
 v.workflow.status='reduce_load';v.workflow.reviews=[{session_id:'RUN'}];
 assert.equal(ctx.m6WorkflowStep(v),7);
 v.sample.state='PREP_PLANNED';v.m5.status='awaiting_b';v.workflow.status='awaiting_b';
 assert.equal(ctx.m6WorkflowStep(v),8);
 v.workflow.locked_method=null;assert.equal(ctx.m6WorkflowStep(v),7);
 for(const [status,state] of [['pooled','DRYING'],['delivered','COMPLETED']]){
  v.workflow.status=status;v.sample.state=state;assert.equal(ctx.m6WorkflowStep(v),8);
 }
});

test('per-run accounting displays actual B volume and uncapped accepted totals',()=>{
 const ctx=context();
 const accounting={consistent:true,accepted_target_mg:21.5,rows:[
  {session_id:'S1',source_run_id:'<B1>',run_phase:'production',injection_uL:900,injected_total_mass_mg:9,expected_target_mg:6.12,accepted_target_mg:6.12,cumulative_target_mg:6.12},
  {session_id:'S2',source_run_id:'B2',run_phase:'production',injection_uL:209.316357,injected_total_mass_mg:2.09316357,expected_target_mg:1.423351,accepted_target_mg:1.423351,cumulative_target_mg:21.5}]};
 const before=JSON.stringify(accounting);const html=ctx.m6RunMassTable(accounting);
 assert.match(html,/Actual B injection µL/);assert.match(html,/900/);assert.match(html,/209.316357/);
 assert.match(html,/21.5 mg/);assert.match(html,/&lt;B1&gt;/);assert.doesNotMatch(html,/<B1>/);
 assert.match(html,/without capping/);assert.equal(JSON.stringify(accounting),before);
 accounting.consistent=false;assert.match(ctx.m6RunMassTable(accounting),/Mass-accounting mismatch/);
});

test('formal review offers an explicit M6 to M7 handoff before locking',()=>{
 const nodes={};let requested=null;
 const ctx=context({step:7,sample:{id:'S',state:'EVALUATING',registration:{deliver_mg:20}},
  $:id=>nodes[id]??={innerHTML:'',addEventListener:(event,fn)=>nodes[id][event]=fn},
  openM5:()=>{},openM3:()=>{},methodSummary:()=>''});
 ctx.openM6=value=>{requested=value;};
 ctx.fixture={workflow:{status:'ready_to_lock',qualified_mass_mg:6.12,qualified:{},secondary:[],
  reviews:[{session_id:'FORMAL'}],rounds:0,rules:{max_rounds:2}},m5:{id:'FORMAL',status:'complete'},remaining_crude_mg:91};
 vm.runInContext('m6Data=fixture;renderM6()',ctx);
 assert.match(nodes['#m6-panel'].innerHTML,/M06 \/ EVALUATION/);
 assert.match(nodes['#m6-panel'].innerHTML,/Continue to M7 · production &amp; delivery/);
 assert.doesNotMatch(nodes['#m6-panel'].innerHTML,/id="m7-lock"/);
 assert.equal(requested,null);nodes['#m6-to-m7'].click();assert.equal(requested,true);
 ctx.step=8;vm.runInContext('renderM6()',ctx);
 assert.match(nodes['#m6-panel'].innerHTML,/M07 \/ PRODUCTION/);
 assert.match(nodes['#m6-panel'].innerHTML,/id="m7-lock"/);
});
test('awaiting B renders a primary next-step button that opens M5 only',()=>{
 const nodes={};let opened=0;
 const ctx=context({step:7,sample:{id:'S',state:'PREP_PLANNED',registration:{deliver_mg:20}},
  $:id=>nodes[id]??=( {innerHTML:'',addEventListener:()=>{}} ),
  openM5:()=>opened++,openM3:()=>{throw Error('Wrong destination');},methodSummary:()=>''});
 ctx.fixture={sample:ctx.sample,workflow:{status:'awaiting_b',qualified_mass_mg:.68,
  qualified:{},secondary:[],reviews:[],rounds:0,rules:{max_rounds:2}},
  m5:{id:'NEXT',status:'awaiting_b'},remaining_crude_mg:99};
 vm.runInContext('m6Data=fixture;renderM6()',ctx);
 const html=nodes['#m6-panel'].innerHTML;
 assert.match(html,/id="m6-next" class="primary"/);
 assert.match(html,/Continue to M5 · prepare and submit Instrument B/);
 assert.match(html,/no injection has been submitted/);
 assert.equal(opened,0);nodes['#m6-next'].onclick();assert.equal(opened,1);
});

test('completed delivery offers report, evidence, new sample and saved samples without another run',()=>{
 const nodes={};let created=0,historyOpened=0;
 const node=id=>nodes[id]??={innerHTML:'',addEventListener:(event,fn)=>nodes[id][event]=fn};
 node('#new-button').click=()=>created++;node('#history-button').click=()=>historyOpened++;
 const ctx=context({step:8,sample:{id:'S-completed',state:'COMPLETED',registration:{deliver_mg:20}},
  $:node,openM5:()=>{},openM3:()=>{},methodSummary:()=>''});
 ctx.fixture={workflow:{status:'delivered',delivery:{dry_mass_mg:20.1,salt_form:'Free form'},
  qualified_mass_mg:20,qualified:{},secondary:[],reviews:[],rounds:0,rules:{max_rounds:2}},
  m5:{id:'LAST',status:'complete'},remaining_crude_mg:70};
 vm.runInContext('m6Data=fixture;renderM6()',ctx);
 const html=nodes['#m6-panel'].innerHTML;
 assert.match(html,/Workflow complete · next steps/);
 assert.match(html,/No further instrument runs are required/);
 assert.ok(html.indexOf('id="m7-final-word"')<html.indexOf('class="metrics"'));
 assert.match(html,/id="m7-final-word" class="primary" href="\/api\/samples\/S-completed\/m7\/report.docx" download/);
 assert.match(html,/id="m7-final-report" class="secondary" href="\/api\/samples\/S-completed\/m7\/report"/);
 assert.match(html,/href="\/api\/samples\/S-completed\/export" download="S-completed-evidence.json"/);
 assert.doesNotMatch(html,/id="m6-advance"|id="m6-next"|Submit.*Instrument B/);
 assert.equal(created,0);assert.equal(historyOpened,0);
 nodes['#m7-new-sample'].click();assert.equal(created,1);
 nodes['#m7-saved-samples'].click();assert.equal(historyOpened,1);
});
