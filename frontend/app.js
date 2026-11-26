const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const form = $('#registration-form');
let m3View='result', m3PollTimer=null, m3PollEpoch=0, m3PollFailures=0, m3ActionBusy=false;
let propertyDirty = false;
let sample = null, imageId = '', dirty = false, busy = false, step = 0, m2Preview = null, activeConfigId = null;
const field = name => form.elements.namedItem(name);
const num = (value, digits = 2) => value == null ? '—' : Number(value).toFixed(digits);
const humanTime = value => new Date(value).toLocaleString();
const icon = ok => ok ? '✓' : '○';

for (const kind of ['acid', 'base', 'heat', 'light']) {
  $('#stability-fields').insertAdjacentHTML('beforeend', `<label>${kind[0].toUpperCase() + kind.slice(1)}<select name="stability_${kind}"><option value="unknown">Unknown</option><option value="stable">Stable</option><option value="sensitive">Sensitive</option></select></label>`);
}

async function api(path, method = 'GET', body) {
  const options = {method, cache:'no-store'};
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) { options.headers = {'Content-Type': 'application/json'}; options.body = JSON.stringify(body); }
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    let text = 'The request could not be completed.';
    try {
      const data = await response.json();
      text = typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(d => `${d.loc?.slice(1).join('.')}: ${d.msg}`).join('; ') : text;
    } catch (_) { /* Keep a readable message for non-JSON failures. */ }
    throw new Error(text);
  }
  return response.json();
}

function notice(message, error = false) {
  $('#notice').textContent = message;
  $('#notice').className = error ? 'error' : '';
  $('#notice').hidden = !message;
}

async function perform(label, callback) {
  if (busy) return;
  busy = true; notice(''); refreshActions();
  const oldText = $('#primary-button').innerHTML;
  $('#primary-button').textContent = label;
  // Prevent changes while uploads, resolutions or calculations are in flight.
  for (const item of document.querySelectorAll('input,textarea,select,button,summary')) {
    item.dataset.wasDisabled = item.disabled ? '1' : '0';
    item.disabled = true;
  }
  try { await callback(); }
  catch (error) { notice(error.message || 'Something went wrong. Please retry.', true); }
  finally {
    busy = false;
    for (const item of document.querySelectorAll('[data-was-disabled]')) { item.disabled = item.dataset.wasDisabled === '1'; delete item.dataset.wasDisabled; }
    $('#primary-button').innerHTML = oldText;
    refresh();
  }
}

function reset() {
  stopM5Polling();stopM3Polling();m3PollFailures=0;
  sample = null; imageId = ''; dirty = false; step = 0; m2Preview = null;
  form.reset();
  for (const item of form.elements) item.disabled = false;
  field('task_name').value = `Purification-${new Date().toLocaleDateString('en-CA')}-${new Date().toTimeString().slice(0,5).replace(':','')}`;
  field('salt_form').value = 'Free form'; field('solvent').value = 'DMSO'; field('target_purity_pct').value = '95';
  localStorage.removeItem('purification_sample');
  $('#correction-details').open = false;
  notice(''); renderUpload(); refresh();
}

function payload() {
  const numeric = name => field(name).value === '' ? null : Number(field(name).value);
  return {
    task_name: field('task_name').value, salt_form: field('salt_form').value,
    crude_mg: numeric('crude_mg'), solvent: field('solvent').value, conc_mg_mL: numeric('conc_mg_mL'),
    target_purity_pct: numeric('target_purity_pct'), deliver_mg: numeric('deliver_mg'), notes: field('notes').value,
    stability: Object.fromEntries(['acid','base','heat','light'].map(k => [k, field(`stability_${k}`).value])),
    inputs: {smiles: field('smiles').value.trim(), name: field('name').value.trim(), cas: field('cas').value.trim(),
      ...(imageId ? {ocr_provider: field('ocr_provider').value} : {}), image_id: imageId, image_correction: field('image_correction').value.trim(), image_correction_reason: field('image_correction_reason').value.trim(),
      molecular_weight: numeric('molecular_weight'), mass_basis: field('mass_basis').value}
  };
}

function markDirty() { dirty = true; notice(''); refreshActions(); refreshSidebar(); }
form.addEventListener('input', markDirty);
form.addEventListener('change', markDirty);
form.addEventListener('submit', event => event.preventDefault());

function loadIntoForm(value) {
  sample = value; dirty = false; m2Preview = null;
  const data = value.registration;
  field('ocr_provider').value = data.inputs.ocr_provider || 'gemini';
  for (const [key, val] of Object.entries(data)) if (field(key)) field(key).value = val ?? '';
  for (const [key, val] of Object.entries(data.inputs)) if (field(key)) field(key).value = val ?? '';
  for (const [key, val] of Object.entries(data.stability)) field(`stability_${key}`).value = val;
  imageId = data.inputs.image_id || '';
  localStorage.setItem('purification_sample', sample.id);
  renderUpload();
}

async function save() {
  if (sample && !dirty) return true;
  if (!form.reportValidity()) { step = 0; return false; }
  const data = payload();
  if (data.inputs.image_correction) {
    const missingImage = !imageId;
    const missingReason = !data.inputs.image_correction_reason;
    if (missingImage || missingReason) {
      $('#correction-details').open = true;
      (missingImage ? $('#image-file') : field('image_correction_reason')).focus();
      throw new Error(missingImage
        ? 'Attach the original structure image before using an image transcription. For SMILES-only entry, use Structure SMILES instead.'
        : 'Enter a correction reason below the transcribed SMILES, for example: “Gemini returned invalid SMILES; manually transcribed from the image.”');
    }
  }
  if (data.deliver_mg > data.crude_mg) throw new Error('Delivery amount cannot exceed crude loading amount.');
  const result = sample ? await api(`/samples/${sample.id}`, 'PUT', {...data, expected_revision: sample.revision}) : await api('/samples', 'POST', data);
  loadIntoForm(result);
  return true;
}

function renderUpload() {
  $('#uploaded-image').hidden = !imageId;
  $('#uploaded-image').innerHTML = imageId ? `<img src="/api/images/${esc(imageId)}" alt="Uploaded target structure"><div><strong>Structure image attached</strong><br><small>Original retained for review</small></div><button type="button" class="quiet" id="remove-image">Remove</button>` : '';
  $('#remove-image')?.addEventListener('click', () => { imageId = ''; field('image_correction').value = ''; field('image_correction_reason').value = ''; renderUpload(); markDirty(); });
}

async function upload(file) {
  if (!file || busy || Boolean(sample?.compound)) return;
  await perform('Uploading image…', async () => {
    const body = new FormData(); body.append('file', file);
    const data = await api('/images', 'POST', body);
    imageId = data.image_id; field('image_correction').value = ''; field('image_correction_reason').value = '';
    dirty = true; renderUpload(); notice('Image attached. Resolve the inputs to check consistency.');
  });
  $('#image-file').value = '';
}
$('#image-file').addEventListener('change', e => upload(e.target.files[0]));
$('#drop-zone').addEventListener('dragover', e => { e.preventDefault(); $('#drop-zone').classList.add('dragging'); });
$('#drop-zone').addEventListener('dragleave', () => $('#drop-zone').classList.remove('dragging'));
$('#drop-zone').addEventListener('drop', e => { e.preventDefault(); $('#drop-zone').classList.remove('dragging'); upload(e.dataTransfer.files[0]); });
document.addEventListener('paste', e => {
  if (step !== 0 || busy) return;
  const image = [...(e.clipboardData?.items || [])].find(i => i.type.startsWith('image/'));
  if (image) { e.preventDefault(); upload(image.getAsFile()); }
});

function renderReview() {
  const r = sample?.resolution;
  if (!r) { $('#review-panel').innerHTML = ''; return; }
  const confirmed = Boolean(sample.compound);
  $('#review-panel').innerHTML = `
    ${!r.consistent ? '<div class="error-banner"><strong>Inputs need attention.</strong> See the specific checks below. Correct unresolved inputs or retry a failed service in Sample details.</div>' : ''}
    <section class="card"><div class="card-heading"><div><span class="section-number">01</span><h2>Review the resolved structure</h2></div><span class="pill ${r.consistent ? 'green' : 'red'}">${r.consistent ? 'Inputs consistent' : 'E01 · Needs attention'}</span></div>
      <p class="field-help">Check atoms, bonds, stereochemistry, and salt removal as needed. Conflicting or unresolved inputs must be corrected before continuing.</p>
      ${r.svg ? `<div class="molecule">${r.svg}</div><label>Canonical free-parent SMILES</label><div class="smiles-output">${esc(r.parent_smiles)}</div>` : ''}
      ${imageId ? `<div class="source-images"><div><p>Original image · compare visually</p><img src="/api/images/${esc(imageId)}" alt="Original structure for comparison"></div></div>` : ''}
      ${r.evidence.length > 1 ? `<details><summary>Compare all resolved structures</summary>${r.evidence.map(e => `<h3>${esc(e.type.toUpperCase())} · ${esc(e.source)}</h3><div class="molecule">${e.svg}</div><div class="smiles-output">${esc(e.parent_smiles)}</div>`).join('')}</details>` : ''}
      ${r.warnings.map(w => `<div class="warning">${esc(w)}</div>`).join('')}
    </section>
    <section class="card"><div class="card-heading"><div><span class="section-number">02</span><h2>Consistency checks</h2></div></div>${r.checks.map(c => `<div class="review-check ${c.status === 'pass' ? '' : 'fail'}"><span class="check-symbol">${c.status === 'pass' ? '✓' : '!'}</span><div>${esc(c.message)}</div></div>`).join('')}</section>
    <p class="field-help">Continue to calculate properties once all supplied inputs resolve consistently. No separate structure approval is required.</p>`;
}

function metric(title, value, unit) { return `<div class="metric"><small>${title}</small><strong>${esc(value)}</strong><span>${unit}</span></div>`; }

function editableValue(value, key, label) {
  const limits = key==='aromatic_rings' ? 'min="0" step="1"' : key==='tpsa' ? 'min="0" step="any"' : `min="-30" max="${key.startsWith('pka_')?40:30}" step="any"`;
  return `<span data-property-value><span data-property-display>${num(value)}</span> ${sample.state==='STRUCTURE_CONFIRMED' ? `<button type="button" class="property-edit-button" data-edit-property aria-label="Edit ${esc(label)}" title="Edit ${esc(label)}"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m16 3 5 5M3 21l5-1L21 7a2.1 2.1 0 0 0-5-5L3 15z"/></svg></button><input data-property-input="${key}" aria-label="${esc(label)}" type="number" ${limits} value="${esc(value)}" required hidden>` : ''}</span>`;
}
function editableMetric(title, value, unit, key) {
  return `<div class="metric"><small>${title}</small><strong>${editableValue(value,key,title)}</strong><span>${unit}</span></div>`;
}

function renderProperties() {
  const p = sample?.properties;
  if (!p) { $('#properties-panel').innerHTML = ''; return; }
  propertyDirty = false;
  const sites = p.pka_sites;
  const importTemplate = {parent_smiles: p.parent_smiles, engine_name: '', engine_version: '', source_reference: '', entered_by: '', all_sites_reviewed: true,
    pka_sites: (sites || []).map(s => ({type:s.type,value:s.value,label:s.label})), logd_ph2_0: p.logd_ph2_0, logd_ph10_5: p.logd_ph10_5};
  $('#properties-panel').innerHTML = `
    ${p.ready_for_m2 ? '<div class="success-banner"><strong>M1 complete.</strong> The reviewed property set is ready for M2 first-condition selection.</div>' : `<div class="warning"><strong>${p.status === 'estimated_review_required' ? 'Review the estimates before handoff.' : 'Property review is still required.'}</strong> ${p.logd_ph2_0 == null ? 'Import pKa/logD values from a documented calculator or measured source to complete the profile.' : 'The logD values below use a monoprotic approximation. Accept them explicitly or import reviewed values.'}</div>`}
    <div class="m2-handoff"><p>M2 uses this saved property set directly; no export or upload is needed. Complete and approve the property profile below to unlock M2.</p><button id="open-m2" class="primary">Review first conditions →</button></div>
    <section class="card"><div class="card-heading"><div><span class="section-number">01</span><h2>Compound profile</h2></div><span class="pill ${p.ready_for_m2 ? 'green' : 'amber'}">${p.ready_for_m2 ? 'Reviewed' : 'Review required'}</span></div>
      <div class="molecule">${sample.resolution.svg}</div><div class="smiles-output">${esc(p.parent_smiles)}</div>
      <div class="metrics">${metric('Molecular formula',p.formula,'Free parent')}${metric('Molecular weight',num(p.molecular_weight,3),'Da · average')}${metric('Monoisotopic mass',num(p.mono_mass,5),'Da')}${editableMetric('TPSA',p.tpsa,'Å²','tpsa')}${editableMetric('Aromatic rings',p.aromatic_rings,'RDKit ring count','aromatic_rings')}${editableMetric('logP',p.logp,'RDKit Crippen estimate','logp')}</div>
      <p class="property-meta">Calculated with ${esc(p.engine.name)} ${esc(p.engine.version)} · ${esc(humanTime(p.calculated_at || sample.compound.confirmed_at))}</p>
    </section>
    <section class="card"><div class="card-heading"><div><span class="section-number">02</span><h2>Ionization & lipophilicity</h2></div><span class="pill purple">${esc(p.pka_engine?.name || 'Pending')}</span></div>
      <div class="field-pair">${editableMetric('logD at pH 2.0',p.logd_ph2_0,p.logd_ph2_0 == null ? 'Not estimated · review required' : ['Reviewed external values','User-reviewed values'].includes(p.logd_method) ? 'Reviewed value' : 'Estimated · acidic line','logd_ph2_0')}${editableMetric('logD at pH 10.5',p.logd_ph10_5,p.logd_ph10_5 == null ? 'Not estimated · review required' : ['Reviewed external values','User-reviewed values'].includes(p.logd_method) ? 'Reviewed value' : 'Estimated · basic line','logd_ph10_5')}</div>
      <table class="property-table"><thead><tr><th>Ionizable site</th><th>Type</th><th>pKa</th></tr></thead><tbody>${sites?.length ? sites.map((s,i) => `<tr><td>${esc(s.label)}</td><td>${esc(s.type)}</td><td>${editableValue(s.value,`pka_${i}`,`pKa · ${s.label}`)}</td></tr>`).join('') : `<tr><td colspan="3">${sites ? 'No ionizable sites detected by this calculator; review coverage.' : 'pKa prediction unavailable.'}</td></tr>`}</tbody></table>
      <p class="property-meta">Strongest acid: ${num(p.strongest_acid_pka)} &nbsp; · &nbsp; Strongest base: ${num(p.strongest_base_pka)}<br>${esc(p.logd_method || 'logD not calculated')}<br>${esc(p.pka_engine ? `pKa model: ${p.pka_engine.name} · ${p.pka_engine.version}` : '')}</p>
      ${p.warnings.map(w => `<div class="warning">${esc(w)}</div>`).join('')}
      ${p.status === 'estimated_review_required' ? `<label class="confirmation"><input type="checkbox" id="estimate-checkbox"><span>I have reviewed the calculator assumptions and accept these estimates for first-condition selection.</span></label><p class="field-help">Checking this box saves your approval and unlocks M2.</p>` : ''}
      <div id="property-edit-actions" hidden><p class="field-help">Review your changes before saving. Changing pKa does not recalculate logD; check both logD values. Original calculations remain in history.</p><button id="save-property-edits" class="primary">Save & approve changes</button> <button id="cancel-property-edits" class="secondary">Cancel changes</button></div>
      <details><summary>Import or enter reviewed pKa / logD values</summary><p class="field-help">Supply this JSON contract from ACD, ChemAxon, another documented calculator, or measured data. Enter the exact confirmed free-parent SMILES, source/version and reviewer. An empty pKa list means you reviewed all sites and found none.</p><label>Property import (JSON)<textarea id="property-json" rows="14" spellcheck="false">${esc(JSON.stringify(importTemplate,null,2))}</textarea></label><label>Load a JSON file<input id="property-file" type="file" accept="application/json,.json"></label><button id="import-properties" class="secondary">Validate & import properties</button></details>
    </section>
    <section class="card"><div class="card-heading"><div><span class="section-number">03</span><h2>Target ions</h2></div><span class="pill">Theoretical</span></div><table class="property-table"><thead><tr><th>Adduct</th><th>m/z</th><th>Polarity</th></tr></thead><tbody>${p.target_ions.map(i => `<tr><td>${esc(i.adduct)}</td><td>${num(i.mz,5)}</td><td>${i.polarity === 'pos' ? 'Positive' : 'Negative'}</td></tr>`).join('') || '<tr><td colspan="3">Manual review required for this charged parent.</td></tr>'}</tbody></table></section>
    <section class="card"><div class="card-heading"><div><span class="section-number">04</span><h2>Characteristic functional groups</h2></div><span class="pill">Informational only</span></div>
      <p class="field-help">Identified on the confirmed free parent using syn_chemist. This information does not affect separation conditions. Counts are SMARTS matches; overlapping categories must not be added together.</p>
      ${p.functional_group_analysis ? `<table class="property-table"><thead><tr><th>Functional group / rule</th><th>Match count</th></tr></thead><tbody>${p.functional_group_analysis.groups.map(g=>`<tr><td>${esc(g.name.replaceAll('_',' '))}</td><td>${esc(g.count)}</td></tr>`).join('') || '<tr><td colspan="2">No matches in the current rule library; this does not mean no functional groups are present.</td></tr>'}</tbody></table><p class="property-meta">RDKit ${esc(p.functional_group_analysis.rdkit_version)} · Rules ${esc(p.functional_group_analysis.rules_sha256.slice(0,12))}<br>The upstream rules are a limited, overlapping inventory. For example, the broad ketone rule also matches some other carbonyl groups and can count multiple matches around one carbonyl.</p>` : '<p class="warning">This historical property record predates functional-group analysis. Create and confirm a new sample to calculate it; the saved historical record remains unchanged.</p>'}
    </section>
    `;
  $('#open-m2')?.addEventListener('click', openM2);
  $('#estimate-checkbox')?.addEventListener('change', async event => {
    const checkbox = event.currentTarget;
    if (!checkbox.checked || busy) return;
    await perform('Saving review…', async () => {
      sample = await api(`/samples/${sample.id}/properties/accept`, 'POST', {expected_revision:sample.revision,resolution_id:sample.resolution.id,reviewed_structure:true});
      renderProperties(); notice('Property estimates accepted. M1 output is ready for M2.');
    });
    // On failure, leave approval unchecked so a retry is explicit.
    if ($('#estimate-checkbox')) $('#estimate-checkbox').checked = false;
  });
  $('#properties-panel').querySelectorAll('[data-edit-property]').forEach(button => button.addEventListener('click', () => {
    const wrapper = button.closest('[data-property-value]');
    wrapper.querySelector('[data-property-display]').hidden = true;
    button.hidden = true;
    const input = wrapper.querySelector('input'); input.hidden = false; input.focus();
    propertyDirty = true;
    $('#property-edit-actions').hidden = false;
    const approval = $('#estimate-checkbox');
    if(approval) { approval.checked = false; approval.disabled = true; }
    refreshActions();
  }));
  $('#cancel-property-edits').addEventListener('click', () => { renderProperties(); refreshActions(); });
  $('#save-property-edits').addEventListener('click', () => {
    const values = Object.fromEntries(['logd_ph2_0','logd_ph10_5','tpsa','logp','aromatic_rings'].map(k=>[k,p[k]]));
    values.pka_sites = (sites || []).map(s=>({type:s.type,label:s.label,value:s.value}));
    for(const input of $('#properties-panel').querySelectorAll('[data-property-input]')) {
      if(input.hidden) continue;
      if(!input.reportValidity()) return;
      const key = input.dataset.propertyInput, value = Number(input.value);
      if(key.startsWith('pka_')) values.pka_sites[Number(key.slice(4))].value = value;
      else values[key] = value;
    }
    if(values.logd_ph2_0 == null || values.logd_ph10_5 == null) { notice('Enter both logD values (pH 2.0 and pH 10.5) before saving; neither was estimated for this compound.', true); return; }
    perform('Saving reviewed changes…', async () => {
      sample = await api(`/samples/${sample.id}/properties/review`, 'POST', {...values,expected_revision:sample.revision,property_set_id:p.id,all_sites_reviewed:true});
      renderProperties(); notice('Reviewed changes saved. Continue to M2.');
    });
  });
  $('#property-file')?.addEventListener('change', async e => { const f=e.target.files[0]; if(f) $('#property-json').value=await f.text(); });
  $('#import-properties')?.addEventListener('click', () => perform('Importing properties…', async () => {
    let data; try { data = JSON.parse($('#property-json').value); } catch (_) { throw new Error('The property import is not valid JSON.'); }
    sample = await api(`/samples/${sample.id}/properties/import`, 'POST', {...data,expected_revision:sample.revision});
    renderProperties(); notice('Reviewed property values saved with source and reviewer.');
  }));
}

function refreshSidebar() {
  const consistent = sample?.resolution?.consistent && !dirty;
  const confirmed = Boolean(sample?.compound);
  const ready = sample?.properties?.ready_for_m2;
  const states = {'input':!!sample && !dirty,'check':consistent,'confirm':confirmed,'props':ready};
  for (const [key, value] of Object.entries(states)) { $(`#progress-${key}`).textContent=icon(value); $(`#progress-${key}`).className=value?'complete':''; }
  $('#sample-id').textContent=sample ? `${sample.id} · revision ${sample.revision}` : 'Not saved yet';
  $('#status-title').textContent=ready?'Ready for first conditions':confirmed?'Structure confirmed':consistent?'Ready for your review':sample?.resolution && !dirty?'Check your inputs':'Start with your sample';
  $('#status-copy').textContent=ready?'M1 is complete. Continue to first conditions; no export is required.':confirmed?'Review the property profile and its calculation assumptions.':consistent?'All supplied inputs agree. Visually confirm the target to calculate properties.':sample?.resolution && !dirty?'At least one input could not be resolved or does not match.':'Provide a structure, name, CAS number, or image to begin.';
  $('#status-icon').textContent=ready?'✓':confirmed?'◇':consistent?'✓':'⌁';
}

function refreshActions() {
  const confirmed=Boolean(sample?.compound);
  $('#save-state').innerHTML=`<span class="save-dot"></span> ${esc(sample ? dirty ? 'Unsaved changes · checks will run again' : `${sample.id} · Saved locally` : 'Unsaved registration')}`;
  $('#save-button').hidden=step!==0 || confirmed;
  $('#save-button').disabled=busy;
  $('#back-button').hidden=step===0;
  $('#back-button').textContent=step===8?'← Evaluation':step===7?'← Prep & purity':step===6?'← Method transfer':step===5?'← Analytical screening':step===4?'← First conditions':step===3?'← Property profile':step===2?'← Structure review':'← Back to details';
  $('#back-button').disabled=busy;
  $('#export-record').hidden=step<2;
  $('#export-record').disabled=busy || !sample;
  $('#nav-m2').disabled=busy || !canEnterM2();
  $('#nav-m3').disabled=busy || !sample?.condition;
  $('#nav-m6').disabled=busy || !sample?.decisions?.some(d=>d.module==='M5');
  $('#nav-m7').disabled=$('#nav-m6').disabled;
  $('#nav-m5').disabled=busy || !sample?.decisions?.some(d=>d.module==='M4' && d.output.status==='ready');
  $('#nav-m4').disabled=busy || (sample?.state!=='PREP_PLANNED' && !sample?.decisions?.some(d=>d.module==='M4'));
  if($('#open-m2')) $('#open-m2').disabled=busy || !canEnterM2();
  const primary=$('#primary-button');
  primary.hidden=step>=5;
  primary.innerHTML=step===4?'Calculate M4 method →':step===3?(sample?.condition?'Continue to M3 →':m2Locked()?'Manual review required':'Save first-condition decision →'):step===0?(confirmed?'View structure <span>→</span>':'Resolve & review <span>→</span>'):step===1?(confirmed?'View properties <span>→</span>':'Calculate properties <span>→</span>'):'Continue to M2 <span>→</span>';
  primary.disabled=busy || (step===3 && m2Locked() && !sample?.condition) || (step===4 && m3State?.status!=='ready_m4') || (step===2 && !canEnterM2()) || (step===3 && !m2Locked() && (!m2Preview || !['ready'].includes(m2Preview.status) && m2Preview.error_code!=='M2_NO_ALLOWED_LINE')) || (step===1 && !confirmed && (!sample?.resolution?.consistent || dirty));
  document.querySelectorAll('[data-step]').forEach(button=>{
    const n=Number(button.dataset.step); button.className=`step ${n===step?'active':n<step?'done':''}`;
    button.disabled=busy || (n===1 && (!sample?.resolution || dirty)) || (n>=2 && !confirmed) || (n===3 && !canEnterM2());
  });
}

function refresh() {
  $('.page-heading h1').textContent=step===8?'Production and delivery':step===7?'Evaluation and optimization':step===6?'Prep and fraction purity':step===4?'Analytical screening':step===5?'Preparative method transfer':'Sample registration';
  $('.page-heading .eyebrow').textContent=step===8?'M07 / PRODUCTION & DELIVERY':step===7?'M06 / EVALUATION & OPTIMIZATION':step===6?'M05 / INSTRUMENTS B + C':step===4?'M03 / INSTRUMENT A':step===5?'M04 / METHOD TRANSFER':'M01 / EXPERIMENT SETUP';
  $('.page-heading .subtitle').textContent=step>=7?'Review recovery, qualify the load and track simulated delivery.':step===6?'Collect fractions, track tubes and review purity evidence.':step===4?'Review measured results and the next recommended action.':step===5?'Scale the qualified analytical method and estimate material requirements.':'A clear starting point for your next purification.';
  $('.stepper').hidden=step>=4;
  $('.workflow-tabs').hidden=step>=4;
  $('#example-button').hidden=step>=4;
  $('#clear-button').hidden=step>=3;

  $('#registration-panel').hidden=step!==0; $('#review-panel').hidden=step!==1; $('#properties-panel').hidden=step!==2;
  $('#m2-panel').hidden=step!==3;
  $('#m6-panel').hidden=step<7; $('#nav-m6').classList.toggle('active',step===7); $('#nav-m7').classList.toggle('active',step===8);
  $('#m3-panel').hidden=step!==4; $('#m4-panel').hidden=step!==5; $('#m5-panel').hidden=step!==6; $('#nav-m5').classList.toggle('active',step===6);
  $('#nav-m3').classList.toggle('active',step===4); $('#nav-m4').classList.toggle('active',step===5);
  $('#nav-m1').classList.toggle('active',step<3); $('#nav-m2').classList.toggle('active',step===3);
  const confirmed=Boolean(sample?.compound);
  for(const item of form.elements) item.disabled=busy || confirmed;
  $('#remove-image') && ($('#remove-image').disabled=busy || confirmed);
  $('#example-button').disabled=busy;
  $('#clear-button').disabled=busy;
  $('#new-button').disabled=busy;
  refreshActions(); refreshSidebar();
  if(step>=4){
    $('#status-title').textContent=sample?.state==='PREP_PLANNED'?'M3 passed · handoff ready':'M3 screening';
    $('#status-copy').textContent=sample?.state==='PREP_PLANNED'?'Continue to M4 to calculate and save a preparative plan.':'Review Instrument A results. Previous steps remain accessible; returning does not reset or resubmit runs.';
    if(step>=7){$('#status-title').textContent=step===8?'Production and delivery':'Evaluation and optimization';$('#status-copy').textContent=m6Data?.workflow?.reason||'Complete M5 then review the automated planning estimate.';}
    if(step===6){$('#status-title').textContent=m5Data?.m5?.status==='complete'?`M5 complete · ${m5ReviewModule(m5Data)} review pending`:'M5 prep and purity';$('#status-copy').textContent=m5Data?.m5?.last_decision?.reason||'Confirm preparation and transfer tasks before instrument submission.';}
    if(step===5 && m4Data?.plan){
      $('#status-title').textContent=m4Data.plan.status==='ready'?'M4 plan saved':'M4 · manual review';
      $('#status-copy').textContent=m4Data.plan.status==='ready'?'Preparative calculation saved. Instrument B has not been started.':m4Data.plan.reason;
    }
  }
}

function canEnterM2(){ return !propertyDirty && Boolean(sample?.properties?.ready_for_m2 && ['reviewed','estimated_reviewed'].includes(sample.properties.status)); }
function go(n) { if(n<7)m6Epoch++; if(n!==6) stopM5Polling(); if(n!==4) stopM3Polling(); if(n===3 && !canEnterM2()) n=2; step=n; refresh(); window.scrollTo({top:0,behavior:'instant'}); }
document.querySelectorAll('[data-step]').forEach(b=>b.addEventListener('click',()=>Number(b.dataset.step)===3?openM2():go(Number(b.dataset.step))));
$('#back-button').addEventListener('click',()=>step===8?openM6(false):step===7?openM5():step===6?openM4():step===5?openM3():step===4?openM2():go(Math.max(0,step-1)));
$('#save-button').addEventListener('click',()=>{
  if(!form.reportValidity())return;
  perform('Saving…',async()=>{if(await save()) notice('Registration saved. Resolve and review the compound to continue.');});
});
$('#export-record').addEventListener('click',()=>{ if(sample && !busy) window.location.href=`/api/samples/${sample.id}/export`; });
$('#primary-button').addEventListener('click',()=>{
  if(step===4){openM4();return;}
  if(step>=5)return;
  if(step===3){
    if(m2Locked()){if(sample?.condition)openM3();return;}
    perform('Saving decision…',async()=>{sample=await api(`/samples/${sample.id}/m2/select`,'POST',{expected_revision:sample.revision,property_set_id:sample.properties.id});m2Preview=sample.m2_decision.output;renderM2();notice(sample.state==='SCREENING'?'First condition selected; solution preparation pending. No instrument run has been submitted.':sample.m2_decision.explanation);});return;
  }
  if(step===2){ openM2(); return; }
  if(step===0 && Boolean(sample?.compound)){go(1);return;}
  if(step===1 && Boolean(sample?.compound)){go(2);return;}
  if(step===0 && !form.reportValidity())return;
  // Capture controls before perform disables them.
  const reviewer=$('#confirmed-by')?.value.trim();
  perform(step===0?'Resolving inputs…':'Calculating properties…',async()=>{
    if(step===0){if(!await save())return;sample=await api(`/samples/${sample.id}/resolve`,'POST',{expected_revision:sample.revision});renderReview();go(1);}
    else {sample=await api(`/samples/${sample.id}/confirm`,'POST',{expected_revision:sample.revision,resolution_id:sample.resolution.id,reviewed_structure:false});renderReview();renderProperties();go(2);}
  });
});
$('#clear-button').addEventListener('click',()=>{
  if(busy)return;
  if(dirty && !confirm('Clear this registration and discard unsaved changes? Saved samples will remain in history.'))return;
  reset();
  notice('Ready for manual input. Default settings restored; saved samples remain in history.');
  field('smiles').focus();
});
$('#new-button').addEventListener('click',()=>{if(dirty && !confirm('Start a new sample and discard unsaved changes?'))return;reset();});
$('#example-button').addEventListener('click',()=>{
  if(dirty && !confirm('Replace unsaved inputs with the aspirin example?'))return;
  reset(); field('task_name').value='Aspirin · example registration';field('smiles').value='CC(=O)Oc1ccccc1C(=O)O';field('crude_mg').value='100';field('conc_mg_mL').value='10';field('deliver_mg').value='20';field('molecular_weight').value='180.16';
  field('notes').value='Example inputs for testing M1. Stability remains unknown.';markDirty();notice('Example loaded. Resolve the structure to run real chemistry checks.');
});
$('#history-button').addEventListener('click',async()=>{
  $('#history-dialog').showModal(); $('#history-list').innerHTML='<p class="empty-state">Loading…</p>';
  try {const records=await api('/samples');$('#history-list').innerHTML=records.map(s=>`<button class="history-entry" data-id="${esc(s.id)}">${esc(s.task_name)}<small>${esc(s.id)} · ${esc(s.state)} · ${esc(humanTime(s.updated_at))}</small></button>`).join('') || '<p class="empty-state">No samples saved yet.</p>';
    document.querySelectorAll('.history-entry').forEach(b=>b.addEventListener('click',async()=>{if(dirty&&!confirm('Open this sample and discard unsaved changes?'))return;$('#history-dialog').close();await perform('Loading sample…',async()=>{loadIntoForm(await api(`/samples/${b.dataset.id}`));renderReview();renderProperties();renderM2();if(sample.decisions.some(d=>['M6','M7'].includes(d.module))) await openM6(); else if(sample.decisions.some(d=>d.module==='M5')) await openM5(); else if(sample.decisions.some(d=>d.module==='M3')) await openM3(); else go(m2Locked()?3:sample.properties?2:sample.resolution?1:0);});}));
  }catch(e){$('#history-list').textContent=e.message;}
});
$('#close-history').addEventListener('click',()=>$('#history-dialog').close());
$('#mobile-history').addEventListener('click',()=>$('#history-button').click());
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});

async function init(){
  const last=localStorage.getItem('purification_sample'); reset();
  try {const health=await api('/health');$('#connection').textContent='● Engine online';$('#connection').className='pill green';
    for(const option of health.capabilities.image_ocr_providers || []) {
      const item = field('ocr_provider').querySelector(`[value="${option.id}"]`);
      if(item) item.textContent = `${option.id} · ${option.model} · ${option.configured ? 'Key configured (connection untested)' : 'API key missing'}`;
    }
    if(last){loadIntoForm(await api(`/samples/${last}`));renderReview();renderProperties();renderM2();if(sample.decisions.some(d=>['M6','M7'].includes(d.module))) await openM6(); else if(sample.decisions.some(d=>d.module==='M5')) await openM5(); else if(sample.decisions.some(d=>d.module==='M3')) await openM3(); else go(m2Locked()?3:sample.properties?2:sample.resolution?1:0);}
  }catch(e){$('#connection').textContent='Engine unavailable';$('#connection').className='pill red';notice(e.message,true);}
}
init();

function m2Locked(){return Boolean(sample?.condition) || sample?.state==='ESCALATED';}
async function openM2(){
  if(!canEnterM2()){notice('Complete property review and approval in Step 3 before entering M2.',true);go(2);return;}
  if(!sample?.compound){notice('Confirm the M1 structure before opening first conditions.',true);return;}
  await perform('Evaluating M2…',async()=>{
    m2Preview=m2Locked()?sample.m2_decision.output:await api(`/samples/${sample.id}/m2/preview`);
    const configs=await api('/configs');
    renderM2(configs);go(3);
  });
}
function renderM2(configs=[]){
  const r=m2Preview || sample?.m2_decision?.output;
  if(!r){$('#m2-panel').innerHTML='';return;}
  const d=r.diagnostics||{}, first=r.first_condition, chosen=m2Locked(), condition=sample?.condition||first;
  $('#m2-panel').innerHTML=`
    <section class="card m2-hero"><p class="eyebrow">M02 / FIRST-CONDITION SELECTION</p>
    <div class="card-heading"><h2>${chosen && condition?'First condition selected':r.status==='ready'?'Your first screening condition':'First conditions need review'}</h2><span class="pill ${r.status==='ready'?'purple':'amber'}">${esc(chosen?sample.state:r.status==='ready'?'Ready to select':r.error_code)}</span></div>
    <p class="m2-explanation">${esc(r.explanation)}</p>
    <div class="metrics">${metric('Mobile-phase line',d.line?`${d.line} · ${r.mobile_phase?.name||''}`:'—',d.line==='M02'?'Basic · pH 10.5':'Acidic · pH 2.0')}${metric('First column',condition?`${condition.column_id} · ${condition.column_name}`:'—',condition?.column_name||(r.error_code==='E02'?'Property approval required':'No eligible condition'))}${metric('Retention risk',d.risk_label||'—',d.risk_rule||'Not evaluated')}</div>
    ${r.status!=='ready'?'<p class="warning">Any diagnostic labels shown above are provisional. There is no actionable first condition until the blocking issue is resolved.</p>':''}
    ${r.error_code==='M2_LEGACY_CONFIG'?'<button id="m2-copy-sample" class="secondary">Copy registration into a new sample</button>':''}
    <p class="property-meta">Bound config: ${esc(sample?.config_id)} · PropertySet: ${esc(sample?.properties?.id)}<br>Rule engine: ${esc(r.engine_version)} · Sample: ${esc(sample?.id)}</p>
    ${!chosen && (r.status==='ready'||r.error_code==='M2_NO_ALLOWED_LINE')?`${r.error_code==='M2_NO_ALLOWED_LINE'?'<p class="warning">Saving this decision escalates the sample for manual review; no column is selected.</p>':''}`:''}
    ${sample?.condition?'<button id="open-m3" class="primary">Continue to M3 · mock Instrument A →</button>':''}
    </section>
    <section class="card"><div class="card-heading"><h2>Why this condition?</h2><span class="pill">${esc((r.rule_ids||[]).join(' · '))}</span></div>
    <table class="property-table"><thead><tr><th>Evidence</th><th>Value / outcome</th></tr></thead><tbody>
    <tr><td>Compound class</td><td>${esc(d.compound_class||'Not evaluated')}</td></tr>
    <tr><td>Chemical preference → selected line</td><td>${esc(d.chemical_line||'—')} → ${esc(d.line||'—')}</td></tr>
    <tr><td>Stability exclusions</td><td>${esc((r.excluded_lines||[]).join(', ')||'None registered')}</td></tr>
    <tr><td>Selected-line logD</td><td>${num(d.selected_logd)} (${esc(d.logd_field||'pending')})</td></tr>
    <tr><td>TPSA / aromatic rings</td><td>${num(d.tpsa)} Å² / ${esc(d.aromatic_rings??'—')}</td></tr></tbody></table>
    ${(r.warnings||[]).map(w=>`<div class="warning">${esc(w)}</div>`).join('')}
    <details><summary>Rule trace and thresholds</summary><pre class="m2-json">${esc(JSON.stringify(r.trace,null,2))}</pre></details></section>
    <section class="card"><div class="card-heading"><h2>Ordered candidates</h2><span class="pill">For a later observed failure</span></div>
    ${(r.candidates||[]).length?`<ol class="candidate-list">${r.candidates.map(c=>`<li><strong>${esc(c.column_id)} · ${esc(c.column_name)}</strong><span>${esc(c.line)} · pH ${esc(c.ph_range.join('–'))} · ${esc(c.rule_id)} · ${esc(c.column_status)}</span></li>`).join('')}</ol>`:`<p class="field-help">${r.status==='ready'?'The SOP defers the candidate order to the M3 failure type for this risk class.':'No actionable candidates while the decision is blocked.'}</p>`}
    </section>
    ${r.mobile_phase?`<section class="card"><h2>Method handoff reference</h2><p class="field-help">${esc(r.mobile_phase.name)} · ${esc(r.mobile_phase.status)}</p><p class="m2-explanation">A: ${esc(r.mobile_phase.a)}<br>B: ${esc(r.mobile_phase.b)}</p><p class="warning">Selection plans screening; it does not submit an instrument run. M3 uses a synthetic Instrument A gateway; no real instrument is connected.</p><details><summary>Screening template</summary><pre class="m2-json">${esc(JSON.stringify(r.method_reference,null,2))}</pre></details></section>`:''}
    ${(sample?.tasks||[]).filter(t=>t.status==='pending' && !(sample.tasks||[]).some(done=>done.type===t.type && done.status==='confirmed')).map(t=>`<section class="card"><h2>Pending · prepare solution</h2><p class="m2-explanation">${esc(t.instructions)}</p><p class="property-meta">${esc(t.id)} · ${esc(t.status)} · Registered: ${esc(t.registered_conc_mg_mL)} mg/mL in ${esc(t.registered_solvent)}</p></section>`).join('')}
    `;
  $('#open-m3')?.addEventListener('click',openM3);
  $('#m2-copy-sample')?.addEventListener('click',()=>{
    const data=structuredClone(sample.registration);reset();
    for(const [k,v] of Object.entries(data))if(field(k))field(k).value=v??'';
    for(const [k,v] of Object.entries(data.inputs))if(field(k))field(k).value=v??'';
    for(const [k,v] of Object.entries(data.stability))field(`stability_${k}`).value=v;
    imageId=data.inputs.image_id||'';field('task_name').value=`${data.task_name.slice(0,125)} · new config`;
    renderUpload();markDirty();notice('Registration copied. Resolve, confirm and review it under the current configuration.');
  });

}
$('#nav-m1').addEventListener('click',()=>go(sample?.properties?2:0));
$('#nav-m2').addEventListener('click',openM2);
let configDraft=null, configPublished=null, configMode='form', ruleCatalog=null;
function showConfigDraft(){
  configPublished=structuredClone(configDraft);activeConfigId=configDraft.config_version_id;
  $('#config-version').textContent=`Active version: ${configDraft.config_version_id}.`;
  $('#config-json').value=JSON.stringify(configDraft,null,2);
  try{$('#config-form').innerHTML=rulesFormHtml(configDraft,ruleCatalog);setConfigMode('form');}
  catch(e){setConfigMode('json');$('#config-message').textContent='This configuration cannot be shown in the guided editor; edit it as JSON.';}
}
function setConfigMode(mode){
  configMode=mode;
  $('#config-form').hidden=mode!=='form';$('#config-json-wrap').hidden=mode!=='json';
  $('#config-mode-form').setAttribute('aria-pressed',String(mode==='form'));$('#config-mode-json').setAttribute('aria-pressed',String(mode==='json'));
}
// The guided form and the JSON text are two views of one draft; switching carries edits across.
$('#config-mode-json').addEventListener('click',()=>{
  if(configMode==='json')return;
  try{$('#config-json').value=JSON.stringify(applyRuleEdits(configDraft,collectRuleEdits($('#config-form')),ruleCatalog.rules),null,2);$('#config-message').textContent='';setConfigMode('json');}
  catch(e){$('#config-message').textContent=e.message;}
});
$('#config-mode-form').addEventListener('click',()=>{
  if(configMode==='form')return;
  try{const parsed=JSON.parse($('#config-json').value);$('#config-form').innerHTML=rulesFormHtml(parsed,ruleCatalog);configDraft=parsed;$('#config-message').textContent='';setConfigMode('form');}
  catch(e){$('#config-message').textContent=e instanceof SyntaxError?`The JSON is not valid: ${e.message}`:'This configuration cannot be shown in the guided editor; fix the JSON or publish it from here.';}
});
bindRulesForm($('#config-form'));
$('#config-button').addEventListener('click',async()=>{
  try{ruleCatalog??=await api('/rule-catalog');configDraft=await api('/config');$('#config-message').textContent='';$('#config-reason').value='';showConfigDraft();await refreshConfigComparison();$('#config-dialog').showModal();}
  catch(e){notice(e.message,true);}
});
$('#close-config').addEventListener('click',()=>$('#config-dialog').close());
$('#publish-config').addEventListener('click',async()=>{
  const button=$('#publish-config');button.disabled=true;
  try{
    const reason=$('#config-reason').value.trim();
    if(!reason)throw new Error('Enter a change reason.');
    const config=configMode==='form'?applyRuleEdits(configDraft,collectRuleEdits($('#config-form')),ruleCatalog.rules):JSON.parse($('#config-json').value);
    if(JSON.stringify(config)===JSON.stringify(configPublished))throw new Error('Nothing has changed.');
    configDraft=await api('/configs','POST',{expected_active_config_id:activeConfigId,published_by:$('#config-author').value.trim()||'local rule editor',change_reason:reason,config});
    showConfigDraft();$('#config-reason').value='';$('#config-message').textContent=`Published ${configDraft.config_version_id}. New samples use this version; existing samples are unchanged.`;
    await refreshConfigComparison();
  }catch(e){$('#config-message').textContent=e.message;}
  finally{button.disabled=false;}
});

async function refreshConfigComparison(){
  const configs=await api('/configs');
  const alternatives=configs.filter(c=>c.id!==sample?.config_id);
  const ready=canEnterM2();
  $('#config-compare-context').textContent=ready
    ? `Sample ${sample.id} · original rules ${sample.config_id}. Compare published versions without changing this sample or its saved condition.`
    : 'Open a sample with approved Step 3 properties to compare rule versions.';
  $('#config-compare-target').innerHTML=ready && alternatives.length
    ? alternatives.map(c=>`<option value="${esc(c.id)}">${esc(c.id)} · ${esc(c.description||'')}</option>`).join('')
    : '<option>No alternative configuration available</option>';
  $('#config-compare-target').disabled=!ready || !alternatives.length;
  $('#config-compare-button').disabled=!ready || !alternatives.length;
  $('#config-compare-result').innerHTML='';
}
$('#config-compare-button').addEventListener('click',async()=>{
  const button=$('#config-compare-button');
  const target=$('#config-compare-target').value;
  if(!canEnterM2() || !target || target===sample.config_id || button.disabled)return;
  button.disabled=true;
  try{
    const v=await api(`/samples/${sample.id}/m2/replay`,'POST',{target_config_id:target});
    $('#config-compare-result').innerHTML=`<p class="${v.changed?'warning':'success-banner'}">${v.changed?'Decision changes':'No decision change'} · ${esc(v.from_config_id)} → ${esc(v.to_config_id)}</p><details><summary>Technical comparison details</summary><pre class="m2-json">${esc(JSON.stringify({before:v.before,after:v.after},null,2))}</pre></details>`;
  }catch(e){$('#config-compare-result').textContent=e.message;}
  finally{button.disabled=false;}
});

let m3State=null, methodDictionary=null;
const m3Scenarios={pass:'Pass · normal target peak',early:'Early elution · RT 0.50 min',late:'Late elution · RT 2.20 min',tailing:'Tailing · USP 2.50',fronting:'Fronting · USP 0.30',weak_uv:'Weak UV · height 300 mAU',saturated:'Saturated · height 2500 mAU',no_peak:'No target detected',void_peak:'UV peak near dead time',poor_resolution:'Poor resolution · Rs 0.90',no_rs:'Rs unavailable, no neighboring UV peak',ambiguous:'Equal largest UV peak areas',instrument_failure:'Instrument failure · I-001',cancelled:'Cancelled run'};

async function openM3(){
  try{const v=await api(`/samples/${sample.id}/m3`);sample=v.sample;m3State=v.m3;methodDictionary=v.method_dictionary;m3View=m3State?.last_run?'result':'setup';renderM3();$('#m3-message').textContent='';notice('');go(4);scheduleM3Polling();}
  catch(e){notice(e.message,true);}
}


function m3PeakTable(s){
  const run=s.last_run;
  if(!run)return '<p class="field-help">Instrument results will appear automatically after submission.</p>';
  if(s.last_decision?.rule==='M3_METHOD_MISMATCH')return '<section><h3>Instrument response rejected</h3><p class="warning">The returned identity or executed method could not be verified. Measurements are excluded from this trial; the original response is retained in the evidence export.</p></section>';
  const result=run.result;
  if(!result)return `<section><h3>Instrument A result</h3><p>${esc(run.status)} · ${esc(run.error?.message||'No peak table was produced.')}</p></section>`;
  const target=result.target_peak;
  const verification=run.request.run_kind==='focused_verify';
  const limits=verification?`Verification: nearest-impurity Rs ≥ ${s.rules.rs}.`:`Screening: RT ${s.rules.rt.join('–')} min; USP tailing ${s.rules.tailing.join('–')}; height > ${s.rules.height[0]} and ≤ ${s.rules.height[1]} mAU. Rs measures separation from neighboring impurity peaks: Rs < ${s.rules.rs} requires focused-gradient verification before M4; Rs ≥ ${s.rules.rs} permits skipping that verification. If Rs is unavailable, the SOP uses the nearby-UV-peak check.`;
  return `<section class="m3-results"><h3>Simulated Instrument A peak table</h3><p class="field-help">Completed run ${esc(run.run_id)} · measured condition ${esc(run.request.method.column_id)} / ${esc(run.request.method.mobile_phase_id)} · ${esc(run.request.run_kind)}. ${['running','dispatching'].includes(s.status)?'A newer run is pending; these are the previous completed measurements.':''}</p><p>${esc(limits)}</p>
    ${result.peak_tables.map(t=>`<h4>${esc(t.channel)}</h4><div class="peak-table-scroll"><table class="property-table"><thead><tr><th>Peak</th><th>RT (min)</th><th>Area (%)</th><th>Height (mAU)</th><th>USP tailing</th><th>Rs prev / next</th><th>Target</th></tr></thead><tbody>${t.peaks.map(p=>`<tr><td>${esc(p.peak_no)}</td><td>${num(p.rt_min)}</td><td>${num(p.area_pct)}</td><td>${num(p.height_mAU)}</td><td>${num(p.tailing)} (${esc(p.tailing_type)})</td><td>${num(p.rs_prev)} / ${num(p.rs_next)}</td><td>${target?.channel===t.channel && target.peak_no===p.peak_no?(result.executed_method?.detection?.target_basis==='largest_uv_area'?'Presumed target · largest area':'Legacy MS-confirmed target'):'—'}</td></tr>`).join('')||'<tr><td colspan="7">No UV peaks reported.</td></tr>'}</tbody></table></div>`).join('')}
    <p class="field-help">${result.executed_method?.detection?.target_basis==='largest_uv_area'?'UV-only · largest integrated peak area at the selected wavelength.':'Legacy MS EIC:'} ${(result.eic||[]).map(e=>`${esc(e.adduct)} ${num(e.mz,4)} m/z — ${e.found?`found at ${num(e.rt_min)} min`:'not found'}`).join('; ')}. All measurements shown here are synthetic.</p>
    ${s.last_decision && !['ready_m4','verify','halve'].includes(s.last_decision.action)?'<p class="warning">This result does not qualify for M4. Follow the next action below; a passing screening result is required before calculating a focused gradient.</p>':''}</section>`;
}


function m3NextMethod(s){
  if(!s.last_run || s.status!=='awaiting_load')return '';
  const old=s.last_run.request, next=s.method;
  return `<section class="next-method"><h3>Next action</h3><p>${esc(old.method.column_id)} / ${esc(old.method.mobile_phase_id)} → <strong>${esc(next.column_id)} · ${esc(next.column.name)} / ${esc(next.mobile_phase_id)}</strong> · ${esc(s.context.run_kind)} · ${num(s.context.injection_uL)} µL</p><button id="m3-next" class="primary">Review & run this recommendation →</button><p class="field-help">This recommendation has not been run yet. The measurements above belong only to the completed run.</p></section>`;
}
function m3Stage(s){
  if(!s)return 'initialize';
  if(['running','dispatching'].includes(s.status))return 'waiting';
  if(s.status==='awaiting_load' && (!s.last_run || m3View==='setup'))return 'setup';
  return 'result';
}
function m3StageSummary(s){
  const stage=m3Stage(s);
  if(stage==='setup')return `<h3>1 · Review the method to send</h3>${methodSummary(s.method,'Recommended method')}${s.method.detection?.target_basis==='largest_uv_area'?`<label>UV wavelength to send to Instrument A (nm)<input id="a-send-wavelength" type="number" min="190" max="400" step="1" value="${s.method.detection.uv_nm[0]}" ${s.runs.length?'readonly':''}></label><p class="field-help">${s.runs.length?'Fixed for this round to preserve peak assignments. Start a new round to change wavelength.':'Editable before the first submission. This value is saved in the HPLC method sent to Instrument A.'}</p>`:''}<p>${esc(s.context.run_kind)} · condition ${s.context.tried.length}/3 · injection ${num(s.context.injection_uL)} µL</p>${s.last_run?'<button id="m3-previous-result" class="quiet">← Review previous result and decision</button>':''}`;
  if(stage==='waiting'){
    const req=s.pending_request;
    return `<h3>2 · Instrument A is running</h3>${methodSummary(req?.method||s.method,'Method sent to Instrument A')}<p>Run ${esc(s.active_run||'being submitted')} · ${esc(req?.run_kind||s.context.run_kind)} · ${num(req?.injection_uL||s.context.injection_uL)} µL</p><p role="status">Waiting for the instrument. Results will be retrieved and evaluated automatically. No further click is needed.</p>`;
  }
  if(s.last_decision?.rule==='M3_METHOD_MISMATCH')return `<h3>3 · Instrument response requires review</h3>${methodSummary(s.pending_request?.method,'Submitted method · execution unverified')}<p>Submitted run ${esc(s.active_run)} · returned run ${esc(s.last_run?.run_id)}</p>${m3PeakTable(s)}<p class="warning">${esc(s.last_decision.reason)}</p>`;
  return `<h3>3 · Completed run and decision</h3>${methodSummary(s.last_run?.request.method,'Method used for this result')}<p>${esc(s.last_run?.request.run_kind)} · injection ${num(s.last_run?.request.injection_uL)} µL</p>${m3PeakTable(s)}${s.last_decision?`<p class="${['ready_m4','verify'].includes(s.last_decision.action)?'success-banner':'warning'}">${esc(s.last_decision.rule)}: ${esc(s.last_decision.reason)}</p>`:''}${m3NextMethod(s)}`;
}

function renderM3(){
  const s=m3State;
  $('#m3-content').innerHTML=`<p class="warning">Simulation only. All peaks and outcomes are synthetic; this does not demonstrate separation performance or operate hardware.</p>`+(!s?`
    <p>Mock instrument profile: 50 mm analytical column, 1.5 mL/min. The timing values below are illustrative, not measured calibration.</p>
    <details><summary>Advanced · Instrument and column timing</summary><p class="field-help">Normally maintained by the lab/instrument administrator for the column, flow and plumbing setup, rather than entered for every sample. Real integration should load a validated profile; these mock defaults must not be reused as calibration.</p>
    <label>Dead time (min)<input id="a-t0" type="number" value="0.28" min="0.001" step="0.01"></label>
    <p class="field-help">Dead time: travel time of an unretained compound. Depends on column mobile-phase volume and flow; used in focused-gradient calculations and UV retention assessment.</p>
    <label>Dwell volume (mL)<input id="a-dwell" type="number" value="0.15" min="0" step="0.01"></label>
    <p class="field-help">Dwell volume: volume from gradient mixing to the column inlet. Dividing by flow gives gradient delay; this corrects the estimated elution composition.</p>
</details>
    <label>UV wavelength for this round (nm)<input id="a-wavelength" type="number" value="254" min="190" max="400" step="1" required></label><p class="field-help">Presumed target: largest integrated UV peak area returned by Instrument A at this wavelength. No MS identification or raw-signal integration. Confirm detector support before real use.</p>
    <button id="m3-start" class="primary">Initialize mock screening</button>`:`
    <p class="pill purple">${esc({awaiting_load:'Ready for next run',running:'Instrument running',dispatching:'Submitting method',ready_m4:'Passed · ready for handoff',escalated:'Manual review required'}[s.status]||s.status)}</p>
    ${m3StageSummary(s)}
    ${s.status==='ready_m4'?'<p>Analytical method ready for M4. Continue through M4 to M5 for mock preparation and purity testing.</p>':''}
    ${m3Stage(s)!=='waiting' && ['ready_m4','awaiting_load'].includes(s.status) && ['ready_m4','verify','halve'].includes(s.last_decision?.action) && (s.focused||s.context.focused)?(()=>{const f=s.focused||s.context.focused;return `<section><h3>Focused gradient</h3><p>${num(f.start_B_pct)}–${num(f.end_B_pct)}% B over ${num(f.duration_min)} min · estimated elution ${num(f.elution_B_pct)}% B</p><table class="property-table"><thead><tr><th>Time (min)</th><th>B (%)</th></tr></thead><tbody>${f.gradient.map(g=>`<tr><td>${num(g.t_min)}</td><td>${num(g.B_pct)}</td></tr>`).join('')}</tbody></table><p class="field-help">Includes a 95% B wash for three dead volumes. Derived from the supplied mock timing values.</p></section>`;})():''}
    ${m3Stage(s)==='setup'?`<h3>2 · Prepare, choose mock response & submit</h3><label>Instrument A injection volume (µL)<input id="a-injection" type="number" min="0" max="100" step="any" value="${s.context.injection_uL}" required></label><p class="field-help">Editable before each submission. Starts at 5 µL; subsequent recommendations reflect the previous result. The selected volume is saved with this run.</p><label>Vial position<input id="a-position" value="P1-A1"></label><label>Actual concentration (mg/mL)<input id="a-conc" type="number" value="1" step="0.1"></label><label>Actual solution volume (mL)<input id="a-volume" type="number" value="1" step="0.1"></label>
    <label class="confirmation"><input id="a-prepared" type="checkbox">Solution prepared for this mock run</label><label class="confirmation"><input id="a-loaded" type="checkbox">Vial loaded for this mock run</label>
    <label>Synthetic result scenario<select id="a-scenario"><option value="">Choose a scenario…</option>${Object.entries(m3Scenarios).filter(([key])=>s.context.run_kind==='focused_verify'?['pass','poor_resolution','no_rs','ambiguous','no_peak','instrument_failure','cancelled'].includes(key):s.context.run_kind==='wash_diagnosis'?['pass','no_peak','instrument_failure','cancelled'].includes(key):true).map(([key,label])=>`<option value="${key}">${esc(label)}</option>`).join('')}</select></label>
    <p class="field-help">Each scenario returns its own simulated UV/MS data. The next action depends on the run type, current condition and retry history; scenario names do not override the rules.</p>
    <button id="m3-submit" class="primary" disabled>Send recommended method & run simulation</button>`:''}

    ${s.last_run && m3Stage(s)==='result'?`<details><summary>Raw completed result · synthetic</summary><pre class="m2-json">${esc(JSON.stringify(s.last_run,null,2))}</pre></details>`:''}
    ${s.mock && !['running','dispatching'].includes(s.status)?'<p class="field-help">Try another outcome without repeating M1. Restart preserves previous runs and resets M4 readiness.</p><button id="m3-restart" class="secondary">Restart mock from saved M2 condition</button>':''}
    <details><summary>Technical method payload</summary><pre class="m2-json">${esc(JSON.stringify(m3Stage(s)==='result'?s.last_run?.request.method:s.pending_request && m3Stage(s)==='waiting'?s.pending_request.method:s.method,null,2))}</pre></details>
    <button id="m3-export" class="secondary">Export sample and M3 evidence ↓</button>${renderTrialHistory(m3TrialRows(sample,s,methodDictionary),'M3 trial history')}`);
  $('#m3-start')?.addEventListener('click',()=>m3Action('start',{expected_revision:sample.revision,dead_time_min:Number($('#a-t0').value),dwell_volume_mL:Number($('#a-dwell').value),uv_wavelength_nm:Number($('#a-wavelength').value)}));
  $('#a-send-wavelength')?.addEventListener('input',e=>{const view=structuredClone(m3State.method);view.detection.uv_nm=[e.target.value];const card=$('#m3-content .method-summary');if(card)card.outerHTML=methodSummary(view,'Method to send · wavelength edit not yet submitted');});
  $('#a-scenario')?.addEventListener('change',()=>{$('#m3-submit').disabled=!$('#a-scenario').value;});
  $('#m3-submit')?.addEventListener('click',()=>{
    const injection=$('#a-injection');
    injection.setCustomValidity(Number(injection.value)>0?'':'Enter an injection volume greater than zero.');
    if(!injection.reportValidity())return;
    m3Action('submit',{expected_revision:sample.revision,injection_uL:Number(injection.value),...($('#a-send-wavelength')?{uv_wavelength_nm:Number($('#a-send-wavelength').value)}:{}),solution_prepared:$('#a-prepared').checked,vial_loaded:$('#a-loaded').checked,actual_volume_mL:Number($('#a-volume').value),vial:{position:$('#a-position').value,conc_mg_mL:Number($('#a-conc').value),solvent:sample.registration.solvent},scenario:$('#a-scenario').value});
  });
  $('#m3-restart')?.addEventListener('click',()=>m3Action('restart',{expected_revision:sample.revision}));
  $('#m3-next')?.addEventListener('click',()=>{m3View='setup';renderM3();window.scrollTo({top:0,behavior:'instant'});});
  $('#m3-previous-result')?.addEventListener('click',()=>{m3View='result';renderM3();window.scrollTo({top:0,behavior:'instant'});});
  $('#m3-export')?.addEventListener('click',()=>{window.location.href=`/api/samples/${sample.id}/export`;});
}
function stopM3Polling(){clearTimeout(m3PollTimer);m3PollTimer=null;m3PollEpoch++;}
function scheduleM3Polling(){
  clearTimeout(m3PollTimer);
  if(step!==4 || m3ActionBusy || !['running','dispatching'].includes(m3State?.status))return;
  const sid=sample.id,session=m3State.id,epoch=m3PollEpoch;
  m3PollTimer=setTimeout(async()=>{
    if(epoch!==m3PollEpoch || sample?.id!==sid || m3State?.id!==session || step!==4)return;
    try{
      const v=await api(`/samples/${sid}/m3/poll`,'POST',{});
      if(epoch!==m3PollEpoch || sample?.id!==sid || m3State?.id!==session || step!==4)return;
      sample=v.sample;m3State=v.m3;methodDictionary=v.method_dictionary;m3PollFailures=0;m3View='result';renderM3();refresh();
      $('#m3-message').textContent=v.instrument?`Instrument: ${v.instrument.status}`:'Result received and evaluated.';
      if(!['running','dispatching'].includes(m3State.status))window.scrollTo({top:0,behavior:'instant'});
    }catch(e){
      if(epoch!==m3PollEpoch || sample?.id!==sid)return;
      m3PollFailures++;$('#m3-message').textContent=`Connection/status check failed: ${e.message}. Retrying automatically; no new run will be submitted.`;
    }
    if(epoch===m3PollEpoch)scheduleM3Polling();
  },Math.min(10000,1000*2**Math.min(m3PollFailures,4)));
}
async function m3Action(action,body){
  if(m3ActionBusy)return;
  stopM3Polling();m3ActionBusy=true;const sid=sample.id;
  const buttons=[...$('#m3-panel').querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
  try{
    const v=await api(`/samples/${sid}/m3/${action}`,'POST',body);
    if(sample?.id!==sid)return;
    sample=v.sample;m3State=v.m3;methodDictionary=v.method_dictionary;m3View='setup';renderM3();if(step===4)window.scrollTo({top:0,behavior:'instant'});$('#m3-message').textContent=action==='submit'?'Method submitted. Waiting automatically for results.':'Saved.';
  }catch(e){if(sample?.id===sid)$('#m3-message').textContent=e.message;}
  finally{m3ActionBusy=false;buttons.forEach(b=>b.disabled=false);refresh();scheduleM3Polling();}
}

$('#nav-m3').addEventListener('click',openM3);

async function openM4(){
  try{
    const v=await api(`/samples/${sample.id}/m3`);sample=v.sample;m3State=v.m3;methodDictionary=v.method_dictionary;
    m4Data=await api(`/samples/${sample.id}/m4`);sample=m4Data.sample;m4Preview=null;
    renderM4();notice('');go(5);
  }catch(e){notice(e.message,true);}
}
$('#nav-m4').addEventListener('click',openM4);
$('#nav-m5').addEventListener('click',openM5);

function methodSummary(method, title='Column and mobile phase'){
  if(!method)return '';
  const c=method.column||{};
  const phase=methodDictionary?.mobile_phases?.find(p=>p.id===method.mobile_phase_id);
  return `<section class="method-summary"><h3>${esc(title)}</h3><p><strong>${esc(method.column_id)} · ${esc(c.name||'Name unavailable')}</strong><br>${num(c.id_mm)} × ${num(c.length_mm)} mm · ${num(c.particle_um)} µm particles</p><p><strong>${esc(method.mobile_phase_id)} · ${esc(phase?.name||'See saved configuration')}</strong>${phase?` · pH ${num(phase.ph)}<br>A: ${esc(phase.a)}<br>B: ${esc(phase.b)}`:''}</p>${phase?.status==='to_confirm'?'<p class="warning">Mobile-phase formulation requires laboratory confirmation.</p>':''}<p class="field-help">Flow ${num(method.flow_mL_min)} mL/min · ${num(method.column_temp_C)} °C · UV ${method.detection?.uv_nm?.map(w=>`${esc(w)} nm`).join(', ')||'Not recorded'} · saved sample configuration ${esc(sample?.config_id)}</p></section>`;
}
let dictionaryDraft=null;
$('#dictionary-button').addEventListener('click',async()=>{
  try{
    dictionaryDraft=await api('/config');
    const d=dictionaryDraft.dictionaries;
    const input=(key,value,type='text')=>`<input data-key="${key}" type="${type}" ${type==='number'?'step="any"':''} value="${esc(value)}">`;
    $('#dictionary-content').innerHTML=`<p>Active version: ${esc(dictionaryDraft.config_version_id)}</p><h3>Columns</h3><div class="peak-table-scroll"><table class="property-table"><thead><tr><th>ID</th><th>Name</th><th>ID mm</th><th>Length mm</th><th>Particles µm</th><th>pH min</th><th>pH max</th><th>Allowed lines</th></tr></thead><tbody>${d.columns.map((c,i)=>`<tr data-column="${i}"><td>${esc(c.column_id)}</td><td>${input('name',c.name)}</td>${['id_mm','length_mm','particle_um'].map(k=>`<td>${input(k,c.analytical_dimensions[k],'number')}</td>`).join('')}<td>${input('ph_min',c.ph_range[0],'number')}</td><td>${input('ph_max',c.ph_range[1],'number')}</td><td>${input('allowed_lines',c.allowed_lines.join(','))}</td></tr>`).join('')}</tbody></table></div><h3>Mobile phases</h3><p class="field-help">M01 pH 2.0 and M02 pH 10.5 are fixed in this version because those are the available logD prediction points. The mock gateway supports 50 mm analytical columns.</p><div class="peak-table-scroll"><table class="property-table"><thead><tr><th>ID</th><th>Name</th><th>A composition</th><th>B composition</th><th>pH</th></tr></thead><tbody>${d.mobile_phases.map((p,i)=>`<tr data-phase="${i}"><td>${esc(p.id)}</td><td>${input('name',p.name)}</td><td>${input('a',p.a)}</td><td>${input('b',p.b)}</td><td>${num(p.ph)}</td></tr>`).join('')}</tbody></table></div>`;
    $('#dictionary-content').insertAdjacentHTML('beforeend',`<h3>Preparative columns</h3><p>Maintain reference single-injection load in mg of total crude and maximum injection volume. The first B injection uses 1% of reference load. Formal production is planned from the remaining target and these limits, then qualified by its own purity result. Seed values: 100 mg / 800 µL for 100 mm columns; 150 mg / 1200 µL for the 150 mm column. These are editable planning values for small-molecule RP purification, not measured capacities. <a href="/help.html#prep-defaults" target="_blank" rel="noopener">Default-value basis</a>.</p><div class="peak-table-scroll"><table class="property-table"><thead><tr><th>Column</th><th>ID mm</th><th>Length mm</th><th>Particles µm</th><th>Reference load mg</th><th>Max injection µL</th></tr></thead><tbody>${d.columns.map((c,i)=>`<tr data-prep-column="${i}"><td>${esc(c.column_id)} · ${esc(c.name)}</td>${['id_mm','length_mm','particle_um','reference_load_mg','max_injection_uL'].map(k=>`<td>${input(k,c.preparative?.[k]??'','number')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
    $('#dictionary-reason').value='';$('#dictionary-message').textContent='';$('#dictionary-dialog').showModal();
  }catch(e){notice(e.message,true);}
});
$('#close-dictionary').addEventListener('click',()=>$('#dictionary-dialog').close());
$('#dictionary-publish').addEventListener('click',async()=>{
  const button=$('#dictionary-publish');button.disabled=true;
  try{
    if(!$('#dictionary-reason').value.trim())throw new Error('Enter a change reason.');
    const config=structuredClone(dictionaryDraft);
    $('#dictionary-content').querySelectorAll('[data-column]').forEach(row=>{
      const c=config.dictionaries.columns[Number(row.dataset.column)];const value=k=>row.querySelector(`[data-key="${k}"]`).value;
      c.name=value('name');for(const k of ['id_mm','length_mm','particle_um']){if(!value(k).trim())throw new Error('Column dimensions are required.');c.analytical_dimensions[k]=Number(value(k));}
      c.ph_range=[Number(value('ph_min')),Number(value('ph_max'))];c.allowed_lines=value('allowed_lines').split(',').map(x=>x.trim()).filter(Boolean);
    });
    $('#dictionary-content').querySelectorAll('[data-prep-column]').forEach(row=>{
      const c=config.dictionaries.columns[Number(row.dataset.prepColumn)];
      c.preparative={};
      for(const k of ['id_mm','length_mm','particle_um','reference_load_mg','max_injection_uL']){
        const value=row.querySelector(`[data-key="${k}"]`).value;
        if(!value.trim()||!Number.isFinite(Number(value))||Number(value)<=0)throw new Error('Enter positive preparative dimensions, reference load and injection limit.');
        c.preparative[k]=Number(value);
      }
    });
    $('#dictionary-content').querySelectorAll('[data-phase]').forEach(row=>{const p=config.dictionaries.mobile_phases[Number(row.dataset.phase)];for(const k of ['name','a','b'])p[k]=row.querySelector(`[data-key="${k}"]`).value;});
    const result=await api('/configs','POST',{expected_active_config_id:dictionaryDraft.config_version_id,published_by:'local dictionary editor',change_reason:$('#dictionary-reason').value.trim(),config});
    dictionaryDraft=result;$('#dictionary-message').textContent=`Published ${result.config_version_id}. Existing samples keep their saved dictionary; an unsubmitted B load can explicitly adopt the latest load limits in Prep & purity.`;
  }catch(e){$('#dictionary-message').textContent=e.message;}
  finally{button.disabled=false;}
});

$('#nav-m6').addEventListener('click',()=>openM6(false));
$('#nav-m7').addEventListener('click',()=>openM6(true));
