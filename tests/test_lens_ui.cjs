const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', formatDate: () => '11/15', locationLabel: () => '页', console,
  state: {reports: [], report: null, selected: new Set(), libQuery: '', libSort: 'recent', libFilter: 'all'}});
vm.runInContext(fs.readFileSync('web/insights.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync('web/lens.js', 'utf8'), ctx);

const row = (id, label, group, current, previous, page = 146) => ({id, label, group, current, previous, page, evidence_id: `p${page}`, column_by: current === null && previous === null ? 'blank' : 'columns', raw: []});
const bridge = {status: 'balanced', page: 146, evidence_id: 'p146', residual: {current: '0.00', previous: '0.00'},
  net_profit: {current: '1000000000.00', previous: '800000000.00'}, total: {current: '700000000.00', previous: '900000000.00', page: 147, evidence_id: 'p147'},
  rows: [row('net_profit', '净利润', 'start', '1000000000.00', '800000000.00'), row('depreciation', '固定资产等折旧', 'noncash', '100000000.00', '100000000.00'),
    row('rou_depreciation', '使用权资产折旧', 'noncash', null, null), row('inventory', '存货的减少', 'working_capital', '-600000000.00', '0.00', 147),
    row('payables', '经营性应付项目的增加', 'working_capital', '200000000.00', '0.00', 147)],
  groups: [{id: 'noncash', label: '非现金费用加回', current: '100000000.00', previous: '100000000.00'}, {id: 'working_capital', label: '营运资金变动', current: '-400000000.00', previous: '0.00'}],
  checks: [{label: '净利润 + 各调节项 = 经营现金流净额（两期）', ok: true}],
  insights: [{id: 'conversion', tone: 'attention', title: '每 1 元净利润，带来 0.70 元经营现金', body: '<script>', formula: 'a ÷ b'}], notice: '未经人工确认'};
ctx.state.report = {id: 'r', name: 'x', pages: 200, bridge, profile: {code: {value: '300502'}, year: {value: '2025'}}, diagnosis: {facts: [], cards: []}};

const html = vm.runInContext('bridgePanel()', ctx);
const inline = vm.runInContext('financialBridgeTable(state.report.bridge)', ctx);
assert.match(inline, /净利润[\s\S]*10\.00[\s\S]*8\.00/);
assert.match(inline, /存货的减少[\s\S]*-6\.00[\s\S]*0\.00/);
assert.match(inline, /使用权资产折旧[\s\S]*空/);
assert.match(inline, /<tfoot>[\s\S]*经营活动现金流量净额[\s\S]*7\.00[\s\S]*9\.00[\s\S]*data-id="p147"/);
assert.doesNotMatch(inline, /bridge-hero|bridge-side|workspace-panel/);
const unavailable = vm.runInContext('financialBridgeTable({...state.report.bridge, status:"missing", reason:"无法核对<script>"})', ctx);
assert.match(unavailable, /无法核对&lt;script&gt;/);
assert.doesNotMatch(unavailable, /<table/);
assert.match(html, /0\.70/, 'cash per profit ratio rendered');
assert.match(html, /上期 1\.13 元/);
assert.match(html, /经营活动现金流量净额/);
assert.match(html, /data-action="evidence" data-id="p147"/, 'waterfall rows link to source pages');
assert.match(html, /−6\.00<small>亿/, 'inventory occupies cash shown as negative');
assert.ok(!html.includes('<script>'), 'insight text is escaped');
assert.match(html, /空/, 'blank rows are shown as blank, not zero');
assert.match(html, /data-action="bridge-side" data-id="previous"/);
assert.match(html, /class="wf-axis"/, 'shared numeric axis');
assert.match(html, /零基准/, 'zero reference is explicitly identified');
assert.match(html, /累计/, 'floating bars explain cumulative amounts');
assert.match(html, /11\.00 → 5\.00/, 'negative adjustment shows its actual cumulative start and end');
assert.match(html, /红色增加现金，绿色减少现金/);
assert.match(html, /wf-arrow right/, 'positive totals and increases point right');
assert.match(html, /wf-arrow left/, 'decreases point left');
assert.ok(!html.includes('class="wf-end"'), 'remove misleading terminal caps');
assert.match(html, /→ 增加/);
assert.match(html, /← 减少/);
assert.match(html, /黑色总额向右/);
assert.match(html, /每根箭头都从零基准线出发/);
assert.ok(!html.includes('浮动条'), 'chart no longer claims cumulative floating geometry');
const chartRows = [...html.matchAll(/<div class="wf-track"[^>]*>([\s\S]*?)<\/div>/g)];
assert.ok(chartRows.length >= 5);
for (const [, plot] of chartRows) {
  const geometry = plot.match(/class="wf-shaft (right|left|zero)" style="--l:([\d.]+)%;--w:([\d.]+)%/);
  assert.ok(geometry);
  const [, direction, left, width] = geometry;
  if (direction === 'right') assert.ok(Math.abs(Number(left) - 50) < 0.02, 'increases start at centered zero');
  if (direction === 'left') assert.ok(Math.abs(Number(left) + Number(width) - 50) < 0.02, 'decreases start at centered zero');
}
assert.match(vm.runInContext('lensStrip(state.report)', ctx), /输入你的观点/);
ctx.chartFixture = {...bridge, net_profit: {current: '-1000000000'}, total: {current: '-1100000000'}, rows: [row('inventory', '存货', 'working_capital', '-100000000', '0')], groups: []};
const negativeChart = vm.runInContext('waterfall(chartFixture, "current")', ctx);
assert.ok(!/NaN|Infinity|--w:-/.test(negativeChart));
assert.match(negativeChart, /−|-/);
ctx.chartFixture = {...bridge, net_profit: {current: '0'}, total: {current: '0'}, rows: [], groups: []};
const zeroChart = vm.runInContext('waterfall(chartFixture, "current")', ctx);
assert.ok(!/NaN|Infinity/.test(zeroChart));
assert.match(zeroChart, /--w:0\.0000%/, 'zero values have no fabricated bar length');
ctx.state.bridgeSide = 'previous';
assert.match(vm.runInContext('bridgePanel()', ctx), /9\.00<small>亿/);

ctx.state.report.bridge = {status: 'unbalanced', reason: '表内加总不一致，已停止解读。'};
const stop = vm.runInContext('bridgePanel()', ctx);
assert.match(stop, /停止解读/);
assert.ok(!stop.includes('wf-row'), 'no waterfall when unbalanced');

ctx.state.report.bridge = bridge;
const strip = vm.runInContext('lensStrip(state.report)', ctx);
assert.match(strip, /0\.70/);
assert.match(strip, /缺上年年报/);
ctx.state.reports = [{id: 'old', profile: {code: {value: '300502'}, year: {value: '2024'}}}];
assert.match(vm.runInContext('lensStrip(state.report)', ctx), /2024 → 2025/);

ctx.state.claim = {headline: '2 条事实中…', notice: '规则引擎，不是大模型', conclusion: '说明股价即将下跌', counts: {consistent: 1, partial: 0, contradicted: 1, unverifiable: 0},
  atoms: [{clause: '收入增加', verdict: 'consistent', detail: '营业收入同比 +50.00%。', sources: [{label: '营业收入', page: 7, evidence_id: 'p7'}]},
          {clause: '净利润<b>没有</b>增长', verdict: 'contradicted', detail: '+200%', sources: []}],
  leaps: [{id: 'market', trigger: '股价', title: '从财务数据跳到股价或周期位置', why: '年报没有估值', needs: ['季度数据'], support: [], counter: [{text: '审计意见：标准的无保留意见。', page: 90, evidence_id: 'p90'}]}],
  explanations: [{label: '归母净利率变化', value: '-5.00', unit: 'pp', note: ''}], signals: [{id: 'growth', title: '增长质量', status: 'attention'}]};
const claim = vm.runInContext('claimPanel()', ctx);
assert.match(claim, /与年报一致/);
assert.match(claim, /与年报不符/);
assert.match(claim, /推理跳跃/);
assert.match(claim, /季度数据/);
assert.match(claim, /data-id="p90"/);
assert.match(claim, /data-action="jump-signal" data-id="growth"/);
assert.ok(!claim.includes('<b>没有</b>'), 'user text escaped');
assert.match(claim, /不是大模型/);
ctx.state.claim = null;
assert.match(vm.runInContext('claimPanel()', ctx), /data-action="claim-example"/);

ctx.state.changes = {status: 'none', reason: '资料库中暂无 300502 的 2024 年年报'};
assert.match(vm.runInContext('changesPanel()', ctx), /暂无 300502/);
ctx.state.changes = {status: 'ready', code: '300502', year: 2025, prior_year: 2024, prior: {id: 'old', name: '新易盛'}, restated_count: 1,
  restatements: [{id: 'revenue', label: '营业收入', reported: '100', comparative: '99', diff: '-1.00', same: false, reported_page: 9, comparative_page: 10, comparative_evidence_id: 'p10'}],
  trend: [{id: 'revenue', label: '营业收入', growth: '50.00', prior_growth: '100.00', change_pp: '-50.00', direction: 'decelerating'}],
  series: [{id: 'gross_margin', label: '毛利率', points: [{year: 2023, value: '30.00'}, {year: 2024, value: '40.00'}, {year: 2025, value: null}]}],
  signals: [{id: 'cash', title: '利润含金量', before: 'attention', after: 'observed', move: 'resolved', move_label: '已消退'}],
  cash_conversion: {prior: '22.59', current: '80.61'}, notice: '未判断孰对孰错'};
const ch = vm.runInContext('changesPanel()', ctx);
assert.match(ch, /增速放缓 50\.00 个百分点/);
assert.match(ch, /已消退/);
assert.match(ch, /0\.23/);
assert.match(ch, /-1\.00 元/);
assert.match(ch, /<svg class="spark"/);
assert.match(ch, /—/, 'missing third-year point shown as dash');
assert.ok(!/买入|卖出|目标价/.test(ch + claim + html));
console.log('lens ui ok');
