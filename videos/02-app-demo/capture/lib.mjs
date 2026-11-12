// Drives the real app in headless Chrome and saves screenshots. No results are staged.
import { createRequire } from 'node:module';
const puppeteer = createRequire(import.meta.url)('/Users/xiewenjun/.npm/_npx/702923228c2ce1e6/node_modules/puppeteer-core');
export const BASE = 'http://localhost:8790';
export async function open() {
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new', args: ['--hide-scrollbars'] });
  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 720, deviceScaleFactor: 2 });
  await page.goto(BASE, { waitUntil: 'networkidle0' });
  return { browser, page };
}
export const sleep = ms => new Promise(r => setTimeout(r, ms));
export async function idle(page, ms = 500, timeout = 4000) { try { await page.waitForNetworkIdle({ idleTime: ms, timeout }); } catch {} await sleep(250); }
export async function settle(page, test, timeout = 150000) { await page.waitForFunction(test, { timeout, polling: 300 }); await sleep(400); }
export async function dump(page, label) {
  const info = await page.evaluate(() => {
    const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !el.closest('[hidden]') && !el.closest('dialog:not([open])'); };
    const t = el => (el.innerText || el.value || '').trim().replace(/\s+/g, ' ').slice(0, 70);
    return {
      notice: document.querySelector('#notice')?.hidden ? '' : t(document.querySelector('#notice')),
      h: [...document.querySelectorAll('main h1, main h2')].filter(vis).map(t),
      buttons: [...document.querySelectorAll('main button, .actionbar button')].filter(vis).map(b => `${b.id ? '#' + b.id : ''}[${t(b)}]${b.disabled ? '(off)' : ''}`),
      inputs: [...document.querySelectorAll('main input, main select, main textarea')].filter(vis).map(i => `${i.id ? '#' + i.id : ''}${i.name ? '@' + i.name : ''}:${i.type}${i.type === 'checkbox' ? (i.checked ? '=on' : '=off') : ''}`),
    };
  });
  console.log(`\n### ${label}\n notice: ${info.notice}\n h: ${info.h.join(' | ')}\n buttons: ${info.buttons.join(' ')}\n inputs: ${info.inputs.join(' ')}`);
}
export async function setField(page, sel, value) {
  await page.$eval(sel, (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }, value);
}
export async function click(page, sel) { await page.$eval(sel, el => { el.scrollIntoView({ block: 'center' }); el.click(); }); await idle(page); }
