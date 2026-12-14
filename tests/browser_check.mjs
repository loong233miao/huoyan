// Headless Edge smoke check over CDP: renders key views, captures screenshots, reports overflow and JS errors.
// Use an isolated keyless server; refuse to submit prompts to a configured model.
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const baseURL = process.env.HUOYAN_TEST_BASE_URL || "http://127.0.0.1:8767";
const status = await (await fetch(`${baseURL}/api/status`)).json();
if (status.ask !== 'rules' || status.model_configured) throw new Error('Browser tests require a keyless isolated server; no paid calls allowed.');
const port = 9333;
const profile = mkdtempSync(join(tmpdir(), "huoyan-edge-"));
const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "--no-first-run", "about:blank"], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) {
  await sleep(250);
  try { target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === "page"); } catch { /* not up yet */ }
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener("open", r, { once: true }));
let seq = 0; const pending = new Map(); const errors = [];
ws.addEventListener("message", e => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push(m.params.args.map(a => a.value ?? a.description).join(" "));
});
const send = (method, params = {}) => new Promise(r => { const id = ++seq; pending.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async expr => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const shot = async name => { const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false }); writeFileSync(`test-results/${name}.png`, Buffer.from(r.result.data, "base64")); };
const size = (width, height, mobile = false) => send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });

await send("Runtime.enable"); await send("Page.enable");
const report = {};
async function visit(width, height, mobile, tag) {
  await size(width, height, mobile);
  await send("Page.navigate", { url: `${baseURL}/?intro=0` });
  await sleep(1800);
  report[`${tag}-home-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v3-${tag}-home`);
  await evaluate(`document.querySelector('[data-view="library"]').click()`); await sleep(700);
  await evaluate(`[...document.querySelectorAll('[data-action="toggle-compare"]:not(:disabled)')].slice(0,4).forEach(b => b.click())`); await sleep(400);
  report[`${tag}-library-cards`] = await evaluate("document.querySelectorAll('.lib-card').length");
  report[`${tag}-library-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v3-${tag}-library`);
  await evaluate(`document.querySelector('[data-action="run-compare"]').click()`); await sleep(1200);
  report[`${tag}-compare-cols`] = await evaluate("document.querySelectorAll('.compare-table thead th').length");
  report[`${tag}-compare-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v3-${tag}-compare`);
  await evaluate(`document.querySelector('.compare-table thead button').click()`); await sleep(1500);
  report[`${tag}-cockpit`] = await evaluate("document.querySelector('.cockpit h1')?.textContent");
  report[`${tag}-kpis`] = await evaluate("[...document.querySelectorAll('.kpi > strong')].map(e => e.textContent).join(' | ')");
  report[`${tag}-report-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("scrollTo(0,0)"); await sleep(900);
  await shot(`v3-${tag}-cockpit`);
  await evaluate(`document.querySelector('.signal.attention, .signal')?.click()`); await sleep(1200);
  report[`${tag}-jump-flash`] = await evaluate("!!document.querySelector('.diagnosis-card.flash')");
  await evaluate(`(() => { const f = document.querySelector('[data-form="fulltext"]'); f.elements.q.value = '存货'; f.requestSubmit(); })()`); await sleep(1200);
  report[`${tag}-search-summary`] = await evaluate("document.querySelector('.search-summary')?.textContent");
  report[`${tag}-marks`] = await evaluate("document.querySelectorAll('#evidence-list mark').length");
  await shot(`v3-${tag}-search`);
  await evaluate(`document.querySelector('[data-action="page"]')?.click()`); await sleep(2500);
  report[`${tag}-reader-open`] = await evaluate("document.querySelector('#modal').open && !!document.querySelector('#source-page-image')");
  await evaluate("document.querySelector('#modal').close()");
  await lenses(tag);
}

// v0.4: open a report that has a prior year in the library, then walk the three lens tabs.
async function lenses(tag) {
  const ids = await evaluate(`fetch("/api/reports").then(r => r.json()).then(list => list.filter(r => r.profile?.code?.value === "300502").sort((a, b) => b.profile.year.value - a.profile.year.value).map(r => r.id))`);
  await evaluate(`document.querySelector('[data-view="library"]').click()`); await sleep(600);
  await evaluate(`document.querySelector('[data-action="open-report"][data-id="${ids[0]}"]').click()`); await sleep(1500);
  report[`${tag}-lens-strip`] = await evaluate("[...document.querySelectorAll('.lens strong')].map(e => e.textContent).join(' | ')");
  await evaluate("document.querySelector('.analyst-desk')?.scrollIntoView({block: 'start'})"); await sleep(900);
  report[`${tag}-analyst-cards`] = await evaluate("document.querySelectorAll('.an-card').length");
  report[`${tag}-analyst-pattern`] = await evaluate("document.querySelector('.an-stamp')?.textContent");
  report[`${tag}-analyst-no-homework`] = await evaluate("!/请核实|自行核实|怎么验证|反证|追问清单/.test(document.querySelector('#main-content').textContent)");
  report[`${tag}-analyst-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v7-${tag}-analyst`);
  await evaluate("scrollTo(0,0)"); await sleep(600);
  await shot(`v4-${tag}-cockpit`);
  await evaluate(`document.querySelector('[data-tab="diagnosis"]').click()`); await sleep(500);
  await evaluate(`document.querySelector('.mt-grid')?.scrollIntoView({block: 'start'})`); await sleep(600);
  report[`${tag}-metric-tiles`] = await evaluate("document.querySelectorAll('.mt-grid .mt-tile').length");
  report[`${tag}-metric-no-pp`] = await evaluate("!/\\dpp/.test(document.querySelector('.mt-grid')?.textContent || 'x0pp')");
  report[`${tag}-metric-sample`] = await evaluate("document.querySelector('.mt-grid .mt-read')?.textContent");
  await shot(`v9-${tag}-metric-tiles`);
  await evaluate(`(() => { const d = document.querySelector('#signal-growth .diagnosis-evidence'); d.open = true; document.querySelector('#signal-growth').scrollIntoView({block: 'start'}); })()`); await sleep(700);
  report[`${tag}-readable-values`] = await evaluate("document.querySelectorAll('#signal-growth .diagnosis-fact-values').length");
  report[`${tag}-raw-removed`] = await evaluate("document.querySelectorAll('.diagnosis-raw').length === 0");
  report[`${tag}-plain-explanation`] = await evaluate("!!document.querySelector('.diagnosis-fact-meaning') && !!document.querySelector('.diagnosis-fact-change')");
  report[`${tag}-diagnosis-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v4-${tag}-readable-facts`);

  await evaluate(`document.querySelector('.lens[data-id="bridge"]').click()`); await sleep(1400);
  report[`${tag}-bridge-rows`] = await evaluate("document.querySelectorAll('.wf-row').length");
  report[`${tag}-bridge-ratio`] = await evaluate("document.querySelector('.bridge-ratio strong')?.textContent");
  report[`${tag}-bridge-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await shot(`v4-${tag}-bridge`);
  await evaluate(`document.querySelector('[data-tab="claim"]').click()`); await sleep(500);
  await evaluate(`(() => { const f = document.querySelector('[data-form="claim"]'); f.elements.text.value = "收入增加，但是净利润却没有明显增长，说明企业增速变缓，可能接近周期末期，股价即将下跌"; f.requestSubmit(); })()`); await sleep(1600);
  report[`${tag}-claim-atoms`] = await evaluate("[...document.querySelectorAll('.atom .verdict')].map(e => e.textContent).join(' | ')");
  report[`${tag}-claim-leaps`] = await evaluate("[...document.querySelectorAll('.leap h4')].map(e => e.textContent).join(' | ')");
  report[`${tag}-claim-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("document.querySelector('.claim-hero')?.scrollIntoView()"); await sleep(700);
  await shot(`v4-${tag}-claim`);
  await evaluate(`(() => { const f = document.querySelector('[data-form="claim"]'); f.elements.text.value = '适合投资吗'; f.requestSubmit(); })()`); await sleep(900);
  report[`${tag}-general-answer`] = await evaluate("!!document.querySelector('.claim-answer .ask-answer') && !document.querySelector('.claim-score') && document.querySelector('.claim-answer').textContent.includes('不预测')");
  await evaluate("document.querySelector('.claim-answer').scrollIntoView({block:'start'})"); await sleep(400);
  await shot(`automatic-question-${tag}`);
  await evaluate("document.querySelector('.claim-answer [data-action=\"ask-intent\"]')?.click()"); await sleep(700);
  report[`${tag}-claim-alternative`] = await evaluate("document.querySelector('.claim-answer .ask-q q')?.textContent === '适合投资吗' && document.querySelector('.claim-answer .ask-understood')?.textContent.includes('整体')");
  await evaluate(`document.querySelector('[data-tab="changes"]').click()`); await sleep(1800);
  report[`${tag}-changes`] = await evaluate("document.querySelector('.changes-hero h2')?.textContent");
  report[`${tag}-changes-moves`] = await evaluate("[...document.querySelectorAll('.move em')].map(e => e.textContent).join(' | ')");
  report[`${tag}-changes-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("document.querySelector('.changes-hero')?.scrollIntoView()"); await sleep(1200);
  await shot(`v4-${tag}-changes`);
  await evaluate(`document.querySelector('[data-view="library"]').click()`); await sleep(400);
  await evaluate(`document.querySelector('[data-action="open-report"][data-id="${ids[1]}"]').click()`); await sleep(1000);
  await evaluate(`(() => { const card = document.querySelector('#signal-receivables'); card.querySelector('.diagnosis-evidence').open = true; card.querySelector('.diagnosis-fact').scrollIntoView({block: 'start'}); })()`); await sleep(600);
  report[`${tag}-receivables-meaning`] = await evaluate("document.querySelector('#signal-receivables .diagnosis-fact-meaning')?.textContent");
  await shot(`v4-${tag}-plain-receivables`);
  await evaluate("document.querySelector('.review-desk')?.scrollIntoView({block: 'start'}); scrollBy(0,-90)"); await sleep(700);
  report[`${tag}-review-topics`] = await evaluate("document.querySelectorAll('.review-topic').length");
  report[`${tag}-review-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  report[`${tag}-candidates-closed`] = await evaluate("document.querySelectorAll('.review-check details[open]').length === 0");
  await shot(`automatic-review-${tag}`);
  await evaluate("document.querySelector('.review-check details').open = true"); await sleep(200);
  report[`${tag}-expanded-review-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("document.querySelector('.review-check details').open = false");
  // v0.5: one-page brief, loose question, management explanations
  await evaluate("document.querySelector('.brief-desk')?.scrollIntoView({block: 'start'})"); await sleep(900);
  report[`${tag}-brief-headline`] = await evaluate("document.querySelector('.memo h2')?.textContent");
  report[`${tag}-brief-tags`] = await evaluate("document.querySelectorAll('.memo .memo-lines .prov').length");
  await shot(`v5-${tag}-brief`);
  await evaluate(`(() => { const f = document.querySelector('[data-form="ask"]'); f.elements.q.value = '赚得不少，钱怎么没到账？'; f.requestSubmit(); })()`); await sleep(1600);
  report[`${tag}-ask-understood`] = await evaluate("document.querySelector('.ask-understood')?.textContent");
  report[`${tag}-ask-alts`] = await evaluate("document.querySelectorAll('.ask-alt .chip').length");
  report[`${tag}-ask-verdict`] = await evaluate("!!document.querySelector('.ask-answer .prov.judge')");
  report[`${tag}-ask-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("document.querySelector('.ask-answer')?.scrollIntoView({block: 'start'})"); await sleep(700);
  await shot(`v5-${tag}-ask`);
  await evaluate(`document.querySelector('[data-tab="explain"]').click()`); await sleep(800);
  report[`${tag}-explain-cards`] = await evaluate("[...document.querySelectorAll('.explain-card .verdict')].map(e => e.textContent).join(' | ')");
  report[`${tag}-questions`] = await evaluate("document.querySelectorAll('.q-list li').length");
  report[`${tag}-optional-questions-closed`] = await evaluate("document.querySelector('.optional-questions')?.open === false");
  report[`${tag}-explain-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  await evaluate("document.querySelector('.explain-hero')?.scrollIntoView({block: 'start'})"); await sleep(800);
  await shot(`v5-${tag}-explain`);
  // A real saved model result is copied into the isolated fixture; browser tests never call the provider.
  const semanticId = await evaluate(`fetch('/api/reports').then(r => r.json()).then(rs => rs.find(r => r.profile?.code?.value === '300502' && r.profile?.year?.value === '2024')?.id)`);
  await evaluate(`document.querySelector('[data-view="library"]').click()`); await sleep(400);
  await evaluate(`document.querySelector('[data-action="open-report"][data-id="${semanticId}"]').click()`); await sleep(1100);
  await evaluate("document.querySelector('.an-reading')?.scrollIntoView({block: 'start'})"); await sleep(400);
  report[`${tag}-semantic-cards`] = await evaluate("document.querySelectorAll('.an-disclosure').length");
  report[`${tag}-semantic-overflow`] = await evaluate("document.documentElement.scrollWidth - innerWidth");
  report[`${tag}-nav-links`] = await evaluate("[...document.querySelectorAll('.report-nav [data-nav]')].map(b => b.textContent).join('|')");
  await evaluate("document.querySelector('.report-nav [data-nav=\"workspace-panel\"]').click()"); await sleep(900);
  report[`${tag}-nav-sticky`] = await evaluate("(() => { const r = document.querySelector('.report-nav').getBoundingClientRect(); return r.top >= 0 && r.top < 90; })()");
  report[`${tag}-nav-jump`] = await evaluate("(() => { const r = document.querySelector('#workspace-panel').getBoundingClientRect(); return r.top > 60 && r.top < 260; })()");
  report[`${tag}-pill`] = await evaluate("document.querySelector('.local-pill').textContent.trim()");
  await shot(`v9-${tag}-nav`);
  await evaluate("document.querySelector('.report-nav [data-nav=\"report-reading\"]').click()"); await sleep(900);
  await evaluate("document.querySelector('.an-disclosure details')?.setAttribute('open','')");
  await shot(`v8-${tag}-semantic`);
}
await visit(1440, 1000, false, "desktop");
await visit(390, 844, true, "mobile");
report.errors = errors;
console.log(JSON.stringify(report, null, 2));
ws.close(); edge.kill();

if (errors.length || Object.entries(report).some(([k,v]) => k.endsWith('overflow') && v > 0) || !report['desktop-raw-removed'] || !report['mobile-raw-removed'] || !report['desktop-plain-explanation'] || !report['mobile-plain-explanation'] || !report['desktop-readable-values'] || !report['desktop-ask-understood'] || !report['mobile-ask-understood'] || !report['desktop-explain-cards']) process.exitCode = 1;
if (['desktop', 'mobile'].some(tag => !report[`${tag}-general-answer`] || !report[`${tag}-claim-alternative`] || report[`${tag}-review-topics`] !== 4 || !report[`${tag}-candidates-closed`] || report[`${tag}-analyst-cards`] !== 6 || !report[`${tag}-analyst-no-homework`] || !report[`${tag}-ask-verdict`])) process.exitCode = 1;
if (['desktop', 'mobile'].some(tag => report[`${tag}-semantic-cards`] < 1)) process.exitCode = 1;
if (['desktop', 'mobile'].some(tag => !report[`${tag}-nav-sticky`] || !report[`${tag}-nav-jump`] || !String(report[`${tag}-nav-links`]).includes('原文研读') || report[`${tag}-pill`] !== '本地分析引擎')) process.exitCode = 1;
