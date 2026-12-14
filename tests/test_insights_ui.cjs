const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', formatDate: () => '11/13', locationLabel: () => '页', console,
  state: {reports: [], report: null, selected: new Set(), libQuery: '', libSort: 'recent', libFilter: 'all', compare: null}});
vm.runInContext(fs.readFileSync('web/insights.js', 'utf8'), ctx);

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
