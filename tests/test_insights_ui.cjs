const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', formatDate: () => '11/13', locationLabel: () => '页', console,
  state: {reports: [], report: null, selected: new Set(), libQuery: '', libSort: 'recent', libFilter: 'all', compare: null}});
vm.runInContext(fs.readFileSync('web/insights.js', 'utf8'), ctx);
for (const name of ['tracking', 'research', 'navigator', 'diagnosis', 'lens']) vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), ctx);

const fact = (id, label, current, previous) => ({id, label, current, previous, unit: '元', page: 7, evidence_id: 'p7', period: '2025年度'});
const report = {
  id: 'r1', name: '中际旭创_300308_2025年年度报告', pages: 229, source_type: 'pdf', created_at: '2026-11-13', synthetic: false,
  profile: {code: {value: '300308'}, short_name: {value: '<b>旭创'}, year: {value: '2025'},
    audit: {value: '标准的无保留意见', page: 86, evidence_id: 'p86'},
    chapters: [{no: '三', title: '管理层讨论与分析', page: 11, evidence_id: 'p11'}],
    disclosures: [{id: 'top5_customers', label: '前五名客户销售占比', value: '75.98', unit: '%', page: 26, evidence_id: 'p26', note: '集中度'}]},
  diagnosis: {attention_count: 1, decided_count: 6, extracted_count: 13, fact_count: 13,
    facts: [fact('revenue', '营业收入', '38000000000', '23700000000'), fact('profit', '归母净利润', '-100', '200'),
      {id: 'cashflow', label: '经营现金流净额', current: null, previous: null, unit: null, page: null, evidence_id: null}],
    indicators: [{id: 'gross_margin', label: '毛利率', current: '40.00', previous: '35.00', change_pp: '5.00'}],
    cards: [{id: 'inventory', title: '库存观察', status: 'attention'}, {id: 'cash', title: '利润含金量', status: 'insufficient'}]}
};
ctx.state.report = report;

const cockpit = vm.runInContext('reportCockpit()', ctx);
assert.match(cockpit, /300308/);
assert.ok(!cockpit.includes('<b>旭创'), 'company names must be escaped');
assert.match(cockpit, /标准的无保留意见/);
assert.match(cockpit, /380\.00/, 'revenue shown in 亿元');
assert.match(cockpit, /60\.34%/, 'revenue growth recomputed');
assert.match(cockpit, /未提取/, 'missing cash flow is not shown as zero');
assert.match(cockpit, /data-action="jump-signal" data-id="inventory"/);
assert.match(cockpit, /data-action="page" data-page="11"/);
assert.match(cockpit, /75\.98/);
assert.match(cockpit, /不构成投资建议|非投资建议/);
assert.ok(!/买入|卖出|目标价/.test(cockpit));
assert.equal(cockpit.match(/class="rs-spark /g).length, 2);
assert.match(cockpit, /rs-spark rs-down/);
assert.equal(cockpit.match(/class="kpi-bars"/g).length, 2);
assert.doesNotMatch(cockpit, /report-opinion/);

const detailed = {...report, analysis: {pattern: '增长分化'}, cycle_reading: {scope: '全年', title: '收入和毛利', detail: '核对毛利', watch: '关注收现',
  questions: [{title: '毛利率变化', detail: '毛利率从 35% 升至 40%。', sources: []}], market_reference: {profit_yuan: '100'}}, diagnosis: {...report.diagnosis, limitations: [], facts: [
    fact('revenue', '营业收入', '38000000000', '23700000000'), fact('profit', '归母净利润', '11000000000', '6000000000'),
    {...fact('deducted_profit', '扣非归母净利润', '10700000000', '5000000000'), baseline: '表内比较期',
      quote: '扣非归母净利润 10700000000 5000000000 114.00% 3000000000'},
    fact('cashflow', '经营现金流净额', '10900000000', '3200000000')]}};
ctx.state.report = detailed;
Object.assign(ctx, {scanPanel: () => '', analystDesk: () => '<section id="analyst-desk"></section>',
  briefDesk: () => '旧版问答', companyOverview: () => '公司简介', listingRiskPanel: () => '退市风险核查',
  readingGuide: () => '年报速读', evidencePanel: () => '原文', workspacePanelContent: ctx.diagnosisPanel, tabButton: () => ''});
vm.runInContext(fs.readFileSync('web/app.js', 'utf8').match(/function reportView\(\) \{[\s\S]*?\n\}/)[0], ctx);
const home = vm.runInContext('researchWorkspace()', ctx);
assert.doesNotMatch(home, /rs-ask-dock|rs-with-dock|id="research-query"/);
ctx.state.report.question_model_configured = true;
assert.doesNotMatch(vm.runInContext('researchWorkspace()', ctx), /rs-ask-dock|id="research-query"/);
ctx.state.report.question_model_configured = false;
assert.doesNotMatch(vm.runInContext('researchWorkspace()', ctx), /value="model"/);
assert.match(home, /class="cockpit [\s\S]*kpi-grid[\s\S]*report-coordinates[\s\S]*lens-strip[\s\S]*cockpit-lower[\s\S]*cockpit-note[\s\S]*id="workspace-panel"[\s\S]*mt-grid[\s\S]*id="report-opinion"/);
assert.equal(home.match(/id="report-opinion"/g).length, 1);
assert.doesNotMatch(home, /六个问题，读懂经营变化|diagnosis-card|自动核查|review-desk/);
assert.doesNotMatch(home, /analyst-desk|report-reading|研判结论|报告期事实与解读/);
assert.match(home, /data-nav="report-opinion"/);
assert.doesNotMatch(home, /年报速读|公司简介|退市风险核查|旧版问答|关键事实与问答|速读顺序|rs-metrics/);
assert.equal(home.match(/class="rs-spark /g).length, 4);
assert.equal(home.match(/class="kpi-bars" aria-hidden="true"><i class="prev"[^>]*><\/i><i class="curr"/g).length, 4);
assert.equal(home.match(/class="kpi" data-pair="pc"><span class="kpi-label">[^<]+<\/span><strong>/g).length, 2);
assert.equal(home.match(/class="kpi-source"/g).length, 4);
assert.match(home, /data-action="research-metric" data-id="deducted_profit"[\s\S]*2023 年 30.00 亿元 → 上年同期 50.00 亿元 → 本期 107.00 亿元/);
assert.match(home, /核对毛利[\s\S]*关键依据[\s\S]*毛利率从 35% 升至 40%[\s\S]*关注收现[\s\S]*research-basis[\s\S]*research-watch/);
assert.doesNotMatch(home, /核对市场预期|research-market-/);
ctx.state.research.tab = 'numbers';
const financial = vm.runInContext('researchWorkspace()', ctx);
assert.match(financial, /data-id="numbers" aria-pressed="true"/);
assert.doesNotMatch(financial, /查看经营诊断与利润现金调节表|class="cockpit |id="workspace-panel"/);
assert.match(financial, /<summary>经营诊断[\s\S]*data-action="jump-signal" data-id="inventory"/);
assert.match(financial, /<summary>利润现金调节表[\s\S]*暂无/);
assert.equal(financial.match(/id="research-query"/g).length, 1);
ctx.openModal = (title, body) => { ctx.detail = title + body; };
ctx.periodSources = () => '原文';
vm.runInContext('researchAction("research-metric", "deducted_profit")', ctx);
assert.match(ctx.detail, /扣非归母净利润.*107.00 亿元/);
ctx.state.research.tab = 'analyst';
const separate = vm.runInContext('researchWorkspace()', ctx);
assert.match(separate, /data-action="research-tab" data-id="deep"[^>]*>返回完整核查/);
assert.match(separate, /id="analyst-desk"/);
assert.doesNotMatch(separate, /kpi-grid|report-opinion|rs-ask/);
ctx.state.research.tab = 'sources';
const sources = vm.runInContext('researchWorkspace()', ctx);
assert.match(sources, /原文.*公司简介.*退市风险核查/s);
assert.doesNotMatch(sources, /rs-ask-dock/);
assert.equal(sources.match(/id="research-query"/g).length, 1);
Object.assign(ctx, {$: () => null, window: {scrollTo() {}}, render: () => { ctx.rendered = ctx.researchWorkspace(); }});
function checkSummaryReturn() {
  ctx.state.tab = 'claim';
  ctx.researchAction('research-tab', 'history');
  assert.match(ctx.rendered, /data-id="history" aria-pressed="true"/);
  ctx.researchAction('research-tab', 'summary');
  assert.equal(ctx.state.tab, 'diagnosis');
  assert.match(ctx.rendered, /data-id="summary" aria-pressed="true".*class="cockpit .*stage-line.*kpi-grid.*lens-strip.*workspace-panel.*report-opinion/s);
  assert.doesNotMatch(ctx.rendered, /rs-ask|rs-questions|class="rs-metrics"/);
  assert.equal(ctx.rendered.match(/id="report-opinion"/g).length, 1);
}
checkSummaryReturn();
ctx.state.report = {...detailed, id: 'q3', interim_view: {year: 2025, quarter: 3, rows: [], cumulative: []}};
vm.runInContext(fs.readFileSync('web/periodic.js', 'utf8'), ctx);
assert.match(vm.runInContext('researchWorkspace()', ctx), /class="cockpit .*解析季报.*kpi-grid.*workspace-panel/s);
for (const quarter of [1, 2, 3]) {
  Object.assign(ctx.state.report.interim_view, {quarter, half_year: quarter === 2});
  ctx.state.report.interim = ctx.state.report.interim_view;
  checkSummaryReturn();
  for (const tab of ['deep', 'summary', 'numbers', 'history', 'sources']) {
    ctx.state.research.tab = tab;
    assert.doesNotMatch(vm.runInContext('researchWorkspace()', ctx), /问火眼|rs-ask|research-query/, `Q${quarter} ${tab}`);
  }
}
ctx.state.report = report;

ctx.state.reports = [
  {...report, diagnosis: {...report.diagnosis, signals: report.diagnosis.cards}},
  {id: 'r2', name: '新易盛_300502_2024年年度报告', pages: 184, source_type: 'pdf', created_at: '2026-11-12',
   profile: {code: {value: '300502'}, short_name: {value: '新易盛'}, year: {value: '2024'}, disclosures: [], chapters: []},
   diagnosis: {attention_count: 3, facts: [], indicators: [], signals: []}}
];
let lib = vm.runInContext('libraryGrid()', ctx);
assert.match(lib, /data-action="delete-report"/);
assert.match(lib, /data-action="toggle-compare"/);
ctx.state.libQuery = '300502';
lib = vm.runInContext('libraryGrid()', ctx);
assert.ok(lib.includes('r2') && !lib.includes('data-id="r1"'));
ctx.state.reports[0].search_initials = ['zjxc'];
ctx.state.reports[1].search_initials = ['xys'];
ctx.state.libQuery = ' ＺＪＸＣ ';
lib = vm.runInContext('libraryGrid()', ctx);
assert.ok(lib.includes('data-id="r1"') && !lib.includes('data-id="r2"'));
ctx.state.libQuery = 'jxc';
assert.ok(vm.runInContext('visibleReports()', ctx).length === 0, 'initial search must start at the company name');
ctx.state.libQuery = '';
ctx.state.libSort = 'attention';
assert.ok(vm.runInContext('visibleReports()', ctx)[0].id === 'r2');
ctx.state.selected = new Set(['r1', 'r2']);
assert.match(vm.runInContext('compareTray()', ctx), /data-action="run-compare"/);

ctx.state.compare = {reports: [{id: 'r1', name: '旭创', year: '2025', attention_count: 1}, {id: 'r2', name: '新易盛', year: '2024', attention_count: 3}],
  rows: [{id: 'revenue', label: '营业收入', unit: '亿元', values: [{value: '380.00', page: 7}, null]}], notice: '空格表示未提取，不代表为零'};
const cmp = vm.runInContext('compareView()', ctx);
assert.match(cmp, /380\.00/);
assert.match(cmp, /未提取/);
assert.match(cmp, /不代表为零/);
assert.match(cmp, /class="table-scroll compare-scroll"[^>]*tabindex="0"/);
ctx.state.compare = null;
ctx.state.compareNotice = '请在当前浏览器重新选择年报。';
assert.match(vm.runInContext('compareView()', ctx), /请在当前浏览器重新选择年报。/);

assert.match(vm.runInContext('highlight("营业收入增长", "收入")', ctx), /<mark>收入<\/mark>/);
assert.ok(!vm.runInContext('highlight("<img>", "img")', ctx).includes('<img>'));
console.log('Insights UI: PASS');
