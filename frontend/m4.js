// M4 plans are calculations, not instrument trials. M5 owns execution.
let m4Data=null, m4Preview=null, m4RenderEpoch=0;
function m4PlanSummary(p){
  return `<p class="${p.status==='ready'?'success-banner':'warning'}">${esc(p.error_code||'Calculated')} · ${esc(p.reason)}</p>
    ${methodSummary(p.method,'Calculated preparative recipe')}
    <table class="property-table"><tbody>
    <tr><th>Dictionary reference load per injection</th><td>${num(p.load_mg)} mg · ${num(p.injection_mL,3)} mL at registered concentration</td></tr>
    ${p.initial_load_mg!=null?`<tr><th>First B injection (1% reference, bounded)</th><td>${num(p.initial_load_mg)} mg · ${num(p.initial_injection_mL*1000,3)} µL</td></tr><tr><th>Formal candidate upper bound at this concentration</th><td>${num(p.production_candidate_cap_mg)} mg · ${num(p.production_candidate_cap_mL*1000,3)} µL</td></tr>`:''}
    <tr><th>${p.initial_load_mg!=null?'Estimated B injections including first 1% injection':'Historical reference-load injection estimate'}</th><td>${esc(p.estimated_injections)} · final load ${num(p.last_injection_load_mg)} mg</td></tr>
    <tr><th>Required crude / available</th><td>${num(p.required_crude_mg)} / ${num(p.calc_trace.registration.crude_mg)} mg</td></tr>
    <tr><th>Estimated recoverable target</th><td>${num(p.estimated_available_target_mg)} mg · requested ${num(p.calc_trace.registration.deliver_mg)} mg</td></tr>
    <tr><th>Initial hold / residual delay</th><td>${num(p.hold_min,3)} / ${num(p.uncompensated_delay_min,3)} min</td></tr>
    <tr><th>Content estimate</th><td>${num(p.calc_trace.area_pct)}% target UV area (${esc(p.source.area_channel)})</td></tr>
    </tbody></table><h3>Preparative gradient</h3><table class="property-table"><thead><tr><th>Time (min)</th><th>B (%)</th></tr></thead><tbody>${p.method.gradient.map(g=>`<tr><td>${num(g.t_min,3)}</td><td>${num(g.B_pct)}</td></tr>`).join('')}</tbody></table>
    <p class="field-help">Includes the scaled wash. Current counts include the first 1% injection and volume-limited formal production, assuming all injections pass and the planning yield holds. M6 replans from accepted material; actual production can require more injections. Historical plans retain their original calculation.</p>
    <ul>${p.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>
    <p class="field-help">Screening source ${esc(p.source.screening_run_id)} · ${p.source.focused_verified?'focused gradient verified in simulation':'focused gradient calculated; verification skipped by M3 rules'}</p>
    <details><summary>Calculation trace and provenance</summary><pre class="m2-json">${esc(JSON.stringify(p.calc_trace,null,2))}</pre></details>`;
}
function renderM4(){
  const sid=sample.id, epoch=++m4RenderEpoch;
  const saved=m4Data.plan;
  const eligible=sample.state==='PREP_PLANNED' && m3State?.status==='ready_m4';
  const old=m4Data.plans.filter(p=>p.id!==saved?.id);
  $('#m4-panel').innerHTML=`<p class="eyebrow">M04 / METHOD TRANSFER</p><h2>Calculate the preparative method</h2>
    <p class="warning">Simulation planning only. M3 results are synthetic. Saving a plan does not submit to Instrument B.</p>
    ${saved?`<p class="field-help">Saved ${esc(saved.id)} · reviewed by ${esc(saved.reviewed_by)}</p>${m4PlanSummary(saved)}`:
      eligible?`<p>Transfer the qualified ${esc(m3State.method.column_id)} method to its SOP preparative column. Instrument A dwell volume: ${num(m3State.timing.dwell_volume_mL,3)} mL (saved mock timing).</p>
      <form id="m4-form"><label>Instrument B dwell volume (mL)<input id="m4-dwell" type="number" min="0" max="100" step="any" required></label>
      <p class="field-help">Enter a simulation value explicitly. Real use requires measured system dwell volumes.</p>
      <label>Assumed recovery (%)<input id="m4-recovery" type="number" min="0.001" max="100" step="any" value="${Number(((m4Data.defaults?.recovery_fraction??0.8)*100).toPrecision(6))}" required></label>
      <p class="field-help">The preparative reference load and injection-volume limit come directly from the method dictionary. The first B injection uses 1% of the reference load; recovery remains a planning estimate.</p>
      <button class="primary" type="submit">Calculate preparative plan</button></form><div id="m4-preview"></div>`:
      '<p>Complete the current M3 session before calculating another plan. Earlier plans remain available below.</p>'}
    <p id="m4-message" role="status"></p><button id="m4-export" class="secondary">Export plan and evidence ↓</button>
    ${old.length?`<details><summary>Earlier plans (${old.length})</summary>${old.map(p=>`<details><summary>${esc(p.id)} · ${esc(p.source.session_id)} · ${esc(p.status)}</summary>${m4PlanSummary(p)}</details>`).join('')}</details>`:''}
    ${saved?.status==='ready'?'<button id="open-m5" class="primary">Continue to M5 · mock prep and purity →</button>':''}`;
  $('#open-m5')?.addEventListener('click',openM5);
  $('#m4-export').addEventListener('click',()=>{window.location.href=`/api/samples/${sample.id}/export`;});
  $('#m4-form')?.addEventListener('input',()=>{m4Preview=null;$('#m4-preview').innerHTML='';});
  $('#m4-form')?.addEventListener('submit',async e=>{
    e.preventDefault();const form=e.currentTarget;
    const payload={expected_revision:sample.revision,prep_dwell_mL:Number($('#m4-dwell').value),recovery_fraction:Number($('#m4-recovery').value)/100};
    for(const el of form.elements)el.disabled=true;
    $('#m4-message').textContent='Calculating…';
    try{
      const result=await api(`/samples/${sid}/m4/preview`,'POST',payload);
      if(sample?.id!==sid || step!==5 || epoch!==m4RenderEpoch)return;
      m4Preview=result;
      $('#m4-preview').innerHTML=m4PlanSummary(m4Preview)+`<label class="checkbox-row"><input type="checkbox" id="m4-accept">I reviewed the simulation inputs, provisional assumptions and calculation.</label><button id="m4-save" class="primary" disabled>${m4Preview.status==='ready'?'Save preparative plan':'Record E09 and request manual review'}</button>`;
      $('#m4-accept').addEventListener('change',()=>{$('#m4-save').disabled=!$('#m4-accept').checked;});
      $('#m4-save').addEventListener('click',async()=>{
        const button=$('#m4-save');button.disabled=true;
        for(const el of form.elements)el.disabled=true;
        $('#m4-accept').disabled=true;
        try{
          const result=await api(`/samples/${sid}/m4/save`,'POST',{...payload,accepted_assumptions:true});
          if(sample?.id!==sid || step!==5 || epoch!==m4RenderEpoch)return;
          m4Data=result;sample=m4Data.sample;m4Preview=null;renderM4();go(5);
          $('#m4-message').textContent='Decision saved. No instrument run was submitted.';
        }catch(err){if(sample?.id===sid && step===5 && epoch===m4RenderEpoch){$('#m4-message').textContent=err.message;button.disabled=false;$('#m4-accept').disabled=false;}}
        finally{for(const el of form.elements)el.disabled=false;}
      });
      $('#m4-message').textContent='Review the calculated plan before saving.';
    }catch(err){if(sample?.id===sid && step===5 && epoch===m4RenderEpoch)$('#m4-message').textContent=err.message;}
    finally{for(const el of form.elements)el.disabled=false;}
  });
}
