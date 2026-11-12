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
