// Run against a local server with the public Kailong sample in its library.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8788';
const status = await (await fetch(`${base}/api/status`)).json();
assert.equal(status.workspace, 'local');
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'huoyan-filing-question-'))}`,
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
  await until(`document.querySelector('#period-claim button[value="model"]')`);
  assert.ok(await ev(`document.querySelector('#period-ai') === null`));
  await ev(`window.originalHero = document.querySelector('.claim-hero');
    window.originalForm = originalHero.querySelector('form');
    window.originalReport = document.querySelector('.period-report');
    window.confirm = () => true;
    window.testQuestion = '毛利率下降是因为哪个产品所以下降了呢';
    originalForm.elements.text.value = testQuestion;
    window.originalFetch = window.fetch;
    window.fetch = async (url, options) => {
      if (!String(url).endsWith('/claim') && !String(url).endsWith('/question')) return originalFetch(url, options);
      window.sentPath = String(url);
      window.sent = JSON.parse(options.body);
      if (sentPath.endsWith('/claim')) return originalFetch(url, options);
      await new Promise(resolve => setTimeout(resolve, 350));
      return new Response(JSON.stringify(window.modeFail ? {status:'model_failed',question:testQuestion} : {
        status: 'answered', question: testQuestion,
        conclusion: '单季同比毛利率由 31.74% 变为 25.69%，下降 6.05 个百分点。不能确认是哪个产品拖累。',
        sources: [{report_id:'${rid}',page:7,evidence_id:'p7'}], findings: [{answer:'整体成本比重上升不能区分是成本变化还是产品结构变化。', source:{report_id:'${rid}',page:7,evidence_id:'p7',quote:'营业成本'}}]
      }), {headers:{'Content-Type':'application/json'}});
    };`);
  assert.equal(await ev(`originalForm.querySelector('button[type="submit"]').value`), 'model');
  await ev('originalForm.requestSubmit()');
  await until(`document.querySelector('[data-claim-output]')?.textContent.includes('正在查找财报原文')`);
  assert.equal(await ev('window.sentPath'), `/api/reports/${rid}/question`);
  assert.deepEqual(await ev('window.sent'), {text: '毛利率下降是因为哪个产品所以下降了呢', consent: true});
  await until(`document.querySelector('.filing-answer-conclusion')?.textContent.includes('6.05 个百分点')`);
  assert.ok(await ev(`document.querySelector('[data-claim-output]').textContent.includes('整体成本比重上升不能区分')`));
  assert.ok(await ev(`originalReport === document.querySelector('.period-report') && originalHero === document.querySelector('.claim-hero')`));
  assert.ok(await ev(`!document.querySelector('[data-claim-output]').textContent.includes('推理跳跃')`));
  await click('[data-claim-output] [data-action="evidence"]');
  await until(`document.querySelector('#modal').open && document.querySelector('#source-page-image')?.naturalWidth > 0`);
  await click('[data-action="close-modal"]');
  await ev('window.modeFail = true');
  await click('#period-claim button[value="model"]');
  await until(`document.querySelector('[data-claim-output] [role="alert"]')?.textContent.includes('调用模型功能暂时失效')`);
  assert.ok(await ev(`!document.querySelector('.filing-answer-conclusion')`));
  await click('#period-claim button[value="rules"]');
  await until(`window.sentPath.endsWith('/claim') && !originalForm.hasAttribute('aria-busy')`);
  assert.deepEqual(await ev('window.sent'), {text: '毛利率下降是因为哪个产品所以下降了呢', rules_only: true});
  assert.ok(await ev(`!document.querySelector('[data-claim-output]').textContent.includes('AI 大模型分析')`));
  await send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  assert.ok(await ev(`document.documentElement.scrollWidth <= innerWidth`), 'Report overflows at mobile width');
  for (const [reportId, annual] of [['cbd0f8de419a4468a5653193fd8cf90a', true], ['7ca9d611da1e487b8728184ae6590ba3', false]]) {
    await send('Page.navigate', {url: `${base}/reports/${reportId}?intro=0`});
    if (annual) {
      await until(`document.querySelector('[data-tab="claim"]')`);
      await click('[data-tab="claim"]');
    }
    await until(`document.querySelector('.claim-form')`);
    await ev(`window.confirm = () => true;
      const form = document.querySelector('.claim-form');
      form.elements.text.value = '营收和利润下降，能说明竞争力变差吗？';
      const realFetch = window.fetch;
      window.fetch = (url, options) => {
        if (String(url).includes('/claim') || String(url).endsWith('/question')) {
          window.sentPath = url;
          window.sent = JSON.parse(options.body);
          return Promise.resolve(new Response(JSON.stringify({status:'answered', question:window.sent.text,
            findings: [{answer:'单期业绩变化不足以判断竞争力。', source:{quote:'营业收入',report_id:'${reportId}',page:2,evidence_id:'p2'}}]})));
        }
        return realFetch(url, options);
      };
      form.querySelector('button[type="submit"]').click()`);
    await until(`document.querySelector('[data-claim-output]')?.textContent.includes('单期业绩变化不足以判断竞争力')`);
    assert.equal(await ev('window.sentPath'), `/api/reports/${reportId}/question`);
    assert.deepEqual(await ev('window.sent'), {text: '营收和利润下降，能说明竞争力变差吗？', consent: true});
  }
  assert.deepEqual(errors, []);
  console.log('Filing question browser check (mocked model response): PASS');
} finally {
  ws?.close();
  edge.kill();
}
