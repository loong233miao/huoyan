// Run against the keyless tests/review_browser_server.py fixture with the real sample library.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8767';
const status = await (await fetch(`${base}/api/status`)).json();
assert.equal(status.model_configured, false, 'Use the keyless fixture');
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'huoyan-periodic-'))}`,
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
    for (let i = 0; i < 120; i++) {
      if (await ev(expression)) return;
      await sleep(100);
    }
    assert.fail(`Timed out: ${expression}`);
  };
  const click = selector => ev(`document.querySelector(${JSON.stringify(selector)}).click()`);
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
  if (process.argv.includes('--reading-guide')) {
    await send('Page.navigate', {url: `${base}/?intro=0`});
    await until(`typeof state !== 'undefined' && state.reports.length`);
    const reportIds = await ev(`({
      annual: state.reports.find(r => r.diagnosis && !r.synthetic && r.source_type === 'pdf')?.id,
      half: state.reports.find(r => r.interim?.code === '002685' && r.interim.half_year && r.interim.year === 2026)?.id,
      quarter: state.reports.find(r => r.interim?.code === '002685' && r.interim.quarter === 3 && r.interim.year === 2026)?.id,
    })`);
    const go = async (id, guide, title) => {
      assert.ok(id, `Missing fixture for ${title}`);
      await send('Page.navigate', {url: `${base}/reports/${id}?intro=0`});
      await until(`document.querySelector('#${guide} h2')?.textContent === '${title}'`);
      await until(`document.querySelector('#${guide} .guide-results h3')?.textContent === '火眼已核对'`);
      assert.equal(await ev(`document.querySelector('#${guide} .guide-method').open`), false);
      await click(`#${guide} .guide-method > summary`);
    };
    const openMatch = async section => {
      await until(`document.querySelector('#${section} .evidence-row [data-action="evidence"]')`);
      await click(`#${section} .evidence-row [data-action="evidence"]`);
      await until(`document.querySelector('#source-page-image')?.naturalWidth > 0`);
      await click('[data-action="close-modal"]');
    };
    const fits = async guide => assert.ok(await ev(`(() => { const r = document.querySelector('#${guide}').getBoundingClientRect(); return r.width > 0 && r.right <= innerWidth; })()`), 'Reading guide overflows');

    await go(reportIds.half, 'period-guide', '半年报速读');
    await click('#period-guide [data-id="period-cumulative"]');
    assert.ok(await ev(`document.querySelector('#period-cumulative')?.open`));
    await click('#period-guide [data-query="应收账款"]');
    await until(`document.querySelector('#period-source')?.open && document.querySelector('#evidence-search')?.value === '应收账款'`);
    await openMatch('period-source');

    await send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await go(reportIds.quarter, 'period-guide', '季报速读');
    await fits('period-guide');
    assert.ok(await ev(`document.querySelector('#period-guide .guide-business').textContent.includes('沿用年报确认的业务驱动')`));
    await click('#period-guide [data-id="period-single"]');
    assert.ok(await ev(`document.querySelector('#period-single')?.textContent.includes('单季表现')`));

    await go(reportIds.annual, 'report-guide', '年报速读');
    await fits('report-guide');
    await click('#report-guide .guide-models > summary');
    await click('#report-guide [data-guide-model="enterprise"] > summary');
    assert.ok(await ev(`document.querySelector('[data-guide-model="enterprise"]').open`));
    await fits('report-guide');
    await click('#report-guide [data-guide-model="enterprise"] [data-query="收入确认"]');
    await until(`document.querySelector('#evidence-search')?.value === '收入确认'`);
    await openMatch('workspace-panel');
    assert.ok(await ev(`document.querySelector('[data-guide-model="enterprise"]').open`));
    await click('#report-guide [data-query="合并利润表"]');
    await until(`document.querySelector('[data-tab="evidence"]')?.getAttribute('aria-selected') === 'true' && document.querySelector('#evidence-search')?.value === '合并利润表'`);
    await openMatch('workspace-panel');
    const zhongji = await ev(`state.reports.find(r => r.interim?.code === '300308' && r.interim.year === 2026 && r.interim.quarter === 3)?.id`);
    await go(zhongji, 'period-guide', '季报速读');
    await until(`document.querySelector('#period-guide .guide-results').textContent.includes('本期销售收入大幅增长带来应收账款相应增加')`);
    await click('#period-guide .guide-results [data-action="evidence"][data-id="p3"]');
    await until(`document.querySelector('#source-page-image')?.naturalWidth > 0`);
    assert.deepEqual(errors, []);
    console.log('Reading guide browser check: PASS');
  } else {
  await send('Page.navigate', {url: `${base}/library?intro=0`});
  const select = (name, value) => ev(`(() => {
    const field = document.querySelector('.catalog-search [name="${name}"]');
    field.value = '${value}'; field.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  const q = kind => `document.querySelectorAll('.catalog-row').length && [...document.querySelectorAll('.catalog-row')].every(row => row.dataset.kind === '${kind}')`;
  await until(`document.querySelector('.catalog-row')`);
  for (const kind of ['q1', 'h1', 'q3', 'annual']) {
    await select('kind', kind);
    await until(q(kind));
  }
  await ev(`document.querySelector('.catalog-search [name="q"]').value = '002685'`);
  await select('kind', 'h1');
  await until(`${q('h1')} && document.querySelector('.catalog-company').textContent.includes('002685')`);
  await click('.catalog-row [data-action="tracking-edit"]');
  await ev(`document.querySelector('form[data-form="tracking"] textarea').value = '利润和现金为什么背离？'`);
  await click('form[data-form="tracking"] [type="submit"]');
  await click('.rs-mast [data-view="tracking"]');
  await until(`location.pathname === '/tracking' && !document.querySelector('.rs-home')`);
  await until(`document.querySelector('#tracking-panel .track-latest')?.textContent.includes('三季报')`);
  assert.ok(await ev(`document.querySelector('#tracking-panel').textContent.includes('利润和现金为什么背离？')`));
  await send('Page.navigate', {url: `${base}/tracking`});
  await until(`document.querySelector('#tracking-panel .track-question')?.textContent.includes('利润和现金为什么背离？')`);
  await click('.nav-item[data-view="library"]');
  await click('[data-action="catalog-mode"][data-id="saved"]');
  await ev(`(() => {
    const field = document.querySelector('#lib-search');
    field.value = '002685'; field.dispatchEvent(new Event('input', {bubbles: true}));
  })()`);
  const library = n => `.lib-card:has(.lib-year) .report-open[data-id="${n}"]`;
  const report = await ev(`state.reports.find(r => r.interim?.code === '002685' && r.interim.half_year && r.interim.year === 2026)`);
  const cardFor = rid => `document.querySelector(${JSON.stringify(library(rid))})?.closest('.lib-card')`;
  assert.ok(await ev(`${cardFor(report.id)}?.querySelector('.lib-figures').textContent.includes('+108.04%')`));
  const q3 = await ev(`state.reports.find(r => r.interim?.code === '002685' && r.interim.quarter === 3 && r.interim.year === 2026)`);
  assert.ok(await ev(`${cardFor(q3.id)}?.querySelector('.lib-figures .down').textContent.includes('-22.84%')`));
  await click(library(report.id));
  await until(`document.querySelector('#period-reading')?.textContent.includes('扩大 6.55 个百分点')`);
  assert.ok(await ev(`document.querySelector('#period-reading [data-action="evidence"]') !== null`));
  assert.ok(await ev(`!document.querySelector('#period-ai') && document.querySelector('#period-claim').textContent.includes('模型未配置')`));
  const kailong = await ev(`state.reports.find(r => r.interim?.code === '002783' && r.interim.year === 2026 && r.interim.quarter === 3)?.id`);
  assert.ok(kailong, 'The screenshot report should be in the test fixture');
  await send('Page.navigate', {url: `${base}/reports/${kailong}?intro=0`});
  await until(`document.querySelector('#period-margin-check')?.textContent.includes('-6.05 个百分点')`);
  assert.ok(await ev(`document.querySelector('#company-overview')?.textContent.includes('民爆行业')`));
  assert.ok(await ev(`document.querySelector('#listing-risk')?.textContent.includes('-95.90%')`));
  assert.ok(await ev(`document.querySelector('#period-product-reference')?.textContent.includes('复混（合）肥料')`));
  // Edge can open its own startup tabs; only count targets opened by this report.
  const pageTargets = async () => (await send('Target.getTargets')).result.targetInfos
    .filter(t => t.openerId === tabs.find(tab => tab.type === 'page').id).map(t => t.targetId).sort();
  const targetsBeforeEvidence = await pageTargets();
  await ev(`window.reportPageBefore = location.href`);
  await click('#period-overview [data-action="paired-evidence"][data-id="p54"]');
  await until(`document.querySelector('#modal').open && document.querySelector('#source-page-image')?.naturalWidth > 0`);
  assert.ok(await ev(`/半年度报告/.test(document.querySelector('.reader-caption').textContent) && document.querySelector('#source-page-image').src.endsWith('/pages/54.png')`));
  await click('[data-action="source-next"]');
  await until(`document.querySelector('#source-page-image')?.src.endsWith('/pages/55.png') && document.querySelector('#source-page-image').naturalWidth > 0`);
  await click('[data-action="close-modal"]');
  assert.ok(await ev(`!document.querySelector('#modal').open && location.href === window.reportPageBefore && state.report.id === '${kailong}'`));
  assert.deepEqual(await pageTargets(), targetsBeforeEvidence, 'Original preview must not open a tab');
  await send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
  assert.ok(await ev(`document.documentElement.scrollWidth <= innerWidth`), 'Report overflows at mobile width');
  assert.deepEqual(errors, []);
  console.log('Periodic browser check: PASS');
  }
} finally {
  ws?.close();
  edge.kill();
}
