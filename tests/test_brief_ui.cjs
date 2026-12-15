const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', formatDate: () => '', locationLabel: () => '页', console,
  state: {reports: [], report: null, selected: new Set(), status: {ask: 'rules'}}});
for (const f of ['insights.js', 'lens.js', 'brief.js']) vm.runInContext(fs.readFileSync(`web/${f}`, 'utf8'), ctx);

ctx.state.report = {id: 'r', name: 'x', pages: 1, diagnosis: {facts: [], cards: []}, narrative: {
  notice: '只核对方向和幅度',
  brief: {headline: '高速增长<b>', notice: '每句话标注来源', sentences: [
    {tag: '计算', text: '每 1 元净利润带来 0.23 元经营现金。', page: 159, evidence_id: 'p159'},
    {tag: '缺失', text: '未提取到：扣非归母净利润。', page: null, evidence_id: null}]},
  explanations: [{id: 'inventory', label: '存货', reason: '收入大幅增长', page: 23, evidence_id: 'p23', verdict: 'partial', detail: '存货比收入多增长 149.78 个百分点'},
                 {id: 'research', label: '研发费用', reason: '研发投入增加', page: 18, evidence_id: 'p18', verdict: 'consistent', detail: '方向一致'}],
  questions: [{topic: 'cash', question: '差额何时回流？', basis: '每 1 元净利润只带来 0.23 元', page: 159, evidence_id: 'p159'}]}};

const desk = vm.runInContext('briefDesk()', ctx);
assert.match(desk, /关键事实/);
assert.ok(!desk.includes('高速增长<b>'), 'headline escaped');
assert.match(desk, /class="prov calc"/);
assert.match(desk, /class="prov miss"/);
assert.match(desk, /data-id="p159"/);
assert.match(desk, /data-form="ask"/);
assert.match(desk, /规则模式/, 'honest mode label when no model is configured');
assert.match(desk, /data-action="ask-example"/);
ctx.state.status = {ask: 'model'};
assert.match(vm.runInContext('briefDesk()', ctx), /数字防火墙/);
assert.match(vm.runInContext('briefDesk()', ctx), /调用模型/);
assert.ok(!vm.runInContext('briefDesk()', ctx).includes('可能计费'));

ctx.state.report.review = {topics: []};
ctx.reviewPanel = () => '<section class="review-desk">自动核查</section>';
const ex = vm.runInContext('explainPanel()', ctx);
assert.doesNotMatch(ex, /自动核查|review-desk/);
assert.match(ex, /只解释了一部分/);
assert.match(ex, /与数据吻合/);
assert.match(ex, /149\.78/);
assert.ok(!ex.includes('追问清单') && !ex.includes('copy-questions'), 'no question list handed to the reader');

ctx.state.ask = {question: '钱<i>呢', understood: '我理解你在问：利润有没有变成现金。', mode: 'rules', mode_note: '规则模式', route: 'answer',
  alternatives: [{intent: 'receivables', label: '应收账款和回款情况'}], hits: [], claim: null, summary: null, notice: '不预测股价',
  blocks: [{intent: 'cash', title: '利润有没有变成现金', lines: [{tag: '计算', text: '0.23 元', page: 159, evidence_id: 'p159'}]}]};
const ans = vm.runInContext('askResult(state.ask)', ctx);
assert.match(ans, /我理解你在问/);
assert.match(ans, /不是这个意思/);
assert.match(ans, /data-action="ask-intent" data-id="receivables"/);
assert.ok(!ans.includes('<i>呢'), 'question escaped');
ctx.state.ask = {...ctx.state.ask, route: 'search', blocks: [], alternatives: [], hits: [{page: 19, evidence_id: 'p19', term: '股份支付', snippet: '薪酬及股份支付费用增加'}]};
assert.match(vm.runInContext('askResult(state.ask)', ctx), /<mark>股份支付<\/mark>/);
ctx.state.ask = {...ctx.state.ask, summary: '每元利润带来 0.23 元。', firewall_dropped: 1, mode: 'model'};
assert.match(vm.runInContext('askResult(state.ask)', ctx), /已删除 1 句/);
assert.ok(!/买入|卖出|目标价/.test(desk + ex + ans));
ctx.state.ask = {...ctx.state.ask, model_failed: true, summary: '不应展示的替代结果'};
const failed = vm.runInContext('askResult(state.ask)', ctx);
assert.match(failed, /role="alert"/);
assert.match(failed, /调用模型功能暂时失效/);
assert.ok(!failed.includes('不应展示的替代结果') && !failed.includes('ask-blocks'));
console.log('brief ui ok');
