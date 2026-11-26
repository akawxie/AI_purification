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
async function m5Action(action,payload,module='m5'){
  if(m5Busy)return;
  const sid=sample.id,epoch=m5Epoch;m5Busy=true;
  $('#m5-panel').querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=true);
  try{
    const v=await api(`/samples/${sid}/${module}/${action}`,'POST',{expected_revision:sample.revision,...payload});
    if(step!==6||sample?.id!==sid||epoch!==m5Epoch)return;
    m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;renderM5();refresh();scheduleM5Polling();
  }catch(e){
    if(step===6&&sample?.id===sid&&epoch===m5Epoch){
      // Reload saved dispatch intent after an interrupted POST before offering
      // another submission. Poll recovery reuses the same gateway request key.
      try{const v=await api(`/samples/${sid}/m5`);if(step===6&&sample?.id===sid&&epoch===m5Epoch){m5Data=v;sample=v.sample;methodDictionary=v.method_dictionary;renderM5();scheduleM5Polling();}}catch(_){}
      if(step===6&&sample?.id===sid&&epoch===m5Epoch)$('#m5-message').textContent=e.message;
    }
  }finally{m5Busy=false;if(step===6&&sample?.id===sid&&epoch===m5Epoch)$('#m5-panel').querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=false);}
}
function m5TrialRows(data){
  const rows=[];
  for(const s of data.history||[]){
    for(const r of s.runs){
      const q=r.request, result=r.response.result;
      let summary=r.accepted?(q.instrument==='B'?`${result?.fractions?.length||0} fractions collected`:`${result?.items?.length||0} tube results returned`):'Response rejected or instrument failed; no accepted measurements';
      rows.push({session_label:`${s.id}${s.id===data.m5?.id?'':' · archived'}`,run_id:r.submitted_run_id,method:q.method,
        run_kind:q.instrument==='B'?q.payload.run_kind:'fraction_purity',injection_uL:q.instrument==='B'?q.payload.injection_mL*1000:q.payload.items[0]?.injection_uL,
        load_mg:q.instrument==='B'?q.payload.load_mg:null,
        scenario:q.scenario,result_summary:summary,outcome:r.decision.error_code||'Recorded',reason:r.decision.reason});
    }
    if(s.status==='awaiting_b'||s.status==='awaiting_c'){
      const b=s.status==='awaiting_b';
      rows.push({session_label:`${s.id}${s.id===data.m5?.id?'':' · archived'}`,method:b?s.plan.method:s.purity_method,
        run_kind:b?s.load.run_kind:'fraction_purity',injection_uL:b?s.load.load_mg/s.plan.calc_trace.registration.conc_mg_mL*1000:s.pending_items[0]?.injection_uL,
        load_mg:b?s.load.load_mg:null,
        result_summary:'Not run',outcome:s.id===data.m5?.id?'Recommended · not run':'Not run · session archived'});
    }
    if(/^(running|dispatching)_/.test(s.status)){
      const q=s.pending_request;
      rows.push({session_label:s.id,run_id:s.status.startsWith('running')?s.active_run:null,method:q.method,run_kind:`Instrument ${q.instrument}`,
        injection_uL:q.instrument==='B'?q.payload.injection_mL*1000:q.payload.items[0]?.injection_uL,load_mg:q.instrument==='B'?q.payload.load_mg:null,result_summary:'Awaiting instrument result',outcome:'In progress'});
    }
  }
  for(const r of rows){const phase=data.method_dictionary?.mobile_phases?.find(p=>p.id===r.method.mobile_phase_id);if(phase)Object.assign(r,{phase_name:phase.name,phase_a:phase.a,phase_b:phase.b});}
  return rows;
}
function m5ResultSummary(s){
  const fractions=Object.values(s.fractions),statuses=['pass','fail','indeterminate','retest','pending'];
  const counts=Object.fromEntries(statuses.map(status=>[status,0]));
  for(const f of fractions){const status=f.verdict?.status;counts[statuses.includes(status)?status:'pending']++;}
  return `<section class="m5-result-summary"><h3>Fraction review summary</h3><div class="metrics">${statuses.map(status=>`<div class="metric"><small>${{pass:'Passing',fail:'Below criteria',indeterminate:'Needs review',retest:'Retest required',pending:'Awaiting results'}[status]}</small><strong>${counts[status]}</strong></div>`).join('')}</div><p class="field-help">${fractions.length} collected tubes. M6 will generate a low-confidence planning mass estimate from the registered concentration, injection volume, fraction volume and final chromatographic response. Keep fractions separate until the evaluation decision.</p></section>`;
}
function m5FractionTable(s){
  return `<h3>Collected fractions and purity</h3><p class="field-help">Every tube must complete both mock columns. Both UV channels must reach ${num(s.target_purity_pct)}%; USP tailing ${num(s.rules.tailing[0])}–${num(s.rules.tailing[1])} and height >${num(s.rules.height_min_exclusive)} to ≤${num(s.rules.height_max)} mAU are required. All-column acceptance is a provisional policy.</p>
  <div class="peak-table-scroll"><table class="property-table m5-fractions"><thead><tr><th>Tube / source position</th><th>Collection</th><th>Verdict</th><th>Evidence</th></tr></thead><tbody>${Object.values(s.fractions).map(f=>`<tr><th>${esc(f.tube_id)}<small>${esc(f.rack)} / ${esc(f.position)}</small></th><td>${num(f.t_start_min)}–${num(f.t_end_min)} min<br>${num(f.volume_mL)} mL</td><td><strong>${esc(f.verdict.status)}</strong><small>${esc(f.verdict.reason)}</small></td><td>${f.attempts.map(a=>`<details><summary>${esc(a.run_id)} · attempt ${a.request_item.attempt+1}</summary><p>C position ${esc(a.request_item.position)} · ${num(a.request_item.injection_uL)} µL · dilution ${num(a.request_item.dilution)}×</p>${(Array.isArray(a.result.by_column)?a.result.by_column:[]).filter(c=>c&&typeof c==='object').map(c=>`<p>${esc(c.column)}: UV220 ${num(c.main_peak?.area_pct_220)}% / UV254 ${num(c.main_peak?.area_pct_254)}% · USP ${num(c.main_peak?.tailing)} · ${num(c.main_peak?.height_mAU)} mAU</p>`).join('')}<a href="/api/samples/${encodeURIComponent(sample.id)}/m5/reports/${encodeURIComponent(a.run_id)}/${encodeURIComponent(f.tube_id)}">Download synthetic report JSON</a></details>`).join('')||'Awaiting C result'}</td></tr>`).join('')}</tbody></table></div>`;
}
function m5ReviewModule(data){
  const workflow=[...(data.sample?.decisions||[])].reverse().find(d=>['M6','M7'].includes(d.module))?.output;
  return workflow?.locked_method&&data.m5?.load.run_kind==='production'&&!data.m5.load.requires_qualification?'M7':'M6';
}
function renderM5(){
  const reviewModule=m5ReviewModule(m5Data);
  if(step===6){$('#status-title').textContent=m5Data.m5?.status==='complete'?`M5 complete · ${reviewModule} pending`:'M5 prep and purity';$('#status-copy').textContent=m5Data.m5?.last_decision?.reason||'Confirm each preparation and transfer task before instrument submission.';}
  const s=m5Data.m5,plan=m5Data.plan;
  const options=values=>values.map(v=>`<option value="${v}">${v.replaceAll('_',' ')}</option>`).join('');
  let content='';
  if(!s){content=plan?.status==='ready'&&sample.state==='PREP_PLANNED'?`<p>Saved plan ${esc(plan.id)} · nominal ${num(plan.load_mg)} mg at ${num(plan.method.flow_mL_min)} mL/min.</p><form id="m5-start-form"><p>The first qualification-production load is 1% of the preparative reference load in the method dictionary, capped by available sample, target need and injection volume. Passing material counts toward delivery.</p><label>Mock collector delay (min)<input id="m5-delay" type="number" min="0" max="10" step="any" value="0" required></label><p class="field-help">Mock collection uses a ±0.5 m/z window and the synthetic software threshold. These settings and both purity-column profiles are illustrative.</p><button class="primary">Initialize first 1% injection</button></form>`:'<p>Save a current ready M4 plan before starting M5.</p>';}
  else if(s.status==='awaiting_b'){
    const concentration=s.plan.calc_trace.registration.conc_mg_mL;
    const nominal=s.plan.load_policy?.reference_load_mg??s.plan.load_mg;
    content=`${methodSummary(s.plan.method,'Preparative method to submit')}<p><strong>${esc(s.load.run_kind.replaceAll('_',' '))}</strong> · reference single-injection load ${num(nominal,4)} mg. ${s.load.requires_qualification?'Formal production candidate: C purity review is required before locking.':s.load.run_kind==='production'?'Production recalculated from dictionary limits and remaining target. A manual change applies only to this injection.':'Initial injection: 1% of reference.'} Reserved crude: ${num(s.reserved_crude_mg,4)} mg.</p>${s.no_collection_retries?`<p class="warning">${esc(s.last_decision.reason)}</p>`:''}<form id="m5-b-form"><label>B vial position<input id="m5-position" value="B-01" maxlength="80" required></label><label>Collection rack<input id="m5-rack" value="R1" maxlength="80" required></label><label>Sample solution available in vial (mL)<input id="m5-volume" type="number" min="0" max="1000" step="any" required></label><p class="field-help">Available vial volume must cover the selected injection at ${num(concentration,4)} mg/mL. It is separate from injection volume.</p><label class="checkbox-row"><input id="m5-prepared" type="checkbox" required>Prepared at registered concentration and solvent</label><label class="checkbox-row"><input id="m5-loaded" type="checkbox" required>Loaded the vial and collection rack on mock B</label>${s.no_collection_retries?`<label>Collector delay (min)<input id="m5-retry-delay" type="number" min="0" max="10" step="any" value="${s.collection.collector_delay_min}" required></label><label>m/z matching window<input id="m5-retry-window" type="number" min="0.001" max="2" step="any" value="${s.collection.mz_window}" required></label><label>MS intensity threshold<input id="m5-retry-intensity" type="number" min="0" max="1000000000000" step="any" value="${s.collection.intensity_threshold??''}"></label><label class="checkbox-row"><input id="m5-reviewed" type="checkbox" required>Reviewed collection settings</label>`:''}<label>Synthetic B scenario<select id="m5-scenario">${options(['pass','no_collection','no_target','instrument_failure','cancelled'])}</select></label><button class="primary">Submit to mock Instrument B</button></form>`;
  }
  else if(s.status==='awaiting_c')content=`<h3>Transfer aliquots to Instrument C</h3><p>Keep the source tubes in the collection rack. Map every requested aliquot to a distinct C position. This confirms pending task ${esc(s.pending_task.id)}.</p><form id="m5-c-form">${s.pending_items.map((i,n)=>`<label>${esc(i.tube_id)} · ${num(i.injection_uL)} µL · dilution ${num(i.dilution)}×<input data-m5-tube="${esc(i.tube_id)}" value="C-${n+1}" maxlength="80" required></label>`).join('')}<label class="checkbox-row"><input id="m5-transferred" type="checkbox" required>Prepared the listed aliquots, dilution and positions on mock C</label><label>Synthetic C scenario<select id="m5-scenario">${options(['pass','fail','mixed','low_signal','persistent_low','saturated','persistent_saturation','partial','instrument_failure','cancelled'])}</select></label><button class="primary">Submit purity batch to mock C</button></form>`;
  else if(/^(running|dispatching)_/.test(s.status))content=`<h3>Instrument ${esc(s.pending_request.instrument)} · ${esc(s.status.startsWith('running')?'running':'submission pending')}</h3><p role="status">Results will be retrieved automatically. Run ${esc(s.active_run||'pending')}.</p>`;
  else if(s.status==='complete')content=`<p class="success-banner">M5 complete · ready for ${reviewModule} ${reviewModule==='M7'?'production review':'evaluation'}.</p><p>Passing tubes: ${Object.values(s.fractions).filter(f=>f.verdict.status==='pass').map(f=>esc(f.tube_id)).join(', ')||'None'}. Review the automated planning estimate and next action in ${reviewModule}; no individual tube drying or mass entry is required.</p>`;
  else content=`<p class="warning">${esc(s.last_decision?.error_code)} · ${esc(s.last_decision?.reason)}</p>`;
  $('#m5-panel').innerHTML=`<p class="eyebrow">M05 / PREP & PURITY</p><h2>Preparation, collection and fraction testing</h2><p class="warning">Simulation only. B/C runs and reports are synthetic; no real instrument is contacted and no customer purity chart is produced.</p>${content}<p id="m5-message" role="status"></p>${s&&Object.keys(s.fractions).length?m5ResultSummary(s)+m5FractionTable(s):''}${s?`<a class="secondary" href="/api/samples/${encodeURIComponent(sample.id)}/m5/sessions/${encodeURIComponent(s.id)}/report" target="_blank" rel="noopener">Open printable results report ↗</a> `:''}<button id="m5-export" class="secondary">Export M5 evidence ↓</button>${renderTrialHistory(m5TrialRows(m5Data),'M5 trial history')}`;
  if(s?.status==='awaiting_b'){
    const conc=s.plan.calc_trace.registration.conc_mg_mL,recommendedUL=s.load.load_mg/conc*1000;
    const limits=m5Data.b_load_edit,adjustable=!!limits?.editable;
    const maxUL=limits?.max_injection_uL??recommendedUL;
    const editingHelp=adjustable?`Editable before this B injection is submitted. Allowed maximum before vial-volume check: ${num(limits.max_load_mg,4)} mg / ${num(maxUL,3)} µL. Changes require a reason. A manual change applies only to this injection; the next production plan starts again from dictionary limits${limits.reviewed_max_load_mg!=null?` and the reviewed overload ceiling of ${num(limits.reviewed_max_load_mg,4)} mg`:''}.`:'This B cycle has already been submitted. Collection retries retain the submitted load.';
    const binding=(limits?.constraints??[]).filter(x=>limits.binding_constraints?.includes(x.key)).map(x=>x.label).join(', ');
    $('#m5-b-form').insertAdjacentHTML('afterbegin',`<div class="metric"><small>Automatic Instrument B recommendation</small><strong>${num(s.load.load_mg,4)} mg · ${num(recommendedUL,3)} µL</strong><p>Registered concentration ${num(conc,4)} mg/mL · Dictionary reference load ${num(s.plan.load_mg,4)} mg.</p><p>The remaining delivery target reduces the recommendation only. A larger injection within the allowed maximum is permitted with a reason; all accepted estimated mass counts.</p></div><label>Instrument B injection volume (µL)<input id="m5-injection" type="number" min="0" max="${maxUL}" step="any" value="${recommendedUL}" ${adjustable?'':'readonly'} required></label><p class="field-help">${editingHelp} The dictionary volume limit is ${num(s.plan.load_policy?.max_injection_uL??1000,3)} µL. ${binding?`Current limiting factor: ${esc(binding)}.`:''} Available material, vial volume or a reviewed overload ceiling can lower the allowed maximum.</p><p id="m5-adjusted-load" class="field-help">Calculated load: ${num(s.load.load_mg,4)} mg.</p><label>Load adjustment reason<textarea id="m5-adjustment-reason" maxlength="500" ${adjustable?'':'readonly'} placeholder="Required only when changing the automatic injection volume"></textarea></label>`);
    const preview=()=>{
      const input=$('#m5-injection'),value=Number(input.value),vial=Number($('#m5-volume').value);
      const allowed=Number.isFinite(vial)&&vial>0?Math.min(maxUL,vial*1000):maxUL;
      input.max=allowed;
      input.setCustomValidity?.(value>allowed+1e-7?`Allowed maximum is ${num(allowed,3)} µL. Check dictionary, material, vial volume and reviewed overload limits.`:'');
      const mass=value/1000*conc,overage=Math.max(0,mass*(limits?.estimated_yield_fraction??0)-(limits?.remaining_target_mg??Infinity));
      $('#m5-adjusted-load').textContent=`Calculated load: ${num(mass,4)} mg. Allowed maximum: ${num(allowed,3)} µL.${overage>1e-9?` Estimated target exceeds the remaining goal by ${num(overage,4)} mg; accepted mass will be counted in full.`:''}`;
      $('#m5-adjustment-reason').required=Math.abs(value-recommendedUL)>Math.max(1e-6,recommendedUL*1e-9);
    };
    $('#m5-injection').addEventListener('input',preview);
    $('#m5-volume').addEventListener('input',preview);
  }
  if(s?.status==='complete'){const b=document.createElement('button');b.textContent=`Continue to ${reviewModule} ${reviewModule==='M7'?'production review':'evaluation'} →`;b.className='primary';b.onclick=()=>openM6(reviewModule==='M7');$('#m5-message').before(b);}
  if(m5Data.load_replan_mode&&s?.status==='awaiting_b'){
    $('#m5-b-form').insertAdjacentHTML('beforebegin',`<details><summary>Change injection-volume limit / replan this unsubmitted load</summary><form id="m5-replan-form"><p>The saved injection-volume limit is configurable; it is not a universal instrument limit. Enter the allowed limit for this sample and method. Replanning preserves all completed runs and replaces only this unsubmitted plan; it never submits an injection.</p><label>Maximum injection volume for this plan (µL)<input id="m5-plan-limit" type="number" min="0" max="1000000" step="any" value="${s.plan.load_policy?.max_injection_uL??1000}" required></label><label class="checkbox-row"><input id="m5-use-dictionary" type="checkbox">Use latest published dictionary reference load and volume limit instead</label><label>Planning change reason<textarea id="m5-plan-reason" maxlength="500" required></textarea></label><label class="checkbox-row"><input type="checkbox" required>Reviewed the load and volume limits for this plan</label><button class="secondary">Recalculate unsubmitted load</button></form></details>`);
    $('#m5-use-dictionary').addEventListener('change',()=>{$('#m5-plan-limit').disabled=$('#m5-use-dictionary').checked;});
    $('#m5-replan-form').addEventListener('submit',e=>{e.preventDefault();m5Action('replan-load',{parameters_reviewed:true,change_reason:$('#m5-plan-reason').value,...($('#m5-use-dictionary').checked?{use_current_dictionary:true}:{max_injection_uL:Number($('#m5-plan-limit').value)})},'m6');});
  }
  $('#m5-export').addEventListener('click',()=>window.location.href=`/api/samples/${sample.id}/export`);
  $('#m5-start-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('start',{collector_delay_min:Number($('#m5-delay').value)});});
  $('#m5-b-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('submit-b',{solution_prepared:$('#m5-prepared').checked,vial_loaded:$('#m5-loaded').checked,position:$('#m5-position').value,rack:$('#m5-rack').value,actual_volume_mL:Number($('#m5-volume').value),injection_volume_uL:Number($('#m5-injection').value),load_adjustment_reason:$('#m5-adjustment-reason').value,reviewed_collection:$('#m5-reviewed')?.checked||false,...($('#m5-reviewed')?{collector_delay_min:Number($('#m5-retry-delay').value),mz_window:Number($('#m5-retry-window').value),intensity_threshold:$('#m5-retry-intensity').value===''?null:Number($('#m5-retry-intensity').value)}:{}),scenario:$('#m5-scenario').value});});
  $('#m5-c-form')?.addEventListener('submit',e=>{e.preventDefault();m5Action('submit-c',{transfer_confirmed:$('#m5-transferred').checked,items:[...document.querySelectorAll('[data-m5-tube]')].map(el=>({tube_id:el.dataset.m5Tube,position:el.value})),scenario:$('#m5-scenario').value});});
}
