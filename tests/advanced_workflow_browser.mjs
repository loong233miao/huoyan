import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { writeFileSync, mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = process.env.HUOYAN_TEST_BASE_URL || 'http://127.0.0.1:8772';

const directory = 'test-results/advanced-walkthrough';
mkdirSync(directory, { recursive: true });
const edge = spawn('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', ['--headless=new', '--remote-debugging-port=9385', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'hy-glass-'))}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let ws;
const errors = [], results = [];
try {
  let target;
  for (let i = 0; i < 60 && !target; i++) {
    await sleep(150);
    try { target = (await (await fetch('http://127.0.0.1:9385/json')).json()).find(t => t.type === 'page'); } catch {}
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
  await send('Emulation.setDeviceMetricsOverride', {width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate', {url:base+'/?intro=0'});
  await until('typeof state === "object" && typeof metricEditor === "function" && !document.querySelector(".loading-message")');
  await ev('sessionStorage.setItem("hy-entered-original","1")');
  const demo = await (await fetch(base+'/api/reports/demo', {method:'POST'})).json();
  const rid = demo.id;
  const originalClaims = structuredClone(demo.claims);
  const existingMetrics = structuredClone(demo.metrics);
  const saved = await fetch(`${base}/api/reports/${rid}/inputs`, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({metrics:[],claims:[]})});
  assert.equal(saved.status, 200);
  await navigate(`/reports/${rid}`);
  await ev('document.querySelector("[data-tab=inputs]").click();document.querySelector(".workspace-panel").scrollIntoView({block:"start",behavior:"instant"})');
  const fill = async (formId, values) => ev(`(() => {const f=document.getElementById(${JSON.stringify(formId)}); for(const [key,value] of Object.entries(${JSON.stringify(values)})){const el=f.elements.namedItem(key); if(el.type==='checkbox')el.checked=value;else el.value=value;}return f.checkValidity();})()`);
  const submit = async formId => {
    await ev(`document.getElementById(${JSON.stringify(formId)}).requestSubmit()`);
    await until('!state.busy && !document.querySelector("#modal").open');
  };
  await click('[data-action=add-metric]');
  const metric = existingMetrics.find(m=>m.id==='revenue');
  const metricFields = Object.fromEntries(Object.entries(metric).filter(([key])=>!['id','confirmed'].includes(key)));
  metricFields.previous_evidence_id='e2'; metricFields.confirmed=false; metricFields.paraphrase='';
  assert.equal(await fill('metric-form',metricFields),true);
  await shot('01-metric-input');
  await submit('metric-form');
  const mid = await ev('state.report.metrics[0].id');
  await click('[data-action=add-claim]');
  const claim = originalClaims.find(c=>c.id==='c1');
  const claimFields = {...Object.fromEntries(Object.entries(claim).filter(([key])=>key!=='id')),metric_id:mid,unit:'万元',confirmed:true};
  assert.equal(await fill('claim-form',claimFields),true);
  await shot('02-claim-input');
  await submit('claim-form');
  await ev('document.querySelector("[data-tab=ledger]").click();document.querySelector(".workspace-panel").scrollIntoView({block:"start",behavior:"instant"})');
  assert.equal(await ev('state.report.ledger.length'),3);
  assert.ok(await ev('state.report.ledger.some(f=>!f.human_confirmed)'));
  await shot('03-ledger-unconfirmed');
  await ev('document.querySelector("[data-tab=findings]").click();document.querySelector("[data-action=analyze]").click()');
  await until('!state.busy && state.report.findings.length===1');
  assert.equal(await ev('state.report.findings[0].status'),'insufficient');
  await shot('04-insufficient');
  await ev('document.querySelector("[data-tab=inputs]").click()');
  await click('[data-action=edit-metric]');
  await fill('metric-form',{confirmed:true});
  await submit('metric-form');
  assert.equal(await ev('state.report.findings.length'),0, 'editing invalidates old conclusions');
  await ev('document.querySelector("[data-tab=ledger]").click();document.querySelector(".workspace-panel").scrollIntoView({block:"start",behavior:"instant"})');
  assert.ok(await ev('state.report.ledger.every(f=>f.ready)'));
  assert.equal(await ev('state.report.ledger.find(f=>f.role==="current").normalized_cny'),'1286400000');
  await shot('05-ledger-ready');
  await ev('document.querySelector("[data-tab=findings]").click();document.querySelector("[data-action=analyze]").click()');
  await until('!state.busy && state.report.findings.length===1');
  const finding = await ev('state.report.findings[0]');
  assert.equal(finding.status,'mismatch'); assert.equal(finding.actual,'22.51');
  await ev('document.querySelector(".finding").scrollIntoView({block:"center",behavior:"instant"})');
  await shot('06-mismatch');
  await click('[data-action=finding]'); await shot('07-formula');
  await ev('document.querySelector("#modal").close()');
  // Preserve a complete second example with all three original synthetic claims.
  const fullDemo = await (await fetch(base+'/api/reports/demo', {method:'POST'})).json();
  const fullResult = await (await fetch(`${base}/api/reports/${fullDemo.id}/analyze`,{method:'POST'})).json();
  assert.deepEqual(fullResult.findings.map(f=>f.status),['mismatch','mismatch','consistent']);
  const automaticDemo = await (await fetch(base+'/api/reports/diagnosis-demo',{method:'POST'})).json();
  await navigate(`/reports/${automaticDemo.id}`);
  await ev('document.querySelector("[data-tab=diagnosis]").click(); document.querySelector(".workspace-panel").scrollIntoView({block:"start",behavior:"instant"})');
  assert.equal(await ev('document.querySelectorAll("[data-tab=automatic], .auto-card").length'),0);
  assert.equal(await ev('state.report.automatic.items.length'),3);
  await shot('08-diagnosis');
  const result = {manual_url:`${base}/reports/${rid}`,three_checks_url:`${base}/reports/${fullDemo.id}`,automatic_url:`${base}/reports/${automaticDemo.id}`,metric_fields:metricFields,claim_fields:claimFields,unconfirmed:'insufficient',confirmed:finding,three_checks:fullResult.findings.map(f=>({text:f.claim.text,stated:f.claim.stated,actual:f.actual,status:f.status,formula:f.formula})),automatic:automaticDemo.automatic,errors};
  writeFileSync(`${directory}/result.json`,JSON.stringify(result,null,2));
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({manual_url:result.manual_url,three_checks_url:result.three_checks_url,automatic_url:result.automatic_url,unconfirmed:result.unconfirmed,actual:finding.actual,status:finding.status,three_checks:result.three_checks,automatic:result.automatic.items.map(i=>({label:i.label,actual_growth:i.actual_growth,status:i.status}))},null,2));
} finally { ws?.close(); edge.kill(); }
