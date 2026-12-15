const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const context = vm.createContext({
  esc: value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  officialPdf: value => /^https:\/\/static\.cninfo\.com\.cn\/finalpage\/2026-03-10\/123\.PDF$/.test(value) ? value : '',
  state: {tab: 'diagnosis', search: '', report: null}, pretty: String,
  locationLabel: () => '页', icon: () => '', scanPanel: () => '', reportCockpit: () => '', researchOpinion: () => '', companyOverview: () => '',
  listingRiskPanel: () => '', briefDesk: () => '', workspacePanelContent: () => '', tabButton: () => '',
  claimPanel: () => '',
});
const app = fs.readFileSync('web/app.js', 'utf8');
function loadFunction(file, name) {
  const source = fs.readFileSync(`web/${file}`, 'utf8').match(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`));
  assert.ok(source, name);
  vm.runInContext(source[0], context);
}
for (const name of ['reportView', 'evidencePanel', 'evidenceRows']) loadFunction('app.js', name);
for (const name of ['highlight', 'snippet']) loadFunction('insights.js', name);
vm.runInContext(fs.readFileSync('web/periodic.js', 'utf8'), context);

const annual = {id: 'local-report', source_type: 'pdf', name: '某公司年度报告', diagnosis: {},
  disclosure: {url: 'https://static.cninfo.com.cn/finalpage/2026-03-10/123.PDF'},
  profile: {chapters: [{title: '管理层讨论与分析', page: 20, evidence_id: 'p20'}]},
  evidence: [{id: 'p20', page: 20, section: '管理层讨论与分析', text: '营业收入'}],
};
context.state.report = annual;
vm.runInContext(fs.readFileSync('web/reading-guide.js', 'utf8'), context);
assert.doesNotMatch(vm.runInContext('reportView()', context), /年报速读|report-guide|brief-desk/);
const render = () => vm.runInContext('state.report.interim_view ? reportView() : readingGuide(state.report)', context);
let html = render();
assert.match(html, /年报速读.*关键审计事项.*合并现金流量表/s);
assert.match(html, /id="report-guide"/);
assert.match(html, /static\.cninfo\.com\.cn\/finalpage/);
assert.match(html, /data-action="evidence" data-id="p20"/);
assert.match(html, /data-query="第四季度"/);
assert.match(html, /data-query="其他综合收益"/);
assert.match(html, /仅作初筛/);
assert.match(html, /· 王家 CFA<\/span>/);
assert.match(html, /data-query="所处行业"/);
assert.match(html, /data-query="主要业务"/);
assert.ok(html.indexOf('按生意选指标') < html.indexOf('先看经营变化'));
for (const model of ['面向消费者（To C）', '面向企业或机构（To B）', '平台撮合', '多业务经营']) assert.ok(html.includes(model), model);
assert.match(html, /data-guide-model="enterprise"[\s\S]*?管理层说法[\s\S]*?核对什么[\s\S]*?什么会动摇判断[\s\S]*?data-query="收入确认"/);
assert.match(html, /data-guide-model="platform"[\s\S]*?交易额不等于平台收入/);
assert.match(html, /没有找到依据就记为待核实/);

context.state.report = {...annual, synthetic: true};
assert.doesNotMatch(render().match(/id="report-guide"[\s\S]*?<\/section>/)[0], /巨潮资讯|PDF 原件/);
context.state.report = {...annual, disclosure: {url: 'javascript:alert(1)'}};
assert.doesNotMatch(render(), /javascript:/);
assert.match(render(), /上传 PDF 原件/);

const resultCard = {title: '经营现金<未覆盖', scope: '当前报告', detail: '每 1 元利润对应 0.81 元现金。',
  disclosure: '公司原话', limit: '不能外推。', sources: [{report_id: annual.id, evidence_id: 'p20', page: 20}]};
context.state.report = {...annual, reading_summary: {status: 'ready', cards: [resultCard]}};
html = render();
assert.ok(html.indexOf('火眼已核对') < html.indexOf('查看速读方法'));
assert.match(html, /经营现金&lt;未覆盖/);
assert.match(html, /公司披露.*公司原话.*不能外推。.*data-action="evidence" data-id="p20"/s);
assert.doesNotMatch(html, /<details class="guide-method" open/);

const period = {quarter: 3, year: 2026, code: '000001', missing: [], insights: [], rows: [], cumulative: [], balance: []};
context.state.report = {...annual, interim_view: period};
html = render();
assert.match(html, /季报速读.*单季同比.*年初至报告期末.*期末.*上年末/s);
assert.match(html, /data-action="period-jump" data-id="period-single"/);
assert.doesNotMatch(html, /data-id="period-cumulative"|data-id="period-balance"|第四季度|关键审计事项/);
assert.ok(html.indexOf('先看单季的新变化') < html.indexOf('按生意选指标'));
assert.match(html, /沿用年报确认的业务驱动/);
assert.doesNotMatch(html, /data-id="period-products"/);
period.cumulative = [{label: '经营现金流净额', value: '123', unit: '元'}];
period.balance = [{label: '应收账款', value: '123', unit: '元'}];
assert.match(render(), /data-action="period-jump" data-id="period-cumulative"/);
assert.match(render(), /data-action="period-jump" data-id="period-balance"/);
Object.assign(period, {quarter: 2, half_year: true});
assert.match(render(), /半年报速读.*半年累计不是第二季度/s);

const sections = {};
const field = {value: '', focus: () => { field.focused = true; }};
const list = {};
const source = {tagName: 'DETAILS', open: false, scrollIntoView: () => { source.scrolled = source.open; }};
const workspace = {tagName: 'SECTION', scrollIntoView: () => { workspace.scrolled = true; }};
Object.assign(sections, {'period-source': source, 'workspace-panel': workspace});
context.document = {getElementById: id => sections[id]};
context.$ = selector => ({'#evidence-search': field, '#evidence-list': list}[selector]);
context.matchMedia = () => ({matches: true});
context.renderWorkspacePanel = () => {
  context.panelRendered = true;
  list.innerHTML = vm.runInContext('evidenceRows()', context);
};
loadFunction('app.js', 'openReportSearch');
context.state.report.evidence = [{id: 'p2', page: 2, section: '财务报告', text: '<img> 经 营 活 动\n产生的现金流量净额', method: 'ocr'}];
vm.runInContext('openReportSearch("经营活动")', context);
assert.equal(field.value, '经营活动');
assert.ok(source.open && source.scrolled && field.focused);
assert.equal(context.panelRendered, undefined);
assert.match(list.innerHTML, /共 <b>1<\/b> 处.*<mark>经营活动<\/mark>.*data-id="p2"/s);
assert.doesNotMatch(list.innerHTML, /<img>/);

context.state.report = annual;
vm.runInContext('openReportSearch("缺失项")', context);
assert.equal(context.state.tab, 'evidence');
assert.ok(context.panelRendered && workspace.scrolled);
assert.match(list.innerHTML, /没搜到不代表未披露/);
assert.match(list.innerHTML, /\/api\/reports\/local-report\/source/);
