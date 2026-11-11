// Guided editor for the versioned rule configuration. It edits the same JSON
// document the backend stores; anything not shown here is left untouched.
const RULE_STATUS = {original:'From SOP', proposed:'Proposed', to_tune:'To tune', to_confirm:'To confirm'};
const RISK_LABEL = {'C-a':'Early elution', 'C-b':'Moderate', 'C-c':'Late elution'};

function applyRuleEdits(config, edits, catalog = []) {
  const out = JSON.parse(JSON.stringify(config)), d = out.dictionaries, rules = d.rules.m2;
  const number = (value, name) => {
    const x = typeof value === 'string' && !value.trim() ? NaN : Number(value);
    if (!Number.isFinite(x)) throw new Error(`${name}: enter a number.`);
    return x;
  };
  for (const [key, edit] of Object.entries(edits.thresholds || {})) {
    const entry = catalog.find(e => e.key === key) || {key, label: key, kind: Array.isArray(edit.value) ? 'pair' : 'number'};
    const name = `${entry.label}${entry.sop ? ` (${entry.sop})` : ''}`, scale = entry.scale || 1;
    const parts = (Array.isArray(edit.value) ? edit.value : [edit.value]).map(v => Number((number(v, name) / scale).toPrecision(12)));
    for (const x of parts) {
      if (entry.kind === 'integer' && !Number.isInteger(x)) throw new Error(`${name}: enter a whole number.`);
      if (entry.min != null && (x < entry.min || (entry.positive && x <= entry.min))) throw new Error(`${name}: must be ${entry.positive ? 'above' : 'at least'} ${entry.min * scale}.`);
      if (entry.max != null && x > entry.max) throw new Error(`${name}: must be at most ${entry.max * scale}.`);
    }
    if (entry.kind === 'range' && parts[0] >= parts[1]) throw new Error(`${name}: the lower limit must be below the upper limit.`);
    const value = Array.isArray(edit.value) ? parts : parts[0];
    // A rule absent from an older version keeps falling back to the engine default until someone changes it.
    if (!d.thresholds[key]) {
      if (JSON.stringify(value) === JSON.stringify(entry.default) && (!edit.status || edit.status === entry.status)) continue;
      d.thresholds[key] = {value: entry.default, status: entry.status, source: entry.sop};
    }
    d.thresholds[key].value = value;
    if (edit.status) d.thresholds[key].status = edit.status;
  }
  const lines = new Set(d.mobile_phases.map(p => p.id)), columns = new Set(d.columns.map(c => c.column_id));
  for (const rule of rules.line_rules) {
    const line = edits.lines?.[rule.id];
    if (line == null) continue;
    if (!lines.has(line)) throw new Error(`Unknown mobile-phase line ${line}.`);
    rule.line = line;
  }
  if (edits.first_column != null) {
    if (!columns.has(edits.first_column)) throw new Error(`Unknown first column ${edits.first_column}.`);
    rules.first_column = edits.first_column;
  }
  if (edits.start_with_candidate != null) rules.start_with_candidate = Boolean(edits.start_with_candidate);
  for (const rule of rules.candidate_rules) {
    const edit = edits.candidates?.[rule.id];
    if (!edit) continue;
    const list = (Array.isArray(edit.columns) ? edit.columns : String(edit.columns).split(',')).map(x => String(x).trim().toUpperCase()).filter(Boolean);
    if (!list.length) throw new Error(`Backup rule ${rule.id}: list at least one column.`);
    if (new Set(list).size !== list.length) throw new Error(`Backup rule ${rule.id}: a column is listed twice.`);
    const unknown = list.find(id => !columns.has(id));
    if (unknown) throw new Error(`Backup rule ${rule.id}: ${unknown} is not in the method dictionary.`);
    rule.columns = list;
    if (edit.status) rule.status = edit.status;
  }
  const s = edits.screening, method = d.methods?.screening;
  if (s && method) {
    method.flow_mL_min = number(s.flow_mL_min, 'Flow rate');
    if (method.flow_mL_min <= 0) throw new Error('Flow rate must be above zero.');
    method.column_temp_C = number(s.column_temp_C, 'Column temperature');
    const gradient = s.gradient.map((p, i) => ({t_min: number(p.t_min, `Gradient row ${i + 1} time`), B_pct: number(p.B_pct, `Gradient row ${i + 1} %B`)}));
    if (gradient.length < 2) throw new Error('The gradient needs at least two points.');
    if (gradient[0].t_min !== 0) throw new Error('The gradient must start at 0 min.');
    gradient.forEach((p, i) => {
      if (p.B_pct < 0 || p.B_pct > 100) throw new Error(`Gradient row ${i + 1}: %B must be between 0 and 100.`);
      if (i && p.t_min <= gradient[i - 1].t_min) throw new Error(`Gradient row ${i + 1}: time must be later than the row above.`);
    });
    method.gradient = gradient;
    if (s.uv_nm != null) {
      const uv = (Array.isArray(s.uv_nm) ? s.uv_nm : String(s.uv_nm).split(',')).map(x => String(x).trim()).filter(Boolean).map(x => number(x, 'UV wavelength'));
      if (!uv.length || uv.some(x => x <= 0)) throw new Error('Enter at least one UV wavelength above zero.');
      method.detection.uv_nm = uv;
    }
    if (s.scan_mz != null) {
      const scan = s.scan_mz.map(x => number(x, 'MS scan range'));
      if (scan[0] <= 0 || scan[0] >= scan[1]) throw new Error('The MS scan range must run from a lower to a higher m/z.');
      method.detection.ms.scan_mz = scan;
    }
  }
  (edits.sanity || []).forEach((edit, i) => {
    const check = d.property_engine?.sanity_checks?.[i];
    if (!check) return;
    check.min_pka = number(edit.min_pka, 'Sanity check lowest pKa');
    check.max_pka = number(edit.max_pka, 'Sanity check highest pKa');
    if (check.min_pka >= check.max_pka) throw new Error('Sanity check: the lowest pKa must be below the highest.');
  });
  return out;
}

function rulesFormHtml(config, catalog) {
  const d = config.dictionaries, rules = d.rules.m2, method = d.methods.screening, checks = d.property_engine?.sanity_checks || [];
  const numberInput = (attrs, value) => `<input type="number" step="any" ${attrs} value="${esc(value)}">`;
  const phaseName = id => { const p = d.mobile_phases.find(x => x.id === id); return p ? `${p.id} · ${p.name} (pH ${p.ph})` : id; };
  const columnName = id => { const c = d.columns.find(x => x.column_id === id); return c ? `${c.column_id} · ${c.name}` : id; };
  const when = w => w.has_acid && w.has_base ? 'Acidic and basic sites both present' : w.has_base ? 'Basic site only' : w.has_acid ? 'Acidic site only' : 'Neither';
  const gradientRow = p => `<tr data-gradient-row><td>${numberInput('data-g="t_min" min="0" aria-label="Time in minutes"', p.t_min)}</td><td>${numberInput('data-g="B_pct" min="0" max="100" aria-label="Percent B"', p.B_pct)}</td><td><button type="button" class="quiet" data-remove-gradient aria-label="Remove this gradient point">Remove</button></td></tr>`;
  const shown = (value, entry) => Number((value * (entry.scale || 1)).toPrecision(12));
  // One SOP rule as a sentence with its numbers editable in place. Hovering the SOP tag shows the stored setting.
  const ruleRow = entry => {
    const stored = d.thresholds[entry.key], value = stored ? stored.value : entry.default, parts = Array.isArray(value) ? value : [value];
    const changed = JSON.stringify(value) !== JSON.stringify(entry.default);
    const sentence = esc(entry.text).replace(/\{(\d)\}/g, (_, i) => numberInput(`data-th="${entry.key}" data-idx="${Array.isArray(value) ? i : ''}" aria-label="${esc(entry.label)}${parts.length > 1 ? (i === '0' ? ', first value' : ', second value') : ''}"`, shown(parts[Number(i)], entry)));
    const engine = `Stored as thresholds.${entry.key}${entry.engine ? `; drives ${entry.module} ${[].concat(entry.engine).join(', ')}` : `; read by ${entry.module}`}`;
    return `<div class="rule-row"><p class="rule-sentence">${sentence}${changed ? `<span class="rule-changed">SOP value: ${esc([].concat(entry.default).map(v => shown(v, entry)).join(' and '))}</span>` : ''}</p><span class="rules-sop" title="${esc(engine)}">${esc(entry.sop)}</span></div>`;
  };
  const extras = {
    step2: () => `<h4>Mobile-phase line by compound class <span class="rules-sop">SOP 3.1</span></h4>
    <div class="peak-table-scroll"><table class="property-table"><thead><tr><th>Class</th><th>Applies when</th><th>Line</th></tr></thead><tbody>${[...rules.line_rules].sort((x, y) => x.id.localeCompare(y.id)).map(r => `<tr><td><strong>${esc(r.class[0].toUpperCase() + r.class.slice(1))}</strong></td><td>${esc(when(r.when))}</td><td><select data-line="${esc(r.id)}" aria-label="Line for ${esc(r.class)} compounds">${d.mobile_phases.filter(p => ['M01', 'M02'].includes(p.id)).map(p => `<option value="${esc(p.id)}" ${p.id === r.line ? 'selected' : ''}>${esc(phaseName(p.id))}</option>`).join('')}</select></td></tr>`).join('')}</tbody></table></div>
    <h4>First column and backup order <span class="rules-sop">SOP 3.2</span></h4>
    <label class="rules-first">First screening column<select data-first-column>${d.columns.map(c => `<option value="${esc(c.column_id)}" ${c.column_id === rules.first_column ? 'selected' : ''}>${esc(columnName(c.column_id))}</option>`).join('')}</select></label>
    <div class="peak-table-scroll"><table class="property-table"><thead><tr><th>Line</th><th>Expected retention</th><th>Applies when</th><th>Backup columns, in order</th></tr></thead><tbody>${rules.candidate_rules.map(r => `<tr><td>${esc(phaseName(r.line))}</td><td>${esc(RISK_LABEL[r.risk] || r.risk)}</td><td>${r.min_aromatic_threshold ? 'Enough aromatic rings (rule above)' : 'Always'}</td><td><input data-candidate="${esc(r.id)}" aria-label="Backup columns for ${esc(r.id)}" value="${esc(r.columns.join(', '))}"></td></tr>`).join('')}</tbody></table></div>
    <p class="field-help">Backups are tried in the order listed after a screening failure; the first matching row is used. Column IDs are in the method dictionary.</p>`,
    step3: () => `<h4>Screening method <span class="rules-sop">SOP Appendix C</span></h4>
    <div class="field-pair"><label>Flow rate<div class="unit-input">${numberInput('data-screen="flow_mL_min" min="0"', method.flow_mL_min)}<span>mL/min</span></div></label><label>Column temperature<div class="unit-input">${numberInput('data-screen="column_temp_C"', method.column_temp_C)}<span>°C</span></div></label></div>
    <div class="peak-table-scroll"><table class="property-table rules-gradient"><thead><tr><th>Time (min)</th><th>% B</th><th></th></tr></thead><tbody data-gradient>${method.gradient.map(gradientRow).join('')}</tbody></table></div>
    <button type="button" class="secondary" data-add-gradient>＋ Add gradient point</button>`,
  };
  const groups = catalog.groups.map(g => ({...g, rows: catalog.rules.filter(e => e.group === g.id && !e.advanced && !e.fixed)})).filter(g => g.rows.length);
  return groups.map(g => `<section class="rules-section" id="rules-${g.id}"><h3>${esc(g.title)}</h3>${g.rows.map(ruleRow).join('')}${extras[g.id]?.() || ''}</section>`).join('') +
    `<p class="field-help">Hover an SOP reference to see the stored setting it drives. Rarely changed settings (detection, tube volume, peak-matching windows, sanity checks, rule status labels) are in Raw JSON.</p>`;
}

function collectRuleEdits(root) {
  const all = selector => [...root.querySelectorAll(selector)];
  const edits = {thresholds:{}, lines:{}, candidates:{}, sanity:[]};
  all('[data-th]').forEach(input => {
    const entry = edits.thresholds[input.dataset.th] ||= {};
    if (input.dataset.idx === '') entry.value = input.value;
    else (entry.value ||= [])[Number(input.dataset.idx)] = input.value;
  });
  all('[data-line]').forEach(el => { edits.lines[el.dataset.line] = el.value; });
  edits.first_column = root.querySelector('[data-first-column]').value;
  all('[data-candidate]').forEach(el => { edits.candidates[el.dataset.candidate] = {columns: el.value}; });
  const screen = key => root.querySelector(`[data-screen="${key}"]`).value;
  edits.screening = {flow_mL_min: screen('flow_mL_min'), column_temp_C: screen('column_temp_C'), 
    gradient: all('[data-gradient-row]').map(row => ({t_min: row.querySelector('[data-g="t_min"]').value, B_pct: row.querySelector('[data-g="B_pct"]').value}))};
  all('[data-sanity]').forEach(row => { edits.sanity[Number(row.dataset.sanity)] = {min_pka: row.querySelector('[data-s="min_pka"]').value, max_pka: row.querySelector('[data-s="max_pka"]').value}; });
  return edits;
}

function bindRulesForm(root) {
  root.addEventListener('click', event => {
    const remove = event.target.closest('[data-remove-gradient]');
    if (remove) { if (root.querySelectorAll('[data-gradient-row]').length > 2) remove.closest('tr').remove(); return; }
    const jump = event.target.closest('[data-jump]');
    if (jump) { root.querySelector('#' + jump.dataset.jump)?.scrollIntoView({behavior: 'smooth', block: 'start'}); return; }
    if (event.target.closest('[data-add-gradient]')) {
      const body = root.querySelector('[data-gradient]'), last = body.lastElementChild;
      const row = last.cloneNode(true);
      row.querySelector('[data-g="t_min"]').value = '';
      body.append(row);
      row.querySelector('[data-g="t_min"]').focus();
    }
  });
}
