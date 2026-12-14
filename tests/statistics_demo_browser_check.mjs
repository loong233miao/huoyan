import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8765';
const profile = mkdtempSync(join(tmpdir(), 'hy-statistics-'));
const directory = 'test-results/statistics-demo';
mkdirSync(directory, { recursive: true });
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', [
  '--headless=new', '--remote-debugging-port=9386', `--user-data-dir=${profile}`, '--no-first-run', 'about:blank',
], { stdio: 'ignore' });
let socket;
try {
  let target;
  for (let attempt = 0; attempt < 80 && !target; attempt += 1) {
    try { target = (await (await fetch('http://127.0.0.1:9386/json')).json()).find(page => page.type === 'page'); } catch {}
    if (!target) await delay(150);
  }
  assert.ok(target, 'Headless Edge did not start');
  socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let sequence = 0;
  const waiting = new Map(), errors = [];
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
    if (waiting.has(message.id)) {
      waiting.get(message.id)(message);
      waiting.delete(message.id);
    }
  });
  const command = async (method, params = {}) => {
    const response = await new Promise(resolve => {
      const id = ++sequence;
      waiting.set(id, resolve);
      socket.send(JSON.stringify({ id, method, params }));
    });
    assert.ok(!response.error, JSON.stringify(response.error));
    return response.result;
  };
  const evaluate = async expression => {
    const response = await command('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    assert.ok(!response.exceptionDetails, JSON.stringify(response.exceptionDetails));
    return response.result.value;
  };
  const until = async expression => {
    for (let attempt = 0; attempt < 90; attempt += 1) {
      if (await evaluate(expression)) return;
      await delay(100);
    }
    throw new Error(`Timed out: ${expression}`);
  };
  const screenshot = async name => {
    await evaluate('document.fonts.ready.then(() => true)');
    const { cssContentSize } = await command('Page.getLayoutMetrics');
    const clip = { x: 0, y: 0, width: cssContentSize.width, height: cssContentSize.height, scale: 1 };
    const { data } = await command('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip });
    writeFileSync(`${directory}/${name}.png`, Buffer.from(data, 'base64'));
  };
  const ready = 'document.querySelector("[data-cloud-total]")?.textContent === "540"';
  const annualReady = 'document.querySelector(".statistics-annual") && Number(document.querySelector("[data-cloud-total]")?.textContent) > 1';
  const pixels = 'document.querySelector(".cloud-window canvas").toDataURL()';
  await command('Page.enable');
  await command('Runtime.enable');
  await command('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1020, deviceScaleFactor: 1, mobile: false });
  await command('Page.navigate', { url: `${base}/?intro=0` });
  await until('!!document.querySelector(".home")');
  await evaluate('document.querySelector(\'[data-view="statistics"]\').click()');
  await until(annualReady);
  assert.equal(await evaluate('location.pathname'), '/statistics');
  assert.equal(await evaluate('document.querySelectorAll("[data-stat-count]").length'), 0);
  const samples = await evaluate(`(() => {
    const cohort = statisticsAnnualCohorts(state.reports).find(item => item.points.length > 1);
    return cohort.points.slice(0, 2).map(({id, name, year}) => ({id, name, year}));
  })()`);
  await command('Page.navigate', { url: `${base}/reports/${encodeURIComponent(samples[0].id)}?intro=0` });
  await until('!!document.querySelector(".report-coordinates")');
  await evaluate('document.querySelector(".report-coordinates").click(); true');
  await until(annualReady);
  assert.equal(await evaluate('new URLSearchParams(location.search).get("focus")'), samples[0].id);
  assert.match(await evaluate('document.querySelector("[data-cloud-readout] h2").textContent'), new RegExp(samples[0].name));
  assert.equal(await evaluate('document.querySelectorAll(".cloud-measures article").length'), 3);
  assert.match(await evaluate('document.querySelector(".cloud-measures p").textContent'), /中位数/);
  await evaluate('document.querySelector(".cloud-sources button").click(); true');
  await until('document.querySelector("#modal").open');
  assert.match(await evaluate('document.querySelector("#modal-title").textContent'), /原件阅读|原文证据/);
  await evaluate('document.querySelector("#modal").close(); true');
  await delay(500);
  await screenshot('annual-desktop');

  await command('Page.navigate', { url: `${base}/compare?ids=${samples.map(sample => encodeURIComponent(sample.id)).join(',')}` });
  await until('!!document.querySelector(".compare-actions a[href^=\'/statistics\']")');
  await evaluate('document.querySelector(".compare-actions a[href^=\'/statistics\']").click(); true');
  await until(annualReady);
  assert.equal(await evaluate('new URLSearchParams(location.search).get("focus").split(",").length'), 2);
  await evaluate(`(() => {
    const year = document.querySelector('[data-cloud-year]');
    if (year.options.length < 2) return;
    year.selectedIndex = (year.selectedIndex + 1) % year.options.length;
    year.dispatchEvent(new Event('change', {bubbles: true}));
  })()`);
  assert.equal(await evaluate('new URLSearchParams(location.search).get("year")'), await evaluate('document.querySelector("[data-cloud-year]").value'));

  await command('Page.navigate', { url: `${base}/statistics?mode=demo` });
  await until(ready);
  assert.equal(await evaluate('document.querySelectorAll("[data-stat-group]").length'), 3);
  await delay(500);
  await screenshot('cloud-desktop');

  const initial = await evaluate(pixels);
  await evaluate('document.querySelector(".cloud-window canvas").focus()');
  await command('Input.dispatchKeyEvent', { type: 'keyDown', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39 });
  await command('Input.dispatchKeyEvent', { type: 'keyUp', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39 });
  await delay(120);
  assert.notEqual(await evaluate(pixels), initial, 'keyboard orbit changes projection');
  await evaluate('document.querySelector("[data-cloud-reset]").click(); document.activeElement.blur()');
  await delay(120);
  assert.equal(await evaluate(pixels), initial, 'reset restores projection');
  await evaluate('document.querySelector("[data-cloud-heat]").click()');
  await delay(120);
  assert.notEqual(await evaluate(pixels), initial, 'turning off heat changes floor pixels');
  await evaluate('document.querySelector("[data-cloud-heat]").click()');
  await evaluate('document.querySelector(\'[data-stat-count="5"]\').click()');
  assert.equal(await evaluate('document.querySelectorAll("[data-stat-group]").length'), 5);
  await evaluate('document.querySelector(\'[data-stat-group="0"]\').click()');
  assert.match(await evaluate('document.querySelector("[data-stat-detail]").textContent'), /C1.*均值/);
  await evaluate('document.querySelector(\'[data-stat-group="0"]\').click()');
  const point = await evaluate(`(async () => {
    const samples = statisticsParsePly(await (await fetch('/static/statistics-cloud.ply')).text());
    const bounds = document.querySelector('.cloud-window canvas').getBoundingClientRect();
    const project = statisticsProjector(bounds.width, bounds.height, statisticsCamera);
    const position = project(statisticsCloudGeometry(samples).world[9]);
    return {x: bounds.left + position.x, y: bounds.top + position.y};
  })()`);
  await delay(120);
  await command('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 });
  await command('Input.dispatchMouseEvent', { type: 'mouseReleased', ...point, button: 'left', clickCount: 1 });
  assert.match(await evaluate('document.querySelector("[data-stat-detail]").textContent'), /样本 \d+.*营收同比.*毛利率/);
  await delay(120);
  const selected = await evaluate(pixels);
  await command('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 });
  await command('Input.dispatchMouseEvent', { type: 'mouseMoved', x: point.x + 102, y: point.y - 34, button: 'left', buttons: 1 });
  await command('Input.dispatchMouseEvent', { type: 'mouseReleased', x: point.x + 102, y: point.y - 34, button: 'left', clickCount: 1 });
  await delay(120);
  assert.notEqual(await evaluate(pixels), selected, 'pointer drag changes projection');
  await screenshot('cloud-orbit');
  const rotated = await evaluate(pixels);
  await command('Input.dispatchMouseEvent', { type: 'mouseWheel', ...point, deltaX: 0, deltaY: -140 });
  await delay(120);
  assert.notEqual(await evaluate(pixels), rotated, 'wheel zoom changes projection');
  await evaluate('document.querySelector(\'[data-view="statistics"]\').click()');
  await until(annualReady);
  await evaluate('history.back()');
  await until(ready);

  await command('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await command('Emulation.setTouchEmulationEnabled', { enabled: true });
  await command('Page.navigate', { url: `${base}/statistics?focus=${encodeURIComponent(samples[0].id)}&year=${samples[0].year}` });
  await until(annualReady);
  assert.equal(await evaluate('!!document.querySelector("#intro")'), false);
  assert.ok(await evaluate('document.documentElement.scrollWidth <= innerWidth'));
  assert.deepEqual(errors, []);
  await delay(500);
  await screenshot('annual-phone');
  await command('Emulation.setDeviceMetricsOverride', { width: 320, height: 720, deviceScaleFactor: 1, mobile: true });
  assert.ok(await evaluate('document.documentElement.scrollWidth <= innerWidth'), '320px layout must not overflow');
  console.log('Annual cloud browser: live cohort, report and compare entry, original evidence, year switch, mock PLY, orbit, and phone layout passed.');
} finally {
  socket?.close();
  edge.kill();
}
