const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const ctx={esc:String,num:String,sample:{config_id:'CFG'},methodDictionary:{mobile_phases:[]},m3View:'setup'};
vm.createContext(ctx);
for(const [start,end] of [['function methodSummary(', 'let dictionaryDraft='],['function m3Stage(', 'function renderM3(']])vm.runInContext(source.slice(source.indexOf(start),source.indexOf(end)),ctx);
const method={column_id:'C01',column:{name:'C18'},mobile_phase_id:'M01',flow_mL_min:1.5,column_temp_C:40,detection:{target_basis:'largest_uv_area',uv_nm:[230]}};
test('UV wavelength appears in method review and is editable only before first run',()=>{
 const s={method,status:'awaiting_load',context:{run_kind:'screening',tried:[{}],injection_uL:5},runs:[]};
 const initial=ctx.m3StageSummary(s);assert.match(initial,/UV 230 nm/);assert.match(initial,/id="a-send-wavelength"/);assert.doesNotMatch(initial,/readonly/);
 s.runs=['A-1'];assert.match(ctx.m3StageSummary(s),/readonly/);
});
test('running method summary uses submitted wavelength, not next method draft',()=>{
 const s={method,status:'running',active_run:'A-1',pending_request:{method:{...method,detection:{uv_nm:[220]}},run_kind:'screening',injection_uL:5},context:{}};
 const html=ctx.m3StageSummary(s);assert.match(html,/UV 220 nm/);assert.doesNotMatch(html,/UV 230 nm|a-send-wavelength/);
});
