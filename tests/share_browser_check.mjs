// Read-only public smoke check: no uploads, deletions or model requests.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const config = JSON.parse(readFileSync('data/runtime/sharing/config.json', 'utf8').replace(/^\uFEFF/, ''));
const base = `https://${config.hostname}`;
const authorization = `Basic ${Buffer.from(`${config.username}:${config.password}`).toString('base64')}`;
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--remote-debugging-port=9334',
  `--user-data-dir=${mkdtempSync(join(tmpdir(), 'huoyan-share-'))}`, '--no-first-run', 'about:blank'
], { stdio: 'ignore' });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
try {
  let target;
  for (let i = 0; i < 60 && !target; i++) {
    await sleep(250);
    try { target = (await (await fetch('http://127.0.0.1:9334/json')).json()).find(t => t.type === 'page'); } catch {}
  }
  assert.ok(target, 'Edge starts');
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(resolve => ws.addEventListener('open', resolve, { once: true }));
  let seq = 0;
  const pending = new Map(), errors = [], failures = [];
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (pending.has(message.id)) { pending.get(message.id)(message); pending.delete(message.id); }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
    if (message.method === 'Network.responseReceived' && message.params.response.status >= 400)
      failures.push([message.params.response.url, message.params.response.status]);
  });
  const send = (method, params = {}) => new Promise(resolve => {
    const id = ++seq;
    pending.set(id, resolve);
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evaluate = async expression => {
    const result = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    assert.ok(!result.result?.exceptionDetails, result.result?.exceptionDetails?.text);
    return result.result?.result?.value;
  };
  const waitFor = async expression => {
    for (let i = 0; i < 100; i++) {
      if (await evaluate(expression)) return;
      await sleep(300);
    }
    assert.fail(`Timed out: ${expression}`);
  };
  const screenshot = async name => {
    const result = await send('Page.captureScreenshot', { format: 'png' });
    writeFileSync(`test-results/${name}.png`, Buffer.from(result.result.data, 'base64'));
  };
  await send('Runtime.enable'); await send('Page.enable'); await send('Network.enable');
  await send('Network.setExtraHTTPHeaders', { headers: { Authorization: authorization } });
  await send('Network.setCacheDisabled', { cacheDisabled: true });
  const result = { url: `${base}/?intro=0` };
  for (const [tag, width, height, mobile] of [['desktop', 1440, 1000, false], ['mobile', 390, 844, true]]) {
    await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
    await send('Page.navigate', { url: `${base}/?intro=0` });
    await waitFor("typeof state !== 'undefined' && state.reports.length > 0 && document.querySelector('.lib-card')");
    await evaluate("document.querySelector('[data-view=library]').click()");
    const ids = await evaluate("state.reports.map(r => r.id)");
    result[`${tag}-grid`] = await evaluate("getComputedStyle(document.querySelector('.lib-grid')).display");
    assert.equal(result[`${tag}-grid`], 'grid');
    assert.equal(await evaluate("typeof reviewPanel"), 'function');
    assert.equal(await evaluate("getComputedStyle(document.querySelector('.lib-card')).borderTopStyle"), 'solid');
    result[`${tag}-cards`] = await evaluate("document.querySelectorAll('.lib-card').length");
    result[`${tag}-overflow`] = await evaluate("Math.max(0, document.documentElement.scrollWidth-innerWidth)");
    assert.equal(result[`${tag}-overflow`], 0);
    await sleep(600); await screenshot(`share-fixed-${tag}-library`);
    await evaluate("(() => { const i=document.querySelector('#lib-search'); i.value='300502'; i.dispatchEvent(new Event('input',{bubbles:true})); })()");
    assert.ok(await evaluate("document.querySelectorAll('.lib-card').length > 0 && [...document.querySelectorAll('.lib-code')].every(e => e.textContent==='300502')"));
    await evaluate("(() => { const i=document.querySelector('#lib-search'); i.value='no-such-report'; i.dispatchEvent(new Event('input',{bubbles:true})); })()");
    assert.equal(await evaluate("document.querySelectorAll('.lib-card').length"), 0);
    await evaluate("(() => { const i=document.querySelector('#lib-search'); i.value=''; i.dispatchEvent(new Event('input',{bubbles:true})); })()");
    result[`${tag}-search`] = 'PASS';
    let opened = 0;
    for (const id of ids) {
      await evaluate(`document.querySelector('[data-action="open-report"][data-id="${id}"]').click()`);
      await waitFor("!!document.querySelector('.cockpit') && !state.busy");
      assert.ok(!(await evaluate("document.querySelector('#toast').textContent")).includes('is not defined'));
      opened++;
      if (opened === 1) { await evaluate('scrollTo(0,0)'); await sleep(400); await screenshot(`share-fixed-${tag}-report`); }
      if (await evaluate("!!document.querySelector('.an-reasoning')")) {
        assert.ok(await evaluate("[...document.querySelectorAll('.an-reasoning')].every(d => !d.open)"));
        assert.ok(await evaluate("state.report.analysis.topics.every(t => t.analysis.every(p => [...document.querySelectorAll('.an-reasoning-body .an-why p')].some(e => e.textContent===p)))"), 'all reasoning retained');
        assert.ok(await evaluate("state.report.analysis.topics.every(t => t.suggestions.every(p => [...document.querySelectorAll('.an-next li')].some(e => e.textContent===p)))"), 'all tracking signals retained');
        if (opened === 1 || await evaluate("state.report.profile?.code?.value === '002281'")) {
          await evaluate("document.querySelector('.an-section-guide').scrollIntoView({block:'start'})");
          await sleep(500); await screenshot(`reading-${tag}-topics`);
          await evaluate("document.querySelector('.an-reasoning > summary').click()");
          assert.ok(await evaluate("document.querySelector('.an-reasoning').open"));
          await sleep(200); await screenshot(`reading-${tag}-expanded`);
          await evaluate("document.querySelector('.an-reasoning > summary').click()");
          assert.ok(!(await evaluate("document.querySelector('.an-reasoning').open")));
        }
      }
      if (await evaluate("!!document.querySelector('.an-disclosure')")) {
        assert.ok(await evaluate("[...document.querySelectorAll('.an-disclosure-detail')].every(d => !d.open)"));
        assert.ok(await evaluate("state.report.analysis.semantic.disclosures.every(d => [...document.querySelectorAll('.an-disclosure-body blockquote')].some(e => e.textContent===d.quote))"));
        await evaluate("document.querySelector('.an-reading').scrollIntoView({block:'start'})");
        await sleep(500); await screenshot(`reading-${tag}-sources`);
        await evaluate("document.querySelector('.an-disclosure-detail > summary').click()");
        assert.ok(await evaluate("document.querySelector('.an-disclosure-detail').open"));
        await sleep(200); await screenshot(`reading-${tag}-source-expanded`);
      }
      assert.ok(await evaluate("Math.max(0,document.documentElement.scrollWidth-innerWidth)===0"));
      await evaluate("document.querySelector('[data-view=library]').click()");
    }
    result[`${tag}-reports-opened`] = opened;
  }
  result.errors = errors; result.failedResponses = failures;
  assert.deepEqual(errors, []);
  assert.deepEqual(failures, []);
  writeFileSync('test-results/share-fixed-browser.json', JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
} finally {
  ws?.close(); edge.kill();
}
