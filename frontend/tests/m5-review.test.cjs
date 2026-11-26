const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ctx={num:v=>String(v),esc:v=>String(v),sample:{id:'sample'}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,'../m5.js'),'utf8'),ctx);

test('fraction criteria display the saved session rules, including edited thresholds',()=>{
  const html=ctx.m5FractionTable({target_purity_pct:97,rules:{tailing:[0.7,1.9],height_min_exclusive:400,height_max:1800},fractions:{}});
  assert.match(html,/97%/);
  assert.match(html,/0.7–1.9/);
  assert.match(html,/>400 to ≤1800/);
  assert.doesNotMatch(html,/0.8–1.8|>300/);
});

test('review summary counts current verdicts rather than earlier attempts',()=>{
  const fractions={a:{verdict:{status:'pass'},attempts:[{verdict:{status:'retest'}}]},b:{verdict:{status:'pass'}},c:{verdict:{status:'indeterminate'}},d:{verdict:{status:'pending'}}};
  const before=JSON.stringify(fractions),html=ctx.m5ResultSummary({fractions});
  assert.match(html,/Passing<\/small><strong>2/);
  assert.match(html,/Needs review<\/small><strong>1/);
  assert.match(html,/Retest required<\/small><strong>0/);
  assert.match(html,/Awaiting results<\/small><strong>1/);
  assert.equal(JSON.stringify(fractions),before);
});

test('unsubmitted production volume is editable with authoritative limits and full precision',()=>{
  const nodes={};
  const node=id=>nodes[id]??=( {textContent:'',innerHTML:'',insertAdjacentHTML:(_,html)=>nodes[id].inserted=html,handlers:{},addEventListener:(event,fn)=>nodes[id].handlers[event]=fn} );
  const c={num:v=>String(v),esc:v=>String(v),step:6,sample:{id:'sample',state:'PREP_PLANNED'},
    $:node,methodSummary:()=>'',renderTrialHistory:()=>''};
  vm.createContext(c);vm.runInContext(fs.readFileSync(path.join(__dirname,'../m5.js'),'utf8'),c);
  const load=.64/.68,volume=load/10*1000;
  c.fixture={id:'M5',status:'awaiting_b',runs:[],fractions:{},reserved_crude_mg:0,
    load:{run_kind:'production',load_mg:load},plan:{load_mg:100,load_policy:{max_injection_uL:750},
      calc_trace:{registration:{conc_mg_mL:10}},method:{}},pending_items:[]};
  vm.runInContext('m5Data={m5:fixture,history:[{...fixture,runs:[{request:{instrument:"B"}}]}]};m5Data.history[0].status="complete";m5Data.history[0].runs[0]={request:{instrument:"B",method:{},payload:{run_kind:"qualification_production",injection_mL:.1,load_mg:1}},response:{result:{fractions:[]}},accepted:true,decision:{}};renderM5()',c);
  c.limits={editable:true,max_load_mg:7.5,max_injection_uL:750,qualification_load_mg:8,remaining_target_mg:.64,estimated_yield_fraction:.68};
  vm.runInContext('m5Data.b_load_edit=limits;renderM5()',c);
  const html=nodes['#m5-b-form'].inserted;
  assert.ok(html.includes(`value="${volume}"`));
  assert.ok(html.includes('max="750"'));
  assert.match(html,/remaining delivery target reduces the recommendation only/);
  assert.doesNotMatch(html,/readonly/);
  assert.match(html,/Editable before this B injection is submitted/);
  assert.match(html,/manual change applies only to this injection/);
  assert.ok(!html.includes(`value="${volume.toFixed(3)}"`));
  const injection=nodes['#m5-injection'];injection.value='700';
  injection.setCustomValidity=message=>injection.error=message;
  nodes['#m5-volume'].value='1';injection.handlers.input();
  assert.equal(injection.max,750);assert.equal(injection.error,'');
  assert.equal(nodes['#m5-adjustment-reason'].required,true);
  assert.match(nodes['#m5-adjusted-load'].textContent,/counted in full/);
  nodes['#m5-volume'].value='.6';nodes['#m5-volume'].handlers.input();
  assert.equal(injection.max,600);assert.match(injection.error,/600/);
  nodes['#m5-volume'].value='1';nodes['#m5-volume'].handlers.input();
  assert.equal(injection.error,'');
  injection.value='751';injection.handlers.input();assert.match(injection.error,/750/);
  vm.runInContext("m5Data.load_replan_mode='production';renderM5()",c);
  const replan=nodes['#m5-b-form'].inserted;
  assert.match(replan,/Maximum injection volume for this plan/);
  assert.match(replan,/value="750"/);
  assert.match(replan,/Use latest published dictionary/);
  assert.match(replan,/id="m5-plan-reason"/);
  assert.match(replan,/never submits an injection/);
  vm.runInContext('m5Data.load_replan_mode=null;m5Data.b_load_edit.editable=false;renderM5()',c);
  assert.match(nodes['#m5-b-form'].inserted,/readonly/);
  assert.match(nodes['#m5-b-form'].inserted,/Collection retries retain the submitted load/);
});
