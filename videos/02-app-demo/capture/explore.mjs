import { open, dump, setField, click, idle, sleep } from './lib.mjs';
const { browser, page } = await open();
page.on('dialog', d => d.accept());
await dump(page, 'start');
const f = n => `#registration-form [name="${n}"]`;
await setField(page, f('salt_form'), 'free form'); await setField(page, f('crude_mg'), '100'); await setField(page, f('solvent'), 'DMSO');
await setField(page, '#registration-form [name="conc_mg_mL"], #registration-form [name="concentration"], #registration-form input[name*="conc"]', '50').catch(e => console.log('conc field?', e.message));
await setField(page, f('target_purity_pct'), '95'); await setField(page, f('deliver_mg'), '20');
await setField(page, f('smiles'), 'CC[C@]12CC[C@H]3[C@@H](CCC4=CC(=O)CC[C@H]34)[C@@H]1CC[C@@]2(O)C#C'); await setField(page, f('molecular_weight'), '312.4');
console.log(await page.$$eval('#registration-form input, #registration-form select, #registration-form textarea', els => els.map(e => e.name || e.id).join(',')));
const prim = async (label) => { console.log('>>> primary:', await page.$eval('#primary-button', b => b.innerText.trim() + (b.disabled ? ' (off)' : ''))); await click(page, '#primary-button'); await sleep(900); await idle(page); await dump(page, label); };
await prim('structure review'); await prim('properties');
await click(page, '#estimate-checkbox'); await dump(page, 'estimate ticked');
await prim('M2?'); await prim('M2 next?'); await prim('M3?');
const text = async (sel = 'main') => console.log(await page.$eval(sel, m => m.innerText.replace(/\n+/g, ' | ').slice(0, 2200)));
const opts = async sel => console.log(sel, await page.$eval(sel, s => [...s.options].map(o => o.value + '=' + o.text).join(' ; ')));
await setField(page, '#a-t0', '0.28'); await setField(page, '#a-dwell', '0.15'); await setField(page, '#a-delay', '0.02');
await click(page, '#m3-start'); await sleep(800); await dump(page, 'M3 started'); await text('#m3-content'); await opts('#a-scenario');
const run = async (scenario, label) => {
  for (const c of ['#a-prepared', '#a-loaded']) await page.$eval(c, el => { if (!el.checked) el.click(); });
  console.log('volume', await page.$eval('#a-volume', e => e.value), 'pos', await page.$eval('#a-position', e => e.value), 'conc', await page.$eval('#a-conc', e => e.value).catch(() => '-'));
  if (!(await page.$eval('#a-volume', e => e.value))) await setField(page, '#a-volume', '1');
  if (!(await page.$eval('#a-position', e => e.value))) await setField(page, '#a-position', 'A1');
  await page.select('#a-scenario', scenario); await sleep(200);
  await click(page, '#m3-submit'); await sleep(6000); await idle(page);
  await dump(page, label); await text('#m3-content'); await page.screenshot({ path: `explore-${label}.png` });
};
await run('poor_resolution', 'run1');
if (await page.$('#m3-next')) { await click(page, '#m3-next'); await sleep(500); await dump(page, 'verify setup'); await text('#m3-content'); await run('pass', 'run2'); }
await click(page, '#primary-button'); await sleep(900); await dump(page, 'M4'); await text('#m4-panel');
await setField(page, '#m4-dwell', '1.0'); await page.$eval('#m4-form', f => f.requestSubmit()); await sleep(1200); await idle(page); await dump(page, 'M4 preview'); await text('#m4-panel');
if (await page.$('#m4-accept')) { await page.$eval('#m4-accept', e => e.click()); await click(page, '#m4-save'); await sleep(900); await dump(page, 'M4 saved'); }
if (await page.$('#open-m5')) { await click(page, '#open-m5'); await sleep(900); await dump(page, 'M5'); await text('#m5-panel'); await page.screenshot({ path: 'explore-m5.png' }); }
await browser.close();
