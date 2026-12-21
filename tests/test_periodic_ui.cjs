const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  esc: v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  pretty: v => Number(v).toLocaleString('zh-CN'), locationLabel: () => '页', evidencePanel: () => '',
  icon: () => '', srcLink: (id, page) => `<button data-id="${id}">p.${page}</button>`,
  claimPanel: () => '<form data-form="claim"><textarea placeholder="输入你的观点"></textarea></form>',
  state: {reports: [], tab: 'changes', report: {id: 'report', name: '测试', source_type: 'pdf', interim_view: {
    year: 2026, quarter: 3, code: '300308', missing: [], insights: [], products: [], note: '', balance: [],
    cumulative: [{key: 'gross_margin', label: '毛利率', unit: '%', value: '30.00', yoy: '-2.00', yoy_basis: 'calculated'}],
    rows: [{key: 'cashflow', label: '经营现金流净额', current: '12.00', prior: '-3.00', delta: '15.00', qoq: null, unit: '元',
      sources: [{report_id: 'report', page: 2, evidence_id: 'p2'}]}]
  }}}
});
const app = fs.readFileSync('web/app.js', 'utf8');
for (const name of ['scanPanel', 'reportView', 'workspacePanelContent']) vm.runInContext(app.match(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`))[0], ctx);
vm.runInContext(app.match(/const tabButton = .+/)[0], ctx);
for (const name of ['analyst', 'periodic', 'reading-guide', 'insights', 'tracking', 'research', 'navigator']) vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), ctx);
const render = () => vm.runInContext('reportView()', ctx);
assert.match(render(), /class="up"[^>]*>\+15 元/);
assert.match(render(), /class="down"[^>]*>\s*-2.00 个百分点/);
assert.match(render(), /data-id="p2"/);
const pairedId = '7ca9d611da1e487b8728184ae6590ba3';
ctx.state.report.interim_view.rows[0].sources.push({report_id: pairedId, page: 54, evidence_id: 'p54'});
assert.match(render(), new RegExp(`data-action="paired-evidence" data-id="p54" data-report="${pairedId}"`));
assert.doesNotMatch(render(), /href="\/reports\/[^?]+\?evidence=/);
assert.match(render(), /期内看板.*现金与投入/s);
assert.match(render(), /id="period-overview"/);
assert.match(render(), /data-tab="claim">观点验真/);
ctx.state.tab = 'claim';
assert.match(render(), /role="tabpanel".*输入你的观点/s);
ctx.state.tab = 'diagnosis';
ctx.state.report.interim_view.diagnosis = [{id: 'cash', title: '利润与现金', scope: '单季', detail: '每 1 元归母净利润对应 0.80 元经营现金流。', sources: [{report_id: 'report', page: 2, evidence_id: 'p2'}]}];
assert.match(render(), /经营诊断.*0\.80 元经营现金流.*data-id="p2"/s);
assert.doesNotMatch(render(), /id="period-products"|id="period-balance"/);
assert.match(render(), /stage-line.*kpi-grid.*lens-strip.*信号雷达.*经营画像.*章节导航.*diagnosis-intro.*report-opinion/s);
assert.match(vm.runInContext('analystDigest()', ctx), /0\.80 元经营现金流/);
assert.match(vm.runInContext('periodSignalDetail(state.report.interim_view, "cash")', ctx), /data-id="p2"/);
ctx.state.tab = 'changes';
const figures = () => vm.runInContext('researchFigures(state.report)', ctx);
const financial = figures();
assert.doesNotMatch(financial, /data-id="deep"|利润现金调节表|class="period-report"/);
assert.match(financial, /<summary>经营诊断.*0\.80 元经营现金流.*data-id="p2"/s);
assert.match(financial, /<summary>单季明细.*单季同比.*paired-evidence.*data-id="p54"/s);
assert.match(financial, /id="period-cumulative".*30%.*-2.00 个百分点/s);
assert.doesNotMatch(financial, /id="period-products"|id="period-balance"|产品结构/);
const period = ctx.state.report.interim_view;
const product = {name: '设备甲', revenue: '300', margin: '30', report_id: 'report', evidence_id: 'p6', page: 6};
period.product_reference = {period: '2026 年半年报', products: [product]};
assert.match(figures(), /产品结构.*半年报参考.*不用于解释三季度单季变化.*设备甲.*data-id="p6"/s);
delete period.product_reference;
period.quarter = 1;
assert.doesNotMatch(figures(), /period-cumulative/);
ctx.state.report.interim_view.half_year = true;
ctx.state.report.interim_view.quarter = 2;
ctx.state.report.interim_view.rows = [];
assert.match(render(), /<details[^>]+id="period-cumulative"[^>]+open/);
period.products = [product];
assert.match(figures(), /半年累计不是第二季度.*period-cumulative.*period-products.*设备甲/s);
assert.doesNotMatch(figures(), /id="period-cumulative" open/);
ctx.state.report.interim_view.ai = {model_configured: true, job: {status: 'idle'}};
ctx.state.report.interim_view.reading = [{id: 'cash', title: '利润兑现与现金投入', notes: [], facts: [
  {key: 'cashflow', label: '经营现金流净额', current: '12.00', prior: '-3.00', delta: '15.00', qoq: null, unit: '元'}
]}];
ctx.state.tab = 'explain';
assert.match(render(), /环比金额差.*\+15 元/);
assert.match(render(), /id="period-ai".*data-action="run-period-analyst"/s);
ctx.state.report.interim_view.ai.job.status = 'failed';
assert.match(render(), /调用模型功能暂时失效/);
ctx.officialPdf = url => url;
ctx.state.report.interim_view.ai.job.filing_verification = {
  status: 'checked', note: '已核对官方财报。', filing: {label: '2026 年三季报', date: '2026-10-29', url: 'https://static.cninfo.com.cn/finalpage/2026-10-29/1225633243.PDF'}, facts: [
    {key: 'revenue', label: '营业收入', scope: '单季', comparison: '同比', direction: '下降', change: '-22.84', current: '186000000', previous: '241100000', page: 2, pages: [2], baseline_pages: [2], unit: '元'},
    {key: 'profit', label: '归母净利润', scope: '单季', comparison: '同比', direction: '下降', change: '-91.42', current: '1188100', previous: '13850000', page: 2, pages: [2], baseline_pages: [2], unit: '元'}]};
const failurePanel = vm.runInContext('filingVerification(state.report.interim_view.ai.job.filing_verification)', ctx);
assert.match(failurePanel, /收入同比下降 22\.84%/);
assert.match(failurePanel, /后续原文第 2 页/);
assert.doesNotMatch(failurePanel, /没有可核实的原因披露/);
ctx.state.report.scan_preview = {checked: 1, recognized: 1};
ctx.state.report.ocr_candidates = [{metric: '营业收入', unit: '万元', current: '1234.56', prior: '930.21',
  current_period: '2026年上半年', prior_period: '2025年上半年', confidence: .97, page: 4, evidence_id: 'p4'}];
assert.match(render(), /扫描件识别 · 1 项金额待核对/);
assert.match(render(), /1234\.56.*2026年上半年.*930\.21.*2025年上半年.*data-id="p4"/s);
ctx.state.tab = 'bridge';
ctx.state.report.evidence = [{page: 3, text: '四、季度财务报表\n1、合并资产负债表'}];
period.cumulative = ['revenue', 'profit', 'deducted_profit', 'cashflow'].map(key => ({key, label: key, value: '200000000', previous: '100000000', unit: '元', yoy: '100', sources: [{report_id: 'report', page: 2, evidence_id: 'p2'}]}));
assert.match(render(), /解析半年报.*data-page="3".*利润 → 现金 · 半年累计/s);
assert.equal(render().match(/class="rs-spark /g).length, 4);
assert.equal(render().match(/data-pair="pc"/g).length, 2);
period.risky = true;
assert.doesNotMatch(render(), /class="rs-spark /);
period.risky = false;
period.rows = [{key: 'cashflow', current: '300000000', prior: '200000000', sources: []}];
ctx.state.research = {basis: 'single'};
assert.match(render(), /上季 2.00 亿元 → 本期 3.00 亿元/);
assert.doesNotMatch(render(), /上年同期 2.00 亿元/);
async function checkTrendRecovery() {
  ctx.state.research = {basis:'total',tab:'deep'};
  ctx.state.view = 'workspace';
  period.half_year = false;
  period.quarter = 3;
  const deducted = period.cumulative.find(row => row.key === 'deducted_profit');
  deducted.previous = null;
  period.trend_bases = {status: 'pending'};
  assert.match(render(), /核对上年同期中/);
  const url = 'https://static.cninfo.com.cn/finalpage/2025-10-30/12345.PDF';
  const source = {url, year:2025, page:1};
  const grid = {};
  ctx.$ = selector => selector === '.cockpit .kpi-grid' ? grid : null;
  let calls = 0;
  ctx.api = async path => {
    assert.equal(path, '/api/reports/report/trend-bases');
    calls++;
    return {status:'checked',cumulative:{deducted_profit:{value:'100000000',source}}};
  };
  await Promise.all([ctx.loadTrendBases(ctx.state.report), ctx.loadTrendBases(ctx.state.report)]);
  assert.equal(calls, 1);
  assert.equal(grid.innerHTML.match(/class="rs-spark /g).length, 4);
  assert.match(grid.innerHTML, /data-id="deducted_profit".*上年同期 1.00 亿元 → 本期 2.00 亿元/s);
  ctx.openModal = (title, html) => {ctx.modalBody = html;};
  ctx.researchAction('research-metric', 'deducted_profit');
  assert.ok(ctx.modalBody.includes(url + '#page=1'));
  assert.match(ctx.modalBody, /2025 年同期原文/);
  period.trend_bases = {status:'conflict'};
  assert.match(render(), /同期数据未通过核对/);
  period.trend_bases = {status:'pending'};
  ctx.api = async () => {throw new Error('offline');};
  await ctx.loadTrendBases(ctx.state.report);
  assert.match(grid.innerHTML, /同期原文暂不可用/);
  const original = ctx.state.report;
  period.trend_bases = {status:'pending'};
  ctx.api = async () => {ctx.state.report = {id:'another'};return {status:'checked'};};
  grid.innerHTML = 'new report';
  await ctx.loadTrendBases(original);
  assert.equal(grid.innerHTML, 'new report');
  console.log('Interim view: PASS');
}
checkTrendRecovery().catch(error => {console.error(error);process.exitCode=1;});
