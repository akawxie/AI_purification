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
