// Shared, read-only trial history. Later modules supply the same row contract.
// Keep workflow decisions in their module; this renderer never changes readiness.
function renderTrialHistory(rows, title='Trial history') {
  const wavelength = method => {
    const values=method.detection?.uv_nm;
    return Array.isArray(values)&&values.length?values.map(v=>`${v} nm`).join(', '):'Not recorded';
  };
  const gradient = method => (method.gradient||[]).map(p=>`${num(p.t_min)} min: ${num(p.B_pct)}% B`).join(' → ');
  return `<section class="trial-history" aria-label="${esc(title)}"><h3>${esc(title)}</h3><p class="field-help">Recommendations and their instrument results, oldest first. Earlier sessions are retained. Unrun recommendations have no measured result.</p>${rows.length?`<div class="peak-table-scroll"><table class="property-table"><thead><tr><th scope="col">Trial</th><th scope="col">Recommended method</th><th scope="col">Instrument result</th><th scope="col">Outcome</th></tr></thead><tbody>${rows.map((r,i)=>`<tr><th scope="row">${i+1}<small>${esc(r.session_label)}</small><small>${esc(r.run_id||'Not submitted')}</small></th><td><strong>${esc(r.method.column_id)} · ${esc(r.method.column?.name)}</strong><small>${esc(r.method.mobile_phase_id)} · ${esc(r.phase_name||'')}</small><small>${esc(r.run_kind)}${r.load_mg==null?'':` · load ${num(r.load_mg,4)} mg`} · injection ${num(r.injection_uL)} µL</small><small>UV wavelength: ${esc(wavelength(r.method))}</small><details><summary>Method details</summary><p>${num(r.method.column?.id_mm)} × ${num(r.method.column?.length_mm)} mm · ${num(r.method.column?.particle_um)} µm<br>${num(r.method.flow_mL_min)} mL/min · ${num(r.method.column_temp_C)} °C<br>UV wavelength: ${esc(wavelength(r.method))}</p><p>${esc(gradient(r.method))}</p>${r.phase_a?`<p>A: ${esc(r.phase_a)}<br>B: ${esc(r.phase_b)}</p>`:''}</details></td><td>${esc(r.result_summary)}${r.scenario?`<small>Mock: ${esc(r.scenario)}</small>`:''}</td><td><strong>${esc(r.outcome)}</strong>${r.reason?`<small>${esc(r.reason)}</small>`:''}</td></tr>`).join('')}</tbody></table></div>`:'<p class="field-help">No methods recommended yet.</p>'}</section>`;
}

// Project existing persisted records; no new audit events or instrument requests.
function m3TrialRows(record, session, dictionary) {
  if(!session)return [];
  const evaluated=new Map(), requests=new Map();
  let pending=null, submittedRunId=null;
  for(const d of record.decisions||[]){
    if(d.module!=='M3')continue;
    if(d.next_action==='CONFIRM_LOAD_A')pending=d.output.request;
    if(d.next_action==='SUBMIT_MOCK_A'){
      submittedRunId=d.output.run_id;
      if(pending)requests.set(submittedRunId,pending);
    }
    if(d.output?.run){
      // Older audit records lack submitted_run_id. The preceding submission
      // remains authoritative even when the returned run ID belongs elsewhere.
      const rid=d.output.submitted_run_id||submittedRunId||d.output.run.run_id;
      evaluated.set(rid,{run:d.output.run,verdict:d.output.verdict});
    }
  }
  const rows=[];
  const sessions=[...(session.previous_sessions||[]),session];
  const outcomes={ready_m4:'Passed · M4 handoff ready',verify:'Focused verification required',halve:'Retry with reduced gradient slope',switch:'Next condition recommended',reinject:'Reinjection required',dilute:'Lower injection required',wash:'Wash diagnosis required',escalate:'Manual review required'};
  sessions.forEach((s,group)=>{
    const archived=s.id!==session.id;
    const add=(req,run,verdict,status,submittedId)=>{
      const phase=dictionary?.mobile_phases?.find(p=>p.id===req.method.mobile_phase_id);
      const rejected=verdict?.rule==='M3_METHOD_MISMATCH';
      const result=rejected?null:run?.result, target=result?.target_peak;
      const peak=result?.peak_tables?.find(t=>t.channel===target?.channel)?.peaks.find(p=>p.peak_no===target.peak_no);
      let summary=status==='not_run'?'Not run':status==='dispatching'?'Submission pending':status==='running'?'Awaiting instrument result':status==='failed'?'Instrument failed; no accepted measurements':status==='cancelled'?'Run cancelled; no accepted measurements':'No peak table returned';
      if(result){
        if(peak)summary=`${target.channel}: RT ${num(peak.rt_min)} min · height ${num(peak.height_mAU)} mAU · tailing ${num(peak.tailing)} (${peak.tailing_type||'unspecified'}) · Rs ${num(peak.rs_prev)} / ${num(peak.rs_next)}`;
        else summary=result.peak_tables?.some(t=>t.peaks.length)?'Peaks returned; no target label in instrument summary':(result.executed_method?.detection?.target_basis==='largest_uv_area'?'No UV peak at the selected wavelength':`No target UV peak; MS ${result.eic?.some(e=>e.found)?'signal found':'target not found'}`);
      }
      if(verdict?.rule==='M3_METHOD_MISMATCH')summary='Returned run/method mismatch; data not accepted for this recommendation.';
      rows.push({session_label:`Session ${group+1}${archived?' · archived':''}`,run_id:submittedId||run?.run_id,method:req.method,run_kind:req.run_kind,injection_uL:req.injection_uL,scenario:req.scenario,phase_name:phase?.name,phase_a:phase?.a,phase_b:phase?.b,result_summary:summary,
        outcome:verdict?outcomes[verdict.action]||verdict.action:status==='not_run'?(archived?'Not run · session restarted':'Recommended · not run'):status==='dispatching'?'Submitting':'In progress',reason:verdict?`${verdict.rule}: ${verdict.reason}`:run?.error?.message});
    };
    for(const rid of s.runs||[]){
      const done=evaluated.get(rid) || (s.last_run?.run_id===rid?{run:s.last_run,verdict:s.last_decision}:null);
      if(done)add(requests.get(rid)||done.run.request,done.run,done.verdict,done.run.status,rid);
      else if(rid===s.active_run && s.pending_request){
        // Mismatched response IDs must not be presented as accepted measurements.
        const mismatch=s.last_decision?.rule==='M3_METHOD_MISMATCH';
        add(s.pending_request,{run_id:rid},mismatch?s.last_decision:null,'running');
      }
    }
    if(s.status==='dispatching')add(s.pending_request,null,null,'dispatching');
    if(s.status==='awaiting_load')add({method:s.method,run_kind:s.context.run_kind,injection_uL:s.context.injection_uL},null,null,'not_run');
  });
  return rows;
}
