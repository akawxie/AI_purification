// Records the real demo flow on the throwaway instance. Image recognition is run live,
// up to three attempts; whatever it returns is what gets recorded.
import fs from 'node:fs';
import { open, setField, click, idle, sleep, settle, BASE } from './lib.mjs';
const REF = 'C#C[C@]1(O)CC[C@H]2[C@@H]3CCC4=CC(=O)CC[C@@H]4[C@H]3CC[C@@]21CC';
const { browser, page } = await open();
page.on('dialog', d => d.accept());
const log = { shots: [], ocr: [] };
let n = 0;
// Screenshot the viewport with `focus` scrolled into view; record where marked elements sit.
async function shot(name, focus, marks = {}, block = 'center') {
  if (focus) await page.evaluate((f, b) => { const el = f.startsWith('text:') ? [...document.querySelectorAll('main h1,main h2,main h3,main p,main label,main strong,main td,main button,main div')].filter(e => e.offsetParent && e.innerText && e.innerText.trim().startsWith(f.slice(5))).pop() : document.querySelector(f); if (el) el.scrollIntoView({ block: b, behavior: 'instant' }); else window.scrollTo(0, 0); }, focus, block);
  else await page.evaluate(() => window.scrollTo(0, 0));
  await sleep(350);
  const rects = await page.evaluate(m => Object.fromEntries(Object.entries(m).map(([k, f]) => {
    const el = f.startsWith('text:') ? [...document.querySelectorAll('main h1,main h2,main h3,main p,main label,main strong,main td,main th,main button,main div,main span,main li')].filter(e => e.offsetParent && e.innerText && e.innerText.trim().startsWith(f.slice(5))).pop() : document.querySelector(f);
    if (!el) return [k, null]; const r = el.getBoundingClientRect(); return [k, [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]];
  })), marks);
  const file = `${String(++n).padStart(2, '0')}-${name}.png`;
  await page.screenshot({ path: `../assets/shots/${file}` });
  log.shots.push({ name, file, rects }); console.log('shot', file, JSON.stringify(rects));
}
const f = name => `#registration-form [name="${name}"]`;
const sampleState = async () => { const id = await page.$eval('#sample-id', e => e.innerText.trim()).catch(() => ''); const m = id.match(/S-[a-f0-9]+/); return m ? await (await fetch(`${BASE}/api/samples/${m[0]}`)).json() : null; };
const resolve = async () => { await click(page, '#primary-button'); await settle(page, () => document.body.innerText.includes('Consistency checks') || (!document.querySelector('#notice').hidden && document.querySelector('#notice').classList.contains('error'))); await sleep(600); };

// 1. Sample details
await shot('form-empty', null, { identity: 'text:Experiment objective', primary: '#primary-button' });
await setField(page, f('salt_form'), 'free form'); await setField(page, f('crude_mg'), '100'); await setField(page, f('solvent'), 'DMSO');
await setField(page, f('conc_mg_mL'), '50'); await setField(page, f('target_purity_pct'), '95'); await setField(page, f('deliver_mg'), '20');
await shot('sample-delivery', f('crude_mg'), { crude: f('crude_mg'), conc: f('conc_mg_mL'), purity: f('target_purity_pct'), deliver: f('deliver_mg'), stability: '#stability-fields' });

// 2. Image first: up to three live attempts (Gemini, Gemini, DeepSeek)
await setField(page, f('molecular_weight'), '312.4');
await (await page.$('#image-file')).uploadFile('molecule.png'); await sleep(1500); await idle(page);
await shot('image-attached', '#uploaded-image', { image: '#uploaded-image', weight: f('molecular_weight'), provider: '#ocr-provider', drop: '#drop-zone' });
let accepted = false;
for (const [i, provider] of ['gemini', 'gemini', 'deepseek'].entries()) {
  if (i) { await click(page, '#back-button'); await sleep(500); }
  await page.select('#ocr-provider', provider); await sleep(200);
  if (i === 2) await shot('switch-model', '#ocr-provider', { provider: '#ocr-provider', image: '#uploaded-image' });
  const t = Date.now(); await resolve();
  const s = await sampleState(), r = s?.resolution || {};
  const mw = (r.checks || []).find(c => c.field === 'molecular_weight'), img = (r.checks || []).find(c => c.field === 'image');
  const entry = { attempt: i + 1, provider, seconds: Math.round((Date.now() - t) / 1000), consistent: !!r.consistent, parent: r.parent_smiles || null, image_check: img?.status, image_msg: img?.message, weight_check: mw?.status, weight_calc: mw?.expected, correct_structure: r.parent_smiles === REF };
  log.ocr.push(entry); console.log('OCR', JSON.stringify(entry));
  await shot(`ocr-${i + 1}-${provider}-top`, 'text:Review the resolved structure', { structure: '.molecule', original: '.source-images', smiles: '.smiles-output' }, 'start');
  await shot(`ocr-${i + 1}-${provider}-checks`, 'text:Consistency checks', { checks: 'text:Consistency checks', fail: '.review-check.fail', structure: '.molecule', original: '.source-images' }, 'center');
  if (entry.consistent && entry.correct_structure) { accepted = true; break; }
}
log.image_accepted = accepted;

// 3. If the image route did not give the right structure, go back and use the CAS number and name
if (!accepted) {
  await click(page, '#back-button'); await sleep(500);
  if (await page.$('#remove-image')) { await click(page, '#remove-image'); await sleep(400); }
  await setField(page, f('cas'), '797-63-7'); await setField(page, f('name'), 'levonorgestrel');
  await shot('fallback-cas-name', f('cas'), { cas: f('cas'), name: f('name'), weight: f('molecular_weight') });
  await resolve();
  const s = await sampleState(); log.fallback = { consistent: s.resolution.consistent, parent: s.resolution.parent_smiles, correct_structure: s.resolution.parent_smiles === REF, checks: s.resolution.checks.map(c => [c.field, c.status]) };
  console.log('FALLBACK', JSON.stringify(log.fallback));
  await shot('review-ok-top', 'text:Review the resolved structure', { structure: '.molecule', smiles: '.smiles-output' }, 'start');
  await shot('review-ok-checks', 'text:Consistency checks', { checks: 'text:Consistency checks', structure: '.molecule' });
}

// 4. Properties and sign-off
await click(page, '#primary-button'); await settle(page, () => !!document.querySelector('#estimate-checkbox')); await sleep(500);
await shot('properties-top', 'text:Compound profile', { metrics: '.metrics', profile: 'text:Compound profile' }, 'start');
await shot('properties-ion', 'text:Ionization & lipophilicity', { ion: 'text:Ionization & lipophilicity', table: '.property-table', accept: '#estimate-checkbox' }, 'start');
await shot('properties-accept-before', '#estimate-checkbox', { accept: '#estimate-checkbox', label: '.confirmation' });
await click(page, '#estimate-checkbox'); await sleep(700);
await shot('properties-accepted', '#notice', { notice: '#notice', primary: '#primary-button' });

// 5. First conditions
await click(page, '#primary-button'); await settle(page, () => document.body.innerText.includes('Your first screening condition')); await sleep(500);
await shot('m2-condition', 'text:Your first screening condition', { hero: '.m2-hero', why: 'text:Why this condition?' }, 'start');
await shot('m2-why', 'text:Why this condition?', { why: 'text:Why this condition?', candidates: 'text:Ordered candidates' }, 'start');
await click(page, '#primary-button'); await settle(page, () => !!document.querySelector('#open-m3')); await sleep(400);

// 6. Screening: run 1 has a close neighbouring peak, run 2 verifies the focused gradient
await click(page, '#primary-button'); await settle(page, () => !!document.querySelector('#m3-start')); await sleep(400);
await setField(page, '#a-t0', '0.28'); await setField(page, '#a-dwell', '0.15'); await setField(page, '#a-delay', '0.02');
await click(page, '#m3-start'); await settle(page, () => !!document.querySelector('#a-scenario')); await sleep(500);
const run = async (scenario, tag, done) => {
  await shot(`${tag}-method`, 'text:Recommended method', { method: '.method-summary', step: 'text:1 · Review the method to send' }, 'start');
  await shot(`${tag}-confirm-before`, '#a-prepared', { prepared: '#a-prepared', loaded: '#a-loaded', scenario: '#a-scenario', submit: '#m3-submit' });
  for (const c of ['#a-prepared', '#a-loaded']) await page.$eval(c, el => el.click());
  await page.select('#a-scenario', scenario); await sleep(300);
  await shot(`${tag}-confirm-after`, '#a-prepared', { prepared: '#a-prepared', loaded: '#a-loaded', scenario: '#a-scenario', submit: '#m3-submit' });
  await click(page, '#m3-submit'); await settle(page, done); await sleep(800);
  await shot(`${tag}-result-table`, 'text:Simulated Instrument A peak table', { table: '.property-table', heading: 'text:Simulated Instrument A peak table' }, 'start');
};
await run('poor_resolution', 'run1', () => !!document.querySelector('#m3-next'));
await shot('run1-decision', '.next-method', { next: '.next-method', focused: 'text:Focused gradient' });
await click(page, '#m3-next'); await settle(page, () => !!document.querySelector('#a-scenario')); await sleep(400);
await shot('run2-focused', 'text:Focused gradient', { focused: 'text:Focused gradient' }, 'start');
await run('pass', 'run2', () => { const b = document.querySelector('#primary-button'); return b && !b.disabled && /M4/.test(b.innerText) && document.body.innerText.includes('FOCUSED_PASS'); });
await shot('run2-pass', 'text:FOCUSED_PASS', { verdict: 'text:FOCUSED_PASS', primary: '#primary-button' });
await shot('m3-history', 'text:M3 trial history', { history: '.trial-history' }, 'start');

// 7. Method transfer
await click(page, '#primary-button'); await settle(page, () => !!document.querySelector('#m4-dwell')); await sleep(400);
await shot('m4-empty', '#m4-dwell', { dwell: '#m4-dwell', recovery: '#m4-recovery' });
await setField(page, '#m4-dwell', '1.0'); await sleep(200);
await shot('m4-dwell', '#m4-dwell', { dwell: '#m4-dwell', recovery: '#m4-recovery' });
await page.$eval('#m4-form', form => form.requestSubmit()); await settle(page, () => !!document.querySelector('#m4-accept')); await sleep(500);
await shot('m4-plan', 'text:Calculated preparative recipe', { recipe: 'text:Calculated preparative recipe', method: '.method-summary' }, 'start');
await shot('m4-accept-before', '#m4-accept', { accept: '#m4-accept', save: '#m4-save' });
await page.$eval('#m4-accept', el => el.click()); await sleep(300);
await shot('m4-accept-after', '#m4-accept', { accept: '#m4-accept', save: '#m4-save' });
await click(page, '#m4-save'); await settle(page, () => !!document.querySelector('#open-m5')); await sleep(400);

// 8. The start of the preparative step
await click(page, '#open-m5'); await settle(page, () => !!document.querySelector('#m5-low')); await sleep(500);
await shot('m5-start', '#m5-low', { low: '#m5-low', panel: '#m5-panel' });
await page.$eval('#m5-start-form', form => form.requestSubmit()); await sleep(2500);
await shot('m5-initialized', '#m5-panel', { panel: '#m5-panel', prepared: '#m5-prepared', loaded: '#m5-loaded' }, 'start');
log.m5_text = await page.$eval('#m5-panel', e => e.innerText.replace(/\n+/g, ' | ').slice(0, 1500));
fs.writeFileSync('log.json', JSON.stringify(log, null, 1));
console.log('DONE'); process.exit(0);
