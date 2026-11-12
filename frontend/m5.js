let m5Data=null, m5Timer=null, m5Epoch=0, m5Busy=false, m5Failures=0;
function stopM5Polling(){clearTimeout(m5Timer);m5Timer=null;m5Epoch++;}
async function openM5(){
  stopM5Polling();const sid=sample?.id,epoch=m5Epoch;
  try{
    const v=await api(`/samples/${sid}/m5`);
    if(sample?.id!==sid||epoch!==m5Epoch)return;
    m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;renderM5();notice('');go(6);scheduleM5Polling();
  }catch(e){notice(e.message,true);}
}
function scheduleM5Polling(){
  clearTimeout(m5Timer);
  if(step!==6||!m5Data?.m5||! /^(running|dispatching)_/.test(m5Data.m5.status))return;
  const sid=sample.id,epoch=m5Epoch;
  m5Timer=setTimeout(async()=>{
    try{
      const v=await api(`/samples/${sid}/m5/poll`,'POST');
      if(step!==6||sample?.id!==sid||epoch!==m5Epoch)return;
      m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;m5Failures=0;renderM5();refresh();
    }catch(e){if(step===6&&sample?.id===sid&&epoch===m5Epoch){m5Failures++;$('#m5-message').textContent=`Status retrieval failed: ${e.message}. Retrying without resubmitting.`;}}
    if(step===6&&sample?.id===sid&&epoch===m5Epoch)scheduleM5Polling();
  },Math.min(10000,1000*2**Math.min(m5Failures,4)));
}
async function m5Action(action,payload){
  if(m5Busy)return;
  const sid=sample.id,epoch=m5Epoch;m5Busy=true;
  $('#m5-panel').querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
  try{
    const v=await api(`/samples/${sid}/m5/${action}`,'POST',{expected_revision:sample.revision,...payload});
    if(step!==6||sample?.id!==sid||epoch!==m5Epoch)return;
    m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;renderM5();refresh();scheduleM5Polling();
  }catch(e){
    if(step===6&&sample?.id===sid&&epoch===m5Epoch){
      // Reload saved dispatch intent after an interrupted POST before offering
      // another submission. Poll recovery reuses the same gateway request key.
      try{const v=await api(`/samples/${sid}/m5`);if(step===6&&sample?.id===sid&&epoch===m5Epoch){m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;renderM5();scheduleM5Polling();}}catch(_){}
      if(step===6&&sample?.id===sid&&epoch===m5Epoch)$('#m5-message').textContent=e.message;
    }
  }finally{m5Busy=false;if(step===6&&sample?.id===sid&&epoch===m5Epoch)$('#m5-panel').querySelectorAll('button,input,select').forEach(el=>el.disabled=false);}
}
function m5TrialRows(data){
  const rows=[];
  for(const s of data.history||[]){
    for(const r of s.runs){
      const q=r.request, result=r.response.result;
      let summary=r.accepted?(q.instrument==='B'?`${result?.fractions?.length||0} fractions collected`:`${result?.items?.length||0} tube results returned`):'Response rejected or instrument failed; no accepted measurements';
      rows.push({session_label:`${s.id}${s.id===data.m5?.id?'':' · archived'}`,run_id:r.submitted_run_id,method:q.method,
        run_kind:q.instrument==='B'?q.payload.run_kind:'fraction_purity',injection_uL:q.instrument==='B'?q.payload.injection_mL*1000:q.payload.items[0]?.injection_uL,
        scenario:q.scenario,result_summary:summary,outcome:r.decision.error_code||'Recorded',reason:r.decision.reason});
    }
    if(s.status==='awaiting_b'||s.status==='awaiting_c'){
      const b=s.status==='awaiting_b';
      rows.push({session_label:`${s.id}${s.id===data.m5?.id?'':' · archived'}`,method:b?s.plan.method:s.purity_method,
        run_kind:b?s.load.run_kind:'fraction_purity',injection_uL:b?s.load.load_mg/s.plan.calc_trace.registration.conc_mg_mL*1000:s.pending_items[0]?.injection_uL,
        result_summary:'Not run',outcome:s.id===data.m5?.id?'Recommended · not run':'Not run · session archived'});
    }
    if(/^(running|dispatching)_/.test(s.status)){
      const q=s.pending_request;
      rows.push({session_label:s.id,run_id:s.status.startsWith('running')?s.active_run:null,method:q.method,run_kind:`Instrument ${q.instrument}`,
        injection_uL:q.instrument==='B'?q.payload.injection_mL*1000:q.payload.items[0]?.injection_uL,result_summary:'Awaiting instrument result',outcome:'In progress'});
    }
  }
  for(const r of rows){const phase=data.method_dictionary?.mobile_phases?.find(p=>p.id===r.method.mobile_phase_id);if(phase)Object.assign(r,{phase_name:phase.name,phase_a:phase.a,phase_b:phase.b});}
  return rows;
}
function m5ResultSummary(s){
  const fractions=Object.values(s.fractions),statuses=['pass','fail','indeterminate','retest','pending'];
  const counts=Object.fromEntries(statuses.map(status=>[status,0]));
  for(const f of fractions){const status=f.verdict?.status;counts[statuses.includes(status)?status:'pending']++;}
  return `<section class="m5-result-summary"><h3>Fraction review summary</h3><div class="metrics">${statuses.map(status=>`<div class="metric"><small>${{pass:'Passing',fail:'Below criteria',indeterminate:'Needs review',retest:'Retest required',pending:'Awaiting results'}[status]}</small><strong>${counts[status]}</strong></div>`).join('')}</div><p class="field-help">${fractions.length} collected tubes. Passing purity does not establish recovered mass or delivery yield. Keep fractions separate until the next evaluation decision.</p></section>`;
}
function m5FractionTable(s){
  return `<h3>Collected fractions and purity</h3><p class="field-help">Every tube must complete both mock columns. Both UV channels must reach ${num(s.target_purity_pct)}%; USP tailing ${num(s.rules.tailing[0])}–${num(s.rules.tailing[1])} and height >${num(s.rules.height_min_exclusive)} to ≤${num(s.rules.height_max)} mAU are required. All-column acceptance is a provisional policy.</p>
  <div class="peak-table-scroll"><table class="property-table m5-fractions"><thead><tr><th>Tube / source position</th><th>Collection</th><th>Verdict</th><th>Evidence</th></tr></thead><tbody>${Object.values(s.fractions).map(f=>`<tr><th>${esc(f.tube_id)}<small>${esc(f.rack)} / ${esc(f.position)}</small></th><td>${num(f.t_start_min)}–${num(f.t_end_min)} min<br>${num(f.volume_mL)} mL</td><td><strong>${esc(f.verdict.status)}</strong><small>${esc(f.verdict.reason)}</small></td><td>${f.attempts.map(a=>`<details><summary>${esc(a.run_id)} · attempt ${a.request_item.attempt+1}</summary><p>C position ${esc(a.request_item.position)} · ${num(a.request_item.injection_uL)} µL · dilution ${num(a.request_item.dilution)}×</p>${(Array.isArray(a.result.by_column)?a.result.by_column:[]).filter(c=>c&&typeof c==='object').map(c=>`<p>${esc(c.column)}: UV220 ${num(c.main_peak?.area_pct_220)}% / UV254 ${num(c.main_peak?.area_pct_254)}% · USP ${num(c.main_peak?.tailing)} · ${num(c.main_peak?.height_mAU)} mAU</p>`).join('')}<a href="/api/samples/${encodeURIComponent(sample.id)}/m5/reports/${encodeURIComponent(a.run_id)}/${encodeURIComponent(f.tube_id)}">Download synthetic report JSON</a></details>`).join('')||'Awaiting C result'}</td></tr>`).join('')}</tbody></table></div>`;
}
function renderM5(){
  if(step===6){$('#status-title').textContent=m5Data.m5?.status==='complete'?'M5 complete · M6 pending':'M5 prep and purity';$('#status-copy').textContent=m5Data.m5?.last_decision?.reason||'Confirm each preparation and transfer task before instrument submission.';}
  const s=m5Data.m5,plan=m5Data.plan;
  const options=values=>values.map(v=>`<option value="${v}">${v.replaceAll('_',' ')}</option>`).join('');
  let content='';
  if(!s){content=plan?.status==='ready'&&sample.state==='PREP_PLANNED'?`<p>Saved plan ${esc(plan.id)} · nominal ${num(plan.load_mg)} mg at ${num(plan.method.flow_mL_min)} mL/min.</p><form id="m5-start-form"><label class="checkbox-row"><input id="m5-low" type="checkbox" checked>Use a 1% first injection when crude ≥ twice the nominal load</label><label>Mock collector delay (min)<input id="m5-delay" type="number" min="0" max="10" step="any" value="0" required></label><p class="field-help">Mock collection uses a ±0.5 m/z window and the synthetic software threshold. These settings and both purity-column profiles are illustrative.</p><button class="primary">Initialize preparation</button></form>`:'<p>Save a current ready M4 plan before starting M5.</p>';}
  else if(s.status==='awaiting_b')content=`${methodSummary(s.plan.method,'Preparative method to submit')}<p>${s.load.low_load?'Low-load first injection':esc(s.load.run_kind.replaceAll('_',' '))} · ${num(s.load.load_mg)} mg · ${num(s.load.load_mg/s.plan.calc_trace.registration.conc_mg_mL,3)} mL. Reserved crude in this session: ${num(s.reserved_crude_mg)} mg.</p>${s.no_collection_retries?`<p class="warning">${esc(s.last_decision.reason)}</p>`:''}<form id="m5-b-form"><label>B vial position<input id="m5-position" value="B-01" maxlength="80" required></label><label>Collection rack<input id="m5-rack" value="R1" maxlength="80" required></label><label>Sample solution available in vial (mL)<input id="m5-volume" type="number" min="0.001" max="1000" step="any" aria-describedby="m5-volume-help" required></label><p id="m5-volume-help" class="field-help">Enter the actual remaining solution volume at ${num(s.plan.calc_trace.registration.conc_mg_mL)} mg/mL. This injection requires ${num(s.load.load_mg/s.plan.calc_trace.registration.conc_mg_mL,3)} mL; entering a larger volume does not increase the injection. No vial dead-volume allowance is included.</p><label class="checkbox-row"><input id="m5-prepared" type="checkbox" required>Prepared at registered concentration and solvent</label><label class="checkbox-row"><input id="m5-loaded" type="checkbox" required>Loaded the vial and collection rack on mock B</label>${s.no_collection_retries?`<label>Collector delay (min)<input id="m5-retry-delay" type="number" min="0" max="10" step="any" value="${s.collection.collector_delay_min}" required></label><label>m/z matching window<input id="m5-retry-window" type="number" min="0.001" max="2" step="any" value="${s.collection.mz_window}" required></label><label>MS intensity threshold (blank uses mock software default)<input id="m5-retry-intensity" type="number" min="0" max="1000000000000" step="any" value="${s.collection.intensity_threshold??''}"></label><label class="checkbox-row"><input id="m5-reviewed" type="checkbox" required>Reviewed target ions, adducts, TFA suppression, threshold and collector delay</label>`:''}<label>Synthetic B scenario<select id="m5-scenario">${options(['pass','no_collection','no_target','instrument_failure','cancelled'])}</select></label><button class="primary">Submit to mock Instrument B</button></form>`;
  else if(s.status==='awaiting_c')content=`<h3>Transfer aliquots to Instrument C</h3><p>Keep the source tubes in the collection rack. Map every requested aliquot to a distinct C position. This confirms pending task ${esc(s.pending_task.id)}.</p><form id="m5-c-form">${s.pending_items.map((i,n)=>`<label>${esc(i.tube_id)} · ${num(i.injection_uL)} µL · dilution ${num(i.dilution)}×<input data-m5-tube="${esc(i.tube_id)}" value="C-${n+1}" maxlength="80" required></label>`).join('')}<label class="checkbox-row"><input id="m5-transferred" type="checkbox" required>Prepared the listed aliquots, dilution and positions on mock C</label><label>Synthetic C scenario<select id="m5-scenario">${options(['pass','fail','mixed','low_signal','persistent_low','saturated','persistent_saturation','partial','instrument_failure','cancelled'])}</select></label><button class="primary">Submit purity batch to mock C</button></form>`;
  else if(/^(running|dispatching)_/.test(s.status))content=`<h3>Instrument ${esc(s.pending_request.instrument)} · ${esc(s.status.startsWith('running')?'running':'submission pending')}</h3><p role="status">Results will be retrieved automatically. Run ${esc(s.active_run||'pending')}.</p>`;
  else if(s.status==='complete')content=`<p class="success-banner">M5 complete · ready for M6 evaluation.</p><p>Passing tubes: ${Object.values(s.fractions).filter(f=>f.verdict.status==='pass').map(f=>esc(f.tube_id)).join(', ')||'None'}. Review recovered mass and the next action in M6.</p>`;
  else content=`<p class="warning">${esc(s.last_decision?.error_code)} · ${esc(s.last_decision?.reason)}</p>`;
  $('#m5-panel').innerHTML=`<p class="eyebrow">M05 / PREP & PURITY</p><h2>Preparation, collection and fraction testing</h2><p class="warning">Simulation only. B/C runs and reports are synthetic; no real instrument is contacted and no customer purity chart is produced.</p>${content}<p id="m5-message" role="status"></p>${s&&Object.keys(s.fractions).length?m5ResultSummary(s)+m5FractionTable(s):''}${s?`<a class="secondary" href="/api/samples/${encodeURIComponent(sample.id)}/m5/sessions/${encodeURIComponent(s.id)}/report" target="_blank" rel="noopener">Open printable results report ↗</a> `:''}<button id="m5-export" class="secondary">Export M5 evidence ↓</button>${renderTrialHistory(m5TrialRows(m5Data),'M5 trial history')}`;
  if(s?.status==='complete'){const b=document.createElement('button');b.textContent='Continue to M6 evaluation →';b.className='primary';b.onclick=()=>openM6();$('#m5-message').before(b);}
  $('#m5-export').addEventListener('click',()=>window.location.href=`/api/samples/${sample.id}/export`);
  $('#m5-start-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('start',{low_load_enabled:$('#m5-low').checked,collector_delay_min:Number($('#m5-delay').value)});});
  $('#m5-b-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('submit-b',{solution_prepared:$('#m5-prepared').checked,vial_loaded:$('#m5-loaded').checked,position:$('#m5-position').value,rack:$('#m5-rack').value,actual_volume_mL:Number($('#m5-volume').value),reviewed_collection:$('#m5-reviewed')?.checked||false,...($('#m5-reviewed')?{collector_delay_min:Number($('#m5-retry-delay').value),mz_window:Number($('#m5-retry-window').value),intensity_threshold:$('#m5-retry-intensity').value===''?null:Number($('#m5-retry-intensity').value)}:{}),scenario:$('#m5-scenario').value});});
  $('#m5-c-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('submit-c',{transfer_confirmed:$('#m5-transferred').checked,items:[...document.querySelectorAll('[data-m5-tube]')].map(el=>({tube_id:el.dataset.m5Tube,position:el.value})),scenario:$('#m5-scenario').value});});
}
