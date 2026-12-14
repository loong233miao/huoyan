// Visual check for the opening stage and the themed workspace (isolated keyless fixture, no model calls).
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { writeFileSync, mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8767';
const status = await (await fetch(`${base}/api/status`)).json();
if (status.model_configured) throw new Error('Use the keyless isolated fixture.');
mkdirSync('test-results/stage', { recursive: true });
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', ['--headless=new', '--remote-debugging-port=9338', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'huoyan-stage-'))}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws; const errors = []; const out = {};
try {
  let target;
  for (let i = 0; i < 60 && !target; i++) { await sleep(200); try { target = (await (await fetch('http://127.0.0.1:9338/json')).json()).find(t => t.type === 'page'); } catch {} }
  ws = new WebSocket(target.webSocketDebuggerUrl); await new Promise(r => ws.addEventListener('open', r, { once: true }));
  let seq = 0; const wait = new Map();
  ws.addEventListener('message', e => { const m = JSON.parse(e.data); if (wait.has(m.id)) { wait.get(m.id)(m); wait.delete(m.id); } if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); });
  const send = (method, params = {}) => new Promise(r => { const id = ++seq; wait.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
  const ev = async x => { const m = await send('Runtime.evaluate', { expression: x, awaitPromise: true, returnByValue: true }); assert.ok(!m.result.exceptionDetails, m.result.exceptionDetails?.text); return m.result.result.value; };
  const shot = async n => { const m = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(`test-results/stage/${n}.png`, Buffer.from(m.result.data, 'base64')); };
  await send('Page.enable'); await send('Runtime.enable');
  for (const [tag, w, h, mobile] of [['desktop', 1440, 900, false], ['laptop', 1024, 768, false], ['mobile', 390, 844, true]]) {
    await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile });
    await send('Page.navigate', { url: `${base}/` }); await sleep(600);
    await ev('sessionStorage.clear()');
    await send('Page.navigate', { url: `${base}/` }); await sleep(2200);
    out[`${tag}-intro`] = await ev('!!document.querySelector("#intro") && getComputedStyle(document.querySelector("#intro")).display !== "none"');
    out[`${tag}-intro-title`] = await ev('document.querySelector("#intro-title").textContent');
    await shot(`${tag}-intro-1`);
    if (!mobile) { await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: Math.round(w * .62), y: Math.round(h * .45) }); await sleep(700); }
    await sleep(1600);
    out[`${tag}-single`] = await ev('!document.querySelector("[data-intro-go], #intro-num, .intro-progress") && document.querySelectorAll("#intro h1").length === 1');
    out[`${tag}-title-fits`] = await ev('(() => { const r = document.querySelector("#intro-title").getBoundingClientRect(); return r.right <= innerWidth && r.left >= 0; })()');
    await shot(`${tag}-intro-2`);
    await ev('document.querySelector(".intro-cta").click()'); await sleep(450);
    await shot(`${tag}-intro-leaving`);
    await sleep(1800);
    out[`${tag}-entered`] = await ev('!document.querySelector("#intro") && !document.documentElement.classList.contains("intro-open")');
    out[`${tag}-home-overflow`] = await ev('document.documentElement.scrollWidth - innerWidth');
    await shot(`${tag}-home`);
    await send('Page.navigate', { url: `${base}/` }); await sleep(1500);
    out[`${tag}-skip-on-return`] = await ev('!document.querySelector("#intro")');
    await ev('document.dispatchEvent(new KeyboardEvent("keydown", {key: "k", ctrlKey: true}))'); await sleep(400);
    out[`${tag}-palette`] = await ev('document.querySelector("#palette").open && document.querySelectorAll(".pal-item").length');
    await ev('(() => { const i = document.querySelector("#pal-input"); i.value = "300502"; i.dispatchEvent(new Event("input", {bubbles: true})); })()'); await sleep(200);
    out[`${tag}-palette-filter`] = await ev('[...document.querySelectorAll(".pal-item small")].every(e => e.textContent === "300502")');
    await shot(`${tag}-palette`);
    await ev('document.querySelector("#pal-input").dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}))'); await sleep(1800);
    out[`${tag}-palette-opened-report`] = await ev('!!state.report && state.report.profile?.code?.value === "300502"');
    await ev('scrollTo(0,0)'); await sleep(500); await shot(`${tag}-report`);
    await ev('document.querySelector("[data-view=library]").click()'); await sleep(1200);
    out[`${tag}-library-cards`] = await ev('document.querySelectorAll(".lib-card").length');
    out[`${tag}-library-overflow`] = await ev('document.documentElement.scrollWidth - innerWidth');
    await shot(`${tag}-library`);
    for (const v of ['rules', 'status']) { await ev(`document.querySelector('[data-view=${v}]').click()`); await sleep(1400); await ev('scrollTo(0,0)'); await sleep(300); out[`${tag}-${v}-overflow`] = await ev('document.documentElement.scrollWidth - innerWidth'); await shot(`${tag}-${v}`); }
  }
  out.englishKickers = await ev(`(() => { document.querySelector('[data-view=rules]').click(); return /[A-Z]{4,} [A-Z]{3,}/.test(document.querySelector('#main-content').textContent); })()`);
  out.errors = errors;
  console.log(JSON.stringify(out, null, 2));
  for (const t of ['desktop', 'laptop', 'mobile']) {
    assert.ok(out[`${t}-intro`] && out[`${t}-entered`] && out[`${t}-skip-on-return`], `${t} intro flow`);
    assert.ok(out[`${t}-palette`] > 0 && out[`${t}-palette-filter`] && out[`${t}-palette-opened-report`], `${t} palette`);
    assert.ok(out[`${t}-home-overflow`] <= 0); assert.ok(out[`${t}-library-overflow`] <= 0); assert.ok(out[`${t}-rules-overflow`] <= 0 && out[`${t}-status-overflow`] <= 0);
    assert.ok(out[`${t}-single`] && out[`${t}-title-fits`], `${t} single slogan`);
    assert.equal(out[`${t}-intro-title`], '财报写了什么，数字说了什么。');
  }
  assert.equal(out.englishKickers, false);
  assert.deepEqual(errors, []);
  console.log('Stage browser check: PASS');
} finally { ws?.close(); edge.kill(); }

