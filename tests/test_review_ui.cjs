const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({state: {report: {review: null}}, esc, icon: () => '',
  locationLabel: () => '页', askResult: () => '<div>已理解你的问题，经营分析</div>'});
vm.runInContext(fs.readFileSync('web/review.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync('web/lens.js', 'utf8'), ctx);
ctx.result = {mode: 'model', cached: true, pages_scanned: 20, notice: '不等于证实原因', model_note: '来自缓存', topics: [
  {id: 'research', title: '研发费用核查', calculations: [{text: '研发费用增长<script>', evidence_id: 'p1', page: 1}], checks: [
    {id: 'pay', label: '薪酬', result: '找到解释', limitation: '缺少独立口径', sources: [], selected: [{quote: '<img>薪酬变化', evidence_id: 'p3', page: 3}]},
    {id: 'progress', label: '进展', result: '未找到证据', limitation: '不判断未披露', sources: [], selected: []}]}]};
const html = vm.runInContext('reviewPanel(result)', ctx);
assert.match(html, /已自动检索/);
assert.doesNotMatch(html, /自动核查|data-action="model-review"/);
ctx.openModal = (title, body) => { ctx.dialog = title + body; };
vm.runInContext('showReviewResult(result)', ctx);
assert.match(ctx.dialog, /AI 筛选证据[\s\S]*review-topic/);
assert.ok(!/计费|Token 费用|产生模型费用/.test(html));
assert.match(html, /缓存/);
assert.match(html, /data-id="p3"/);
assert.ok(!html.includes('<img>'));
assert.ok(!html.includes('<script>'));
assert.match(html, /尚缺的依据/);
assert.ok(!html.includes('接下来核实什么'));
ctx.result.model_failed = true;
const failure = vm.runInContext('reviewPanel(result)', ctx);
assert.match(failure, /调用模型功能暂时失效/);
assert.match(failure, /data-action="model-review"/);
assert.ok(!failure.includes('review-grid') && !failure.includes('AI 已筛选'));
ctx.result.model_failed = false;
ctx.result.model_note = '未自动重试，失败请求也可能计费。';
assert.ok(!vm.runInContext('reviewPanel(result)', ctx).includes('计费'));
ctx.answer = {kind: 'answer', answer: {}};
const general = vm.runInContext('claimResult(answer)', ctx);
assert.match(general, /经营分析/);
assert.ok(!general.includes('claim-score'), 'no meaningless zero scorecard for a general question');
console.log('Automatic review and general-question UI: PASS');
