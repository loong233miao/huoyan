const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', console, state: {}});
vm.runInContext(fs.readFileSync('web/navigator.js', 'utf8'), ctx);

const topic = (id, title, tone, verdict) => ({id, title, tone, verdict, analysis: [], suggestions: [], evidence: []});
const analysis = {pattern: '扩张型增长', summary: '现金没跟上。', mode: 'model', notice: '不预测股价，不构成投资建议。',
  topics: [topic('growth', '增长质量', 'positive', '增收又增利。'), topic('nonrecurring', '利润成色', 'insufficient', '数据不足。')],
  watchlist: [{text: '存货增速能否回落。'}],
  semantic: {status: 'completed', disclosures: [{title: '存货与订单', page: 23, reading: '预期订单不等于已兑现收入。', quote: '原话'}]}};
ctx.state.report = {name: '新易盛_300502_2024年年度报告', profile: {short_name: {value: '新易盛'}, year: {value: '2024'}},
  analysis, diagnosis: {}, narrative: {brief: {}}, findings: [], claims: [], automatic: {}};

let html = vm.runInContext('reportNav()', ctx);
for (const label of ['概览', '火眼观点', '深入核查']) assert.match(html, new RegExp(label));
assert.match(html, /data-nav="report-top".*data-nav="workspace-panel".*data-nav="report-opinion"/);
assert.doesNotMatch(html, /自动核查|三项初筛/);
assert.doesNotMatch(html, /report-guide|brief-desk|关键事实与问答|速读顺序|研判结论|原文研读|data-nav="(?:analyst-desk|report-reading)"/);
assert.match(html, /class="rn-menu"[\s\S]*data-action="research-tab" data-id="analyst"/);
assert.match(html, /data-action="copy-digest"/);
assert.match(html, /data-action="export"/);
assert.match(html, /data-action="automatic"/, 'the existing rerun action stays reachable');
ctx.state.report.review = {mode:'local'};
ctx.state.status = {ask:'rules'};
assert.doesNotMatch(vm.runInContext('reportNav()', ctx), /data-action="model-review"/);
ctx.state.status = {ask:'model'};
assert.match(vm.runInContext('reportNav()', ctx), /class="rn-menu"[\s\S]*data-action="model-review"/);

const digest = vm.runInContext('analystDigest()', ctx);
assert.match(digest, /^火眼研判｜新易盛 2024 年报/);
assert.match(digest, /扩张型增长/);
assert.match(digest, /增长质量（表现积极）：增收又增利。/);
assert.ok(!digest.includes('利润成色'), 'insufficient topics are not presented as conclusions');
assert.match(digest, /存货与订单（第 23 页）：预期订单不等于已兑现收入。/);
assert.doesNotMatch(digest, /存货增速能否回落|下一期看什么/);
assert.match(digest, /不预测股价/);
assert.ok(!/<|&lt;/.test(digest), 'plain text, not HTML');

ctx.state.report.analysis = {...analysis, semantic: {status: 'no_valid_evidence', disclosures: []}};
html = vm.runInContext('reportNav()', ctx);
assert.ok(!html.includes('data-nav="report-reading"'));
ctx.state.report.analysis = null;
assert.equal(vm.runInContext('analystDigest()', ctx), '');
assert.ok(!vm.runInContext('reportNav()', ctx).includes('copy-digest'));
assert.doesNotMatch(vm.runInContext('reportNav()', ctx), /data-id="analyst"/);
ctx.state.report.diagnosis = null;
assert.doesNotMatch(vm.runInContext('reportNav()', ctx), /data-nav="report-opinion"/);

assert.equal(vm.runInContext("engineLabel({model_configured: true})", ctx), '本地规则引擎 · 已就绪');
assert.equal(vm.runInContext("engineLabel({model_configured: false})", ctx), '本地规则引擎 · 已就绪');
assert.equal(vm.runInContext("engineLabel(null)", ctx), '服务状态待确认');
console.log('Report navigator UI: PASS');
