const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', locationLabel: () => '页', pretty: String, console,
  state: {report: null, status: {model_configured: false}}});
for (const f of ['brief.js', 'analyst.js', 'diagnosis.js']) vm.runInContext(fs.readFileSync(`web/${f}`, 'utf8'), ctx);

const topic = (id, tone, extra = {}) => ({id, title: id, tone, verdict: `${id} 结论<b>`, analysis: ['本质分析'], suggestions: ['下一期看现金比例'],
  evidence: [{tag: '计算', text: '每 1 元净利润带来 0.23 元', page: 146, evidence_id: 'p146'}], confidence: '高', limits: '两期', source: 'local', ...extra});
ctx.state.report = {analysis: {mode: 'local', pattern: '扩张型增长', summary: '现金没跟上<script>', headline: 'x', notice: '不预测股价',
  model_note: '本地分析引擎', counts: {watch: 2, positive: 1, neutral: 0, insufficient: 1}, watchlist: [{text: '存货增速能否回落'}],
  topics: [topic('growth', 'positive'), topic('cash', 'watch'), topic('receivables', 'watch'), topic('inventory', 'neutral'),
           topic('margin', 'positive', {source: 'model'}), topic('nonrecurring', 'insufficient', {analysis: [], suggestions: [], evidence: []})]}};

let html = vm.runInContext('analystDesk()', ctx);
assert.match(html, /研判结论/);
assert.match(html, /扩张型增长/);
assert.ok(!html.includes('<script>') && !html.includes('结论<b>'), 'escaped');
assert.equal((html.match(/class="an-card /g) || []).length, 6);
assert.doesNotMatch(html, /下一期看什么|下一期看现金比例|存货增速能否回落/);
assert.match(html, /data-id="p146"/, 'evidence links back to the page');
assert.match(html, /AI 解读/);
assert.match(html, /本地分析引擎 · 不调用模型/, 'no paid button when no model is configured');
assert.ok(!html.includes('data-action="run-analyst"'));
assert.ok(!/请核实|自行核实|怎么验证|反证|追问清单/.test(html), 'no homework for the reader');
assert.ok(!/买入|卖出|目标价/.test(html));

ctx.state.status = {model_configured: true};
html = vm.runInContext('analystDesk()', ctx);
assert.match(html, /data-action="run-analyst"/);
assert.match(html, /调用/);
assert.ok(!/计费|费用/.test(html));
ctx.state.analystJob = {status: 'running'};
assert.match(vm.runInContext('analystDesk()', ctx), /正在研读/);
ctx.state.analystJob = null;
ctx.state.analystJob = {status: 'failed'};
assert.match(vm.runInContext('analystDesk()', ctx), /调用模型功能暂时失效/);
assert.match(vm.runInContext('analystDesk()', ctx), /并非本次模型输出/);
ctx.state.analystJob = null;
ctx.state.report.analysis.mode = 'model';
assert.match(vm.runInContext('analystDesk()', ctx), /已保存/);
ctx.state.report.analysis.judgments = [{topic: 'cash', basis: 'experience', conclusion: '回款还没跟上增长。',
  reason: '利润和经营现金流分化。', suggestion: '现金回收改善才会强化判断。', sources: [], later_keys: []}];
assert.match(vm.runInContext('analystDesk()', ctx), /投资研究视角.*回款还没跟上增长.*现金回收改善才会强化判断/s);
ctx.state.report.analysis.model = 'gpt-6.2-sol';
ctx.state.report.analysis.provider = 'direct';
assert.match(vm.runInContext('investmentJudgments(state.report.analysis)', ctx), /直连模型 · gpt-6\.2-sol/);
ctx.state.report.analysis.provider = 'agentarts';
assert.match(vm.runInContext('investmentJudgments(state.report.analysis)', ctx), /AgentArts · gpt-6\.2-sol/);
ctx.state.report.analysis.provider = 'direct';
ctx.state.report.analysis.can_refresh = true;
ctx.state.status.agentarts_configured = true;
assert.match(vm.runInContext('analystDesk()', ctx), /用 AgentArts 重新研判/);
ctx.state.report.analysis.model_note = '结果已保存，再次打开不重复计费。';
assert.ok(!vm.runInContext('analystDesk()', ctx).includes('计费'));
ctx.state.report.analysis.semantic = {status: 'completed', pages_scanned: 184, candidate_count: 15,
  note: '引用存在不等于独立证实', disclosures: [{topic: 'inventory', title: '存货与订单', relation: 'context',
    quote: '公司综合考虑预期订单增加备货<script>', reading: '预期订单尚不等于兑现收入。', page: 23, evidence_id: 'p23'}]};
html = vm.runInContext('analystDesk()', ctx);
assert.match(html, /正文与附注研读/);
assert.match(html, /预期订单尚不等于兑现收入/);
assert.match(html, /data-id="p23"/);
assert.ok(!html.includes('备货<script>'));
ctx.state.report.analysis.semantic = {status: 'no_valid_evidence', pages_scanned: 184, candidate_count: 15,
  note: '本次未取得通过校验的披露', disclosures: []};
assert.match(vm.runInContext('analystDesk()', ctx), /本次未取得通过校验的披露/);

const note = vm.runInContext("analystNote('cash')", ctx);
assert.match(note, /系统研判/);
assert.doesNotMatch(note, /跟踪信号/);
assert.equal(vm.runInContext("analystNote('missing')", ctx), '');

// Preserve the full argument, but keep only one complete sentence on the first layer.
ctx.state.report.analysis.topics[0].analysis = ['收入增长。尚不能证明盈利能力改善。', '原文研读：存在口径限制<script>'];
ctx.state.report.analysis.topics[0].suggestions = ['跟踪现金覆盖。'];
ctx.state.report.analysis.semantic.disclosures = [{title:'业务结构', reading:'业务结构改变。不能据此确认周期位置。',
  relation:'counter', quote:'公司原话<script>', evidence_id:'p7', page:7}];
html = vm.runInContext('analystDesk()', ctx);
assert.match(html, /class="an-preview">收入增长。<\/p>/);
assert.match(html, /<details class="an-reasoning">/);
assert.ok(!html.includes('<details class="an-reasoning" open'));
assert.match(html, /尚不能证明盈利能力改善/);
assert.doesNotMatch(html, /跟踪现金覆盖/);
assert.ok(!html.includes('<script>'));
assert.match(html, /class="an-reading-verdict">业务结构改变。<\/p>/);
assert.match(html, /<details class="an-disclosure-detail">/);
assert.match(html, /不能据此确认周期位置/);
assert.match(html, /class="an-method"/);
ctx.value = '缺少数据，暂不判断';
assert.equal(vm.runInContext('readingPreview(value)', ctx), ctx.value);
ctx.value = '比例 22.59%，暂未改善。下一句。';
assert.equal(vm.runInContext('readingPreview(value)', ctx), '比例 22.59%，暂未改善。');
console.log('Analyst desk UI: PASS');
