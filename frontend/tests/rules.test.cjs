const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const ctx={};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root,'rules.js'),'utf8')+';this.applyRuleEdits=applyRuleEdits;',ctx);
const config=()=>JSON.parse(fs.readFileSync(path.join(root,'..','config','m1.json'),'utf8'));
const plain=v=>JSON.parse(JSON.stringify(v));

const catalog=[
  {key:'logd_range',label:'logD limits',sop:'SOP 3.2',kind:'range',default:[0,5],status:'to_tune'},
  {key:'strongest_base_pka',label:'Basic cutoff',sop:'SOP 3.1',kind:'number',default:6,status:'to_tune'},
  {key:'tpsa',label:'TPSA limit',sop:'SOP 3.2',kind:'number',default:140,min:0,status:'to_tune'},
  {key:'screen_rt_min',label:'Screening retention time',sop:'SOP 4.2',kind:'range',default:[0.8,1.8],min:0,status:'to_tune'},
  {key:'screen_attempts',label:'Screening attempts',sop:'SOP 4.5',kind:'integer',default:3,min:1,max:6,status:'original'},
  {key:'recovery_fraction',label:'Recovery',sop:'SOP 5.7',kind:'number',default:0.8,min:0,max:1,positive:true,scale:100,status:'to_tune'},
];
const apply=edits=>ctx.applyRuleEdits(config(),edits,catalog);

test('no edits leave the stored configuration unchanged',()=>{
  assert.deepEqual(plain(apply({})),config());
});

test('form edits land in the stored JSON shape',()=>{
  const out=plain(apply({
    thresholds:{logd_range:{value:['-0.5','4.5'],status:'proposed'},strongest_base_pka:{value:'7'},screen_rt_min:{value:['0.5','1.8']},recovery_fraction:{value:'75'}},
    lines:{L3:'M02'},first_column:'C05',start_with_candidate:true,
    candidates:{'CC-ACID':{columns:' c03 , C04 ',status:'proposed'}},
    screening:{flow_mL_min:'1.2',column_temp_C:'35',uv_nm:'214, 254',scan_mz:['150','1200'],gradient:[{t_min:'0',B_pct:'5'},{t_min:'3',B_pct:'95'}]},
    sanity:[{min_pka:'5',max_pka:'13'}]}));
  const d=out.dictionaries,r=d.rules.m2;
  assert.deepEqual(d.thresholds.logd_range,{value:[-0.5,4.5],status:'proposed',source:'SOP 3.2'});
  assert.equal(d.thresholds.strongest_base_pka.value,7);
  assert.deepEqual(d.thresholds.screen_rt_min.value,[0.5,1.8]);
  assert.equal(d.thresholds.recovery_fraction.value,0.75);
  assert.equal(r.line_rules.find(x=>x.id==='L3').line,'M02');
  assert.equal(r.first_column,'C05');assert.equal(r.start_with_candidate,true);
  assert.deepEqual(r.candidate_rules.find(x=>x.id==='CC-ACID').columns,['C03','C04']);
  assert.deepEqual(d.methods.screening.gradient,[{t_min:0,B_pct:5},{t_min:3,B_pct:95}]);
  assert.deepEqual(d.methods.screening.detection.uv_nm,[214,254]);
  assert.deepEqual(d.methods.screening.detection.ms.scan_mz,[150,1200]);
  assert.equal(d.methods.screening.detection.ms.polarity,'pos_neg');
  assert.equal(d.property_engine.sanity_checks[0].min_pka,5);
});

test('a rule missing from an older version is only written once it is changed',()=>{
  const old=config();delete old.dictionaries.thresholds.screen_rt_min;
  const same=plain(ctx.applyRuleEdits(old,{thresholds:{screen_rt_min:{value:['0.8','1.8'],status:'to_tune'}}},catalog));
  assert.equal('screen_rt_min' in same.dictionaries.thresholds,false);
  const edited=plain(ctx.applyRuleEdits(old,{thresholds:{screen_rt_min:{value:['0.5','1.8'],status:'to_tune'}}},catalog));
  assert.deepEqual(edited.dictionaries.thresholds.screen_rt_min,{value:[0.5,1.8],status:'to_tune',source:'SOP 4.2'});
});

test('invalid edits are refused in plain language',()=>{
  const bad=(edits,pattern)=>assert.throws(()=>apply(edits),pattern);
  bad({thresholds:{tpsa:{value:''}}},/TPSA limit \(SOP 3\.2\): enter a number/);
  bad({thresholds:{logd_range:{value:['5','5']}}},/lower limit must be below the upper limit/);
  bad({thresholds:{screen_attempts:{value:'2.5'}}},/whole number/);
  bad({thresholds:{recovery_fraction:{value:'120'}}},/at most 100/);
  bad({candidates:{'CA-ACID':{columns:'C99'}}},/C99 is not in the method dictionary/);
  bad({candidates:{'CA-ACID':{columns:'C02, C02'}}},/listed twice/);
  bad({candidates:{'CA-ACID':{columns:' '}}},/at least one column/);
  const screening={flow_mL_min:'1.5',column_temp_C:'40',uv_nm:'220',scan_mz:['100','1000'],gradient:[{t_min:'0',B_pct:'5'},{t_min:'0',B_pct:'95'}]};
  bad({screening},/time must be later/);
  bad({screening:{...screening,gradient:[{t_min:'0',B_pct:'5'},{t_min:'2',B_pct:'120'}]}},/between 0 and 100/);
});
