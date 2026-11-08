const fs=require('fs');const assert=require('assert');
const source=fs.readFileSync('frontend/app.js','utf8');
const body=source.slice(source.indexOf('function m3PeakTable(s){'),source.indexOf('\nfunction renderM3(){'));
const render=new Function('esc','num',body+source.slice(source.indexOf('function methodSummary('),source.indexOf('let dictionaryDraft=null;'))+';const sample=null,methodDictionary=null;return m3PeakTable;')(x=>String(x??'').replaceAll('<','&lt;'),(x,n=2)=>x==null?'—':Number(x).toFixed(n));
const cases=JSON.parse(fs.readFileSync('evaluation/m3-v0.1/fixtures.json','utf8'));
for(const scenario of ['pass','early']){
 const f=cases.find(x=>x.case===scenario);
 const html=render({last_run:{request:f.request,result:f.result,run_id:'TEST'},rules:{rt:[.8,1.8],tailing:[.5,2],height:[500,2000],rs:1.5},last_decision:f.verdict,status:scenario==='pass'?'ready_m4':'awaiting_load'});
 assert(html.includes('UV254')&&html.includes('UV220')&&html.includes('MS-confirmed target'));
 assert(html.includes(scenario==='pass'?'1.20':'0.50'));
 assert.equal(html.includes('does not qualify for M4'),scenario==='early');
}
assert(source.includes('id="a-scenario"'));
assert(!source.includes('id="m3-dialog"'));
assert(source.includes("m3State?.status!=='ready_m4'"));
console.log('PASS: result tables and rule messages; scenario selector and M4 gate present');

const helpers=new Function('esc','num',body+source.slice(source.indexOf('function methodSummary('),source.indexOf('let dictionaryDraft=null;'))+';const sample=null,methodDictionary=null;return {m3PeakTable,m3NextMethod};')(x=>String(x??''),(x,n=2)=>x==null?'—':Number(x).toFixed(n));
const f=cases.find(x=>x.case==='pass');
const session={last_run:{request:f.request,result:f.result,run_id:'TEST'},rules:{rt:[.8,1.8],tailing:[.5,2],height:[500,2000],rs:1.5},last_decision:f.verdict,status:'ready_m4',method:structuredClone(f.request.method),context:{tried:[{}],run_kind:'screening',injection_uL:5}};
assert.equal(helpers.m3NextMethod(session),'');
assert.equal((helpers.m3PeakTable(session).match(/class="method-summary"/g)||[]).length,1);
session.status='awaiting_load';session.context.run_kind='reinject';session.context.injection_uL=10;
assert(helpers.m3NextMethod(session).includes('Same column and mobile phase'));
assert(!helpers.m3NextMethod(session).includes('class="method-summary"'));
session.method.column_id='C02';
assert(helpers.m3NextMethod(session).includes('Next column and mobile phase'));
assert(helpers.m3NextMethod(session).includes('C01 → C02'));
assert(source.includes("!s.last_run?methodSummary(s.method, 'Condition to run'):''"));
console.log('PASS: one tested method on success; compact reinjection delta; separately labelled changed column');
