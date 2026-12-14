// Run against a local server with the public Kailong sample in its library.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8786';
const status = await (await fetch(`${base}/api/status`)).json();
assert.equal(status.workspace, 'local');
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'huoyan-listing-'))}`,
  '--no-first-run', '--no-default-browser-check', 'about:blank',
], {stdio: ['ignore', 'ignore', 'pipe'], windowsHide: true});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
try {
  const debugPort = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Edge did not start')), 10000);
    edge.once('error', reject);
    edge.once('exit', code => { clearTimeout(timeout); reject(new Error(`Edge exited: ${code}`)); });
    edge.stderr.on('data', chunk => {
      const match = String(chunk).match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/);
      if (match) { clearTimeout(timeout); resolve(match[1]); }
    });
  });
  const tabs = await (await fetch(`http://127.0.0.1:${debugPort}/json`)).json();
  ws = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, {once: true});
    ws.addEventListener('error', reject, {once: true});
  });
  let seq = 0;
  const pending = new Map(), errors = [];
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (pending.has(message.id)) { pending.get(message.id)(message); pending.delete(message.id); }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
  });
  const send = (method, params = {}) => new Promise(resolve => {
    const id = ++seq; pending.set(id, resolve); ws.send(JSON.stringify({id, method, params}));
  });
  const ev = async expression => {
    const {result} = await send('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
    assert.ok(!result.exceptionDetails, result.exceptionDetails?.exception?.description);
    return result.result.value;
  };
  const until = async expression => {
    for (let i = 0; i < 500; i++) {
      if (await ev(expression)) return;
      await sleep(100);
    }
    assert.fail(`Timed out: ${expression}`);
  };
  const click = selector => ev(`document.querySelector(${JSON.stringify(selector)}).click()`);
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
  const rid = '84c116b6139b4defba470978a0d1854f';
  await send('Page.navigate', {url: `${base}/reports/${rid}?intro=0`});
  await until(`document.querySelector('.listing-group') && document.querySelector('#report-listing-rules').getAttribute('aria-busy') === 'false'`);
  assert.ok(await ev(`document.querySelector('.listing-group').textContent.includes('353,793,786.70')`));
  assert.ok(await ev(`document.querySelector('a[href$="#page=76"].evidence-tag').href.includes('1225189804.PDF')`));
  assert.ok(await ev(`document.querySelector('#report-listing-rules').textContent.includes('证据不足')`));
  await click('.listing-group:nth-child(3) summary');
  assert.ok(await ev(`document.querySelector('.listing-group:nth-child(3)[open]').textContent.includes('最低收盘总市值')`));
  assert.ok(await ev(`document.querySelector('.listing-group:nth-child(3)[open]').textContent.includes('32,700')`));
  await click('.listing-extra:last-child summary');
  await click('#listing-risk [data-action="market-risk"]');
  await until(`document.querySelector('#report-market-notices .market-notices')`);
  assert.ok(await ev(`document.querySelector('.listing-group:nth-child(3)').open`), 'Announcement fetch must not rerender the rules');
  await send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  assert.ok(await ev(`document.documentElement.scrollWidth <= innerWidth`), 'Report overflows at mobile width');
  assert.deepEqual(errors, []);
  console.log('Listing browser check: PASS');
} finally {
  ws?.close();
  edge.kill();
}
