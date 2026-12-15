import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { writeFileSync, mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8771';
assert.equal((await (await fetch(`${base}/api/status`)).json()).model_configured, false);
const directory = 'test-results/v3-final';
mkdirSync(directory, { recursive: true });
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', ['--headless=new', '--remote-debugging-port=9382', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'hy-glass-'))}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
const errors = [], results = [];
try {
  let target;
  for (let i = 0; i < 60 && !target; i++) {
    await sleep(150);
    try { target = (await (await fetch('http://127.0.0.1:9382/json')).json()).find(t => t.type === 'page'); } catch {}
  }
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(resolve => ws.addEventListener('open', resolve, { once: true }));
  let sequence = 0;
  const waiting = new Map();
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (waiting.has(message.id)) { waiting.get(message.id)(message); waiting.delete(message.id); }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
  });
  const send = (method, params = {}) => new Promise(resolve => { const id = ++sequence; waiting.set(id, resolve); ws.send(JSON.stringify({ id, method, params })); });
  const ev = async expression => {
    const response = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    assert.ok(!response.result?.exceptionDetails, response.result?.exceptionDetails?.exception?.description);
    return response.result.result.value;
  };
  const until = async expression => {
    for (let i = 0; i < 70; i++) { if (await ev(expression)) return; await sleep(100); }
    throw new Error(`Timed out: ${expression}`);
  };
  const shot = async name => {
    await sleep(250);
    const response = await send('Page.captureScreenshot', { format: 'png' });
    writeFileSync(`${directory}/${name}.png`, Buffer.from(response.result.data, 'base64'));
  };
  const navigate = async path => {
    await send('Page.navigate', { url: base + path });
    await until('typeof state === "object" && state.reports.length > 0 && !document.querySelector(".loading-message")');
  };
  const click = async selector => {
    await ev(`document.querySelector(${JSON.stringify(selector)}).scrollIntoView({block:'center',behavior:'instant'})`);
    await sleep(600);
    const point = await ev(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); const r = el.getBoundingClientRect(); return {x:r.x+r.width/2,y:r.y+r.height/2}; })()`);
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...point, button: 'left', clickCount: 1 });
  };
  await send('Page.enable'); await send('Runtime.enable');
  for (const [name, width, height] of [['desktop', 1440, 1000], ['laptop', 1024, 900], ['mobile', 390, 844]]) {
    await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: name === 'mobile' });
    await send('Emulation.setTouchEmulationEnabled', { enabled: name === 'mobile' });
    await navigate('/?intro=0');
    await ev('sessionStorage.setItem("hy-entered-original", "1")');
    await sleep(650); await shot(`${name}-home`);
    assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} home overflow`);
    await navigate('/library?intro=0');
    assert.equal(await ev('state.view'), 'library');
    await sleep(650); await shot(`${name}-library`);
    assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} library overflow`);
    assert.equal(await ev('getComputedStyle(document.querySelector(".lib-figures .up")).color'), 'rgb(182, 60, 45)', `${name} positive movement is red`);
    assert.ok(await ev('(() => { const a=[...document.querySelectorAll(".lib-figures .up")]; return a.every(e=>getComputedStyle(e).color===getComputedStyle(a[0]).color); })()'));
    await click('.lib-card .card-menu summary');
    assert.equal(await ev('state.view'), 'library');
    await click('.card-menu[open] [data-action="delete-report"]');
    assert.ok(await ev('document.querySelector("#modal").open'));
    await click('[data-action="close-modal"]');
    assert.ok(await ev('state.reports.length >= 2'));
    await ev('document.querySelectorAll(".card-menu").forEach(el=>el.open=false); document.querySelectorAll(".lib-pick input")[0].click(); document.querySelectorAll(".lib-pick input")[1].click()');
    assert.equal(await ev('state.selected.size'), 2);
    await click('[data-action="run-compare"]');
    await until('state.view === "compare" && !!document.querySelector(".compare-table")');
    await ev('scrollTo(0,0)'); await shot(`${name}-compare`);
    assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} compare overflow`);
    const comparisonURL = await ev('location.pathname+location.search');
    await navigate(comparisonURL);
    assert.equal(await ev('state.compare.reports.length'), 2);
    await navigate('/compare?intro=0');
    assert.ok(await ev('!!document.querySelector(".comparison-preview")'));
    await shot(`${name}-compare-empty`);
    await click('.compare-empty [data-view="library"]');
    await until('state.view === "library"');
    await sleep(650);
    // Click the card's metric, outside the title, to exercise the stretched link.
    await click('.lib-card .lib-figures');
    await until('!!state.report && state.view === "workspace" && !state.busy');
    await ev('scrollTo(0,0)'); await shot(`${name}-report`);
    assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} report overflow`);
    const reportURL = await ev('location.pathname');
    assert.ok(reportURL.startsWith('/reports/'));
    await navigate(reportURL);
    assert.ok(await ev('!!document.querySelector(".cockpit")'));
    assert.ok(await ev('!document.querySelector("[data-tab=ledger],[data-tab=findings],[data-tab=inputs],.advanced-help,.tab-group-label")'), 'retired workflow entries removed');
    await ev('window.keptUpper=[document.querySelector(".cockpit"),document.querySelector(".report-nav")]');
    for (const tab of ['explain', 'bridge', 'claim', 'changes', 'evidence', 'diagnosis']) {
      await ev(`document.querySelector('[data-tab="${tab}"]').click()`);
      await sleep(200);
      assert.ok(await ev('keptUpper.every(e=>e && e.isConnected)'), `${name} ${tab} preserves upper DOM`);
      assert.ok(await ev('!document.querySelector("#report-top .review-desk,#report-top .diagnosis-cards,[data-tab=automatic]")'));
      assert.equal(await ev('document.querySelectorAll(".mt-grid + #report-opinion").length'), tab === 'diagnosis' ? 1 : 0);
      if (tab === 'bridge' && await ev('!!document.querySelector(".wf")')) {
        await ev('document.querySelector("[data-action=bridge-side][data-id=previous]").click()');
        assert.ok(await ev('keptUpper.every(e=>e.isConnected)'), 'period switch preserves upper DOM');
        assert.ok(await ev('!!document.querySelector(".wf-axis") && !!document.querySelector(".wf-grid-line.zero")'));
        assert.equal(await ev('getComputedStyle(document.querySelector(".wf-row.plus .wf-track i")).backgroundColor'), 'rgb(182, 60, 45)');
        assert.equal(await ev('getComputedStyle(document.querySelector(".wf-row.minus .wf-track i")).backgroundColor'), 'rgb(63, 102, 80)');
        assert.ok(await ev('!!document.querySelector(".wf-row.total .wf-arrow.right") && !!document.querySelector(".wf-row.plus .wf-arrow.right") && !!document.querySelector(".wf-row.minus .wf-arrow.left")'), 'totals/increases point right, decreases point left');
        assert.ok(await ev('!document.querySelector(".wf-end")'), 'ambiguous end caps removed');
        assert.ok(await ev(`Array.from(document.querySelectorAll('.wf-track')).every(track=>{
          const zero=track.querySelector('.zero').getBoundingClientRect().left;
          const shaft=track.querySelector('.wf-shaft'); const r=shaft.getBoundingClientRect();
          const head=track.querySelector('.wf-arrow')?.getBoundingClientRect();
          const startsAtZero=Math.abs((shaft.classList.contains('left')?r.right:r.left)-zero)<2;
          return startsAtZero && (!head || (shaft.classList.contains('left') ? head.right<=zero+1 : head.left>=zero-1));
        })`), 'every shaft starts at the same zero reference');
        await ev('document.querySelector(".bridge-flow").scrollIntoView({block:"start",behavior:"instant"})');
        await shot(`${name}-waterfall`);
        assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} waterfall overflow`);
      }
    }
    if (name === 'desktop') {
      await ev(`window.originalFetch=window.fetch; window.originalConfirm=window.confirm; window.confirm=()=>true;
        window.originalStatus={...state.status}; state.status={...state.status,ask:'model',model_configured:true};
        window.fetch=async (url,options)=>{
          if (/\\/(ask|claim|review|analysis)$/.test(String(url))) return new Response(JSON.stringify(
            String(url).endsWith('/analysis') ? {analysis:{mode:'local',summary:'不得替换的结果'},job:{status:'failed'}} :
            String(url).endsWith('/claim') ? {kind:'answer',answer:{model_failed:true,question:'现金怎么样'}} :
            {model_failed:true,question:'现金怎么样',summary:'不得展示的替代答案',blocks:[]}),{status:200,headers:{'Content-Type':'application/json'}});
          return originalFetch(url,options);
        }`);
      await ev(`askHuoyan('现金怎么样')`);
      assert.ok(await ev('document.querySelector(".ask-answer[role=alert]").textContent.includes("调用模型功能暂时失效")'));
      assert.ok(await ev('!document.querySelector(".ask-answer").textContent.includes("不得展示")'));
      await ev('document.querySelector("[data-tab=claim]").click(); document.querySelector(".claim-form textarea").value="现金怎么样"; document.querySelector(".claim-form").requestSubmit()');
      await until('!state.busy && !!document.querySelector(".claim-answer [role=alert]")');
      await ev('document.querySelector("[data-tab=diagnosis]").click()');
      // Directly exercise the delegated model action even when no prior review panel exists.
      await ev('let b=document.createElement("button"); b.dataset.action="model-review"; document.body.append(b); b.click(); b.remove()');
      await until('!state.busy && !!document.querySelector("#modal[open] .review-desk[role=alert]")');
      await ev('document.querySelector("#modal").close()');
      await ev('window.previousMode=state.report.analysis.mode; state.report.analysis.mode="local"; window.previousAnalysis=state.report.analysis; renderAnalystDesk(); document.querySelector("[data-action=run-analyst]").click()');
      await until('state.analystJob?.status === "failed"');
      assert.ok(await ev('state.report.analysis===previousAnalysis && !!document.querySelector(".an-action [role=alert]")'));
      await ev('state.analystJob={status:"running"}; pollAnalyst(state.report.id)');
      assert.ok(await ev('state.analystJob.status==="failed" && state.report.analysis===previousAnalysis'));
      await ev('document.querySelector(".an-action [role=alert]").scrollIntoView({block:"center",behavior:"instant"})');
      await shot('desktop-model-failure');
      await ev('window.fetch=originalFetch; window.confirm=originalConfirm; state.status=originalStatus; state.analystJob=null; state.report.analysis.mode=previousMode');
    }
    assert.equal(await ev('getComputedStyle(document.querySelector(".kpi-delta.up")).color'), 'rgb(182, 60, 45)');
    assert.equal(await ev('getComputedStyle(document.querySelector(".kpi-delta.down")).color'), 'rgb(63, 102, 80)');
    await click('[data-stage="extract"]');
    assert.equal(await ev('document.querySelector("[data-stage=extract]").getAttribute("aria-expanded")'), 'true');
    await click('[data-stage="read"]');
    assert.equal(await ev('document.querySelectorAll(".stage.open").length'), 1);
    await click('[data-stage="read"]');
    await click('.kpi-source');
    await until('document.querySelector("#modal").open');
    await until('!!document.querySelector("#source-page-image") && document.querySelector("#source-page-image").complete');
    assert.ok(await ev('document.querySelector("#source-page-image").naturalWidth > 0'), `${name} PDF page`);
    await ev('document.querySelector("#modal").close()');
    await ev('document.querySelector("[data-nav=report-reading]")?.click()');
    await sleep(700); await shot(`${name}-reading`);
    await ev('document.dispatchEvent(new KeyboardEvent("keydown",{key:"k",ctrlKey:true}))');
    assert.ok(await ev('document.querySelector("#palette").open'));
    await ev('document.querySelector("#palette").close()');
    for (const page of ['rules', 'status']) {
      await navigate(`/${page}?intro=0`); await sleep(600); await shot(`${name}-${page}`);
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), `${name} ${page} overflow`);
      assert.ok(await ev('!/事实账本|人工核查|手动编辑|高级人工核查|确定性核查引擎/.test(document.querySelector("#main-content").textContent)'), `${name} ${page} retired capability copy removed`);
    }
    results.push(`${name}: stable upper DOM on seven tabs and period switching; chart axis, Chinese movement colors, removed manual workflow, navigation, comparison, PDF source and overflow passed`);
  }
  await send('Emulation.setDeviceMetricsOverride', { width:1440, height:1000, deviceScaleFactor:1, mobile:false });
  await send('Emulation.setTouchEmulationEnabled', { enabled:false });
  await navigate('/?intro=0'); await ev('sessionStorage.clear()');
  await send('Page.navigate', { url:base+'/' });
  await until('!!document.querySelector("#intro-cta") || !!document.querySelector(".intro-cta")');
  await sleep(750); await shot('desktop-intro');
  assert.ok(await ev('!document.querySelector(".intro-skip")'), 'skip button removed');
  assert.equal(await ev('document.querySelector("#intro-title").textContent'), '财报写了什么，数字说了什么。');
  await sleep(4000);
  assert.ok(await ev('!!document.querySelector("#intro")'), 'original intro waits for entry');
  await send('Input.dispatchMouseEvent', {type:'mouseMoved',x:1040,y:360});
  await sleep(700);
  const firstReading = await ev('document.querySelector("#intro-canvas").dataset.lensReading');
  assert.ok(firstReading.includes('营业收入'), firstReading);
  await shot('desktop-lens-revenue');
  await send('Input.dispatchMouseEvent', {type:'mouseMoved',x:1040,y:492});
  await sleep(700);
  const secondReading = await ev('document.querySelector("#intro-canvas").dataset.lensReading');
  assert.ok(secondReading.includes('经营现金流'), secondReading);
  assert.notEqual(firstReading, secondReading);
  await shot('desktop-lens-cash');
  await send('Input.dispatchKeyEvent', {type:'keyDown',key:'a',code:'KeyA',windowsVirtualKeyCode:65});
  await until('!document.querySelector("#intro")');
  await navigate('/'); await until('!!document.querySelector("#intro")');
  await click('.intro-cta'); await until('!document.querySelector("#intro")');
  await click('.rs-brand'); await until('!!document.querySelector("#intro")');
  await sleep(4000); assert.ok(await ev('!!document.querySelector("#intro")'), 'replay stays for reading');
  await send('Input.dispatchMouseEvent', {type:'mouseWheel',x:1000,y:500,deltaX:0,deltaY:100});
  assert.ok(await ev('!!document.querySelector("#intro")'), 'original wheel behavior retained');
  await click('.intro-cta');
  await until('!document.querySelector("#intro")');
  await send('Emulation.setEmulatedMedia', { features:[{name:'prefers-reduced-motion',value:'reduce'}] });
  await ev('sessionStorage.clear()'); await navigate('/');
  const canvas = await ev('document.querySelector("#intro-canvas").toDataURL()');
  await sleep(250);
  assert.equal(await ev('document.querySelector("#intro-canvas").toDataURL()'), canvas);
  await send('Input.dispatchKeyEvent', { type:'keyDown', key:'Enter', code:'Enter', windowsVirtualKeyCode:13 });
  await until('!document.querySelector("#intro")');
  await send('Emulation.setEmulatedMedia', {features:[]});
  await send('Emulation.setDeviceMetricsOverride', {width:390,height:844,deviceScaleFactor:1,mobile:true});
  await send('Emulation.setTouchEmulationEnabled', {enabled:true});
  await navigate('/?intro=1');
  const touchCanvas = await ev('document.querySelector("#intro-canvas").toDataURL()');
  assert.ok(await ev('document.querySelector("#intro-canvas").dataset.lensReading.length > 0'));
  await send('Input.dispatchTouchEvent', {type:'touchStart',touchPoints:[{x:280,y:600}]});
  await send('Input.dispatchTouchEvent', {type:'touchEnd',touchPoints:[]});
  await sleep(300);
  assert.equal(await ev('document.querySelector("#intro-canvas").toDataURL()'), touchCanvas, 'touch lens stays fixed');
  await shot('mobile-static-lens');
  await click('.intro-cta');
  await until('!document.querySelector("#intro")');
  for (const [key, code, vkey, ctrlKey] of [[' ', 'Space',32,false],['Tab','Tab',9,false],['k','KeyK',75,true]]) {
    await navigate('/?intro=1');
    await send('Input.dispatchKeyEvent', {type:'keyDown',key,code,windowsVirtualKeyCode:vkey,modifiers:ctrlKey ? 2 : 0});
    await until('!document.querySelector("#intro")');
    assert.ok(await ev('!document.querySelector("#palette").open'), 'intro key must not trigger app shortcuts');
  }
  await navigate('/reports/nonexistent?intro=0');
  assert.ok(await ev('document.querySelector(".route-empty").textContent.includes("不存在")'));
  await navigate('/library?intro=0');
  await send('Network.enable');
  await send('Network.setBlockedURLs', { urls:['*/api/*'] });
  await send('Page.navigate', { url:base+'/?intro=0' });
  await until('document.querySelector("#main-content")?.textContent.includes("本地服务暂不可用")');
  assert.ok(await ev('!/fetch|TypeError|Failed|Windows/.test(document.querySelector("#main-content").textContent)'));
  await send('Network.setBlockedURLs', { urls:[] });
  assert.deepEqual(errors, []);
  results.push('Red up/green down, interactive lens readings, any-key entry, fixed touch lens, reduced motion, missing report and network error sanitization passed');
  results.push('Mocked ask, claim, review, analyst request and background poll failures: visible alerts, no fabricated replacement answer, prior analysis preserved; no paid model calls');
  writeFileSync(`${directory}/verification.json`, JSON.stringify({results, errors},null,2));
  console.log(results.join('\n'));
} finally { ws?.close(); edge.kill(); }
