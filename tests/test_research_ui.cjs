const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const report = {
  id: 'current', name: '测试公司', disclosure: {code: '000001', year: 2025},
  diagnosis: {facts: [{id: 'revenue', current: '120', previous: '100', unit: '万元', evidence_id: 'p2', page: 2},
    {id: 'profit', current: '0', previous: '-10', unit: '元', evidence_id: 'p3', page: 3}]},
  reading_summary: {cards: [{id: 'cash', title: '现金情况', detail: '正文<script>', sources: []}]},
};
const context = vm.createContext({state: {report, reports: [report]}, esc: value => String(value ?? '').replaceAll('<', '&lt;'),
  icon: () => '', trackingButton: () => '', periodSources: () => '', locationLabel: () => '页',
  periodLabel: item => `${item.year}年第${item.quarter}季度`, pretty: String});
for (const name of ['insights', 'tracking', 'research']) vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), context);
const read = expression => vm.runInContext(expression, context);
assert.match(read('researchMast()'), /class="rs-brand" data-intro-replay/);
const introScript = fs.readFileSync('web/index.html', 'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
function showsIntro(path) {
  const classes = new Set();
  vm.runInNewContext(introScript, {location: new URL(path, 'http://localhost'), URLSearchParams,
    document: {documentElement: {classList: classes}}, sessionStorage: {getItem: () => '1'}});
  return !classes.has('no-intro');
}
assert.equal(showsIntro('/'), true);
assert.equal(showsIntro('/?intro=0'), false);
assert.equal(showsIntro('/library'), false);
assert.equal(showsIntro('/library?intro=1'), true);
assert.equal(showsIntro('/tracking'), false);
context.state.view = 'tracking';
assert.match(read('researchMast()'), /data-view="tracking" aria-current="page">我的跟踪/);
context.state.view = 'workspace';
const metrics = read('researchMetrics(state.report)');
assert.equal(metrics[0].value, 1200000);
assert.equal(metrics[1].value, 0);
assert.equal(metrics[1].change, null);
assert.equal(metrics[2].value, null);
assert.match(read('researchTrends(state.report, "revenue")'), /2024 年报<small> · 比较列/);
assert.doesNotMatch(read('researchTrends(state.report, "cash")'), /比较列/);
const summary = read('researchSummary(state.report)');
assert.match(summary, /火眼观点/);
assert.doesNotMatch(summary, /<script>|云天化|交互小样/);
assert.match(summary, /正文&lt;script>/);
assert.equal((summary.match(/class="rs-spark /g) || []).length, 2);
assert.match(summary, /上年同期 100.00 万元/);
assert.doesNotMatch(summary, /NaN|Infinity/);
assert.match(read('researchSpark([{value: 0, label: "去年"},{value: 0, label: "本期"}], {key:"cash"})'), /rs-level/);
assert.equal(read('researchSpark([{value: 0}], {key:"cash"})'), '');
assert.match(read('researchSpark([{value: 10},{value: -2}], {key:"cash"})'), /rs-down/);
report.diagnosis.facts[0].quote = '营业收入（万元） 120.00 100.00 20.00% 95.00';
report.diagnosis.facts[0].baseline = '表内比较期';
report.diagnosis.facts[0].period = '2025年度';
assert.equal(read('researchPoints(state.report,researchMetrics(state.report)[0])[0].value'), 950000);
report.diagnosis.facts[0].quote = '营业收入（万元） 120.00 99.00 20.00% 95.00';
assert.equal(read('researchPoints(state.report,researchMetrics(state.report)[0]).length'), 2);
report.reading_summary.overview = {title: '合并判断', detail: '以核对过的金额为准'};
assert.match(read('researchSummary(state.report)'), /合并判断/);
assert.equal(read('researchSummary(state.report)').match(/<details>/g).length, 1);
report.cycle_reading = {title: '销量和库存分化', detail: '产销差已核对', watch: '下期回款<script>', scope: '全年同比',
  questions: ['volume', 'cycle', 'economics', 'cash_check'].map(id => ({id, title: `问题-${id}`, detail: `解释-${id}`, limit: '反证', sources: []}))};
let modalBody = '';
context.openModal = (title, body) => { modalBody = body; };
const cycle = read('researchSummary(state.report)');
assert.match(cycle, /销量和库存分化/);
assert.match(cycle, /下期回款&lt;script>/);
assert.match(cycle, /问题-volume[\s\S]*问题-economics[\s\S]*问题-cash_check/);
assert.equal(cycle.match(/<details>/g).length, 3);
assert.match(cycle, /research-watch/);
read('researchAction("research-basis")');
assert.match(modalBody, /解释-cycle/);
assert.match(modalBody, /正文&lt;script>/);
read('researchAction("research-watch")');
assert.match(modalBody, /下期回款&lt;script><\/textarea>/);
context.localStorage = {getItem: () => JSON.stringify([{code: '000001', metrics: ['profit'], question: '我的原笔记'}])};
read('researchAction("research-watch")');
assert.match(modalBody, /我的原笔记<\/textarea>/);
assert.match(modalBody, /下期回款&lt;script>/);
assert.match(read('researchCycleAnswer(state.report, "这家公司处于什么周期？")'), /解释-cycle/);
assert.match(read('researchCycleAnswer(state.report, "库存是不是积压？")'), /解释-volume/);
assert.equal(read('researchCycleAnswer(state.report, "公司注册地址")'), '');
const lenses = {settlement: '现金增长是靠拖欠供应商吗？', expenses: '销售费用下降，毛利还剩多少？',
  turnover: '库存周转更快了吗？', returns: 'roe 靠利润率还是杠杆？', investment: '如果资本开支不增加，现金还够吗？'};
for (const [id, query] of Object.entries(lenses)) {
  assert.equal(read(`researchCycleAnswer(state.report, ${JSON.stringify(query)})`), '');
  report.cycle_reading.questions.push({id, title: `问题-${id}`, detail: `解释-${id}`, limit: '测算限制', sources: []});
  assert.match(read(`researchCycleAnswer(state.report, ${JSON.stringify(query)})`), new RegExp(`解释-${id}`));
}
assert.match(read('researchCycleAnswer(state.report, "应收账款收得快吗？")'), /解释-turnover/);
assert.doesNotMatch(read('researchSummary(state.report)'), /research-market-check/);
report.cycle_reading.market_reference = {profit_yuan: '80000000'};
for (const id of ['pricing','outlook']) report.cycle_reading.questions.push({id, title: id, detail:`解释-${id}`, sources: []});
assert.match(read('researchCycleAnswer(state.report, "增收不增利是议价能力下降吗？")'), /解释-pricing/);
assert.match(read('researchCycleAnswer(state.report, "明年利润还能增长吗？")'), /解释-outlook/);
assert.match(read('researchCycleAnswer(state.report, "股价预期差和成交量呢？")'), /research-market-check/);
assert.match(read('researchSummary(state.report)'), /research-market-check/);
context.$ = () => null;
read('researchAction("research-market-check")');
assert.match(modalBody, /归母净利润/);
assert.match(modalBody, /0.8/);
report.cycle_reading.questions.push({id:'profit_review', title:'复盘', detail:'核对上年判断', sources:[]});
assert.match(read('researchCycleAnswer(state.report, "去年的判断兑现了吗？")'), /核对上年判断/);
const reaction = values => read(`marketReaction(state.report, ${JSON.stringify(values)})`);
assert.match(reaction({expected:'1'}), /低于预期.*2000.*万元/);
assert.match(reaction({expected:'-1'}), /高于预期/);
assert.doesNotMatch(reaction({expected:'0'}), /NaN|Infinity/);
const move = {expected:'1', stock:'-6', index:'-2', volume:'1.6'};
assert.match(reaction(move), /相对.*-4.08%.*放量.*一致/);
assert.match(reaction({...move, stock:'2'}), /背离/);
assert.match(reaction({...move, stock:'-1'}), /跑赢/);
assert.match(reaction({...move, volume:'0.6'}), /缩量/);
assert.match(reaction({...move, expected:''}), /没有.*预期/);
for(const invalid of [{index:'-100'}, {stock:'nan'}, {volume:'0'}, {volume:''}, {stock:'Infinity'}]) {
  assert.match(reaction({...move, ...invalid}), /请/);
}
assert.equal(read('researchSummary(state.report)').match(/<details>/g).length, 3);
delete report.cycle_reading;
const earlier = {...report, id: 'earlier', disclosure: {code: '000001', year: 2024}};
context.state.reports.push(earlier, {...earlier, id: 'duplicate'}, {...earlier, id: 'other', disclosure: {code: '000002', year: 2023}},
  {...earlier, id: 'future', disclosure: {code: '000001', year: 2026}}, {...earlier, id: 'quarter', interim: {year: 2024, quarter: 1}});
assert.equal(read('researchHistory(state.report).length'), 2);
assert.doesNotMatch(read('researchTrends(state.report, "revenue")'), /比较列/);
const period = {year: 2026, quarter: 3, rows: [{key: 'revenue', current: '9', unit: '元', sources: []}],
  cumulative: [{key: 'revenue', value: '30', unit: '元'}, {key: 'profit', value: '6', unit: '元'}]};
context.state.report = {id: 'quarter', interim_view: period, interim: period};
assert.equal(read('researchMetrics(state.report)[0].value'), 9);
assert.equal(read('researchMetrics(state.report)[1].value'), null);
assert.equal(read('researchMetrics(state.report,"total")[1].value'), 6);
assert.equal(read('researchMetrics(state.report,"total")[0].scope'), '年初至期末');
period.cumulative.push({key: 'cashflow', value: '4', previous: '2', unit: '元', sources: [{page: 5}]});
assert.equal(read('researchMetrics(state.report)[2].value'), 4);
assert.equal(read('researchMetrics(state.report,"single")[2].value'), null);
assert.equal(read('researchPoints(state.report,researchMetrics(state.report,"single")[2]).length'),0);
assert.equal(read('researchPoints(state.report,researchMetrics(state.report,"total")[2]).length'),2);
period.rows[0].prior = '8';
context.state.research = {basis: 'single'};
assert.match(read('researchSummary(state.report)'), /上季 → 本季/);
context.state.research = {};
assert.equal(read('researchPoints(state.report,researchMetrics(state.report,"single")[0])[0].label'), '上季');
assert.match(read('researchTrends(state.report,"cash")'), /2025年第3季度<small> · 比较列/);
period.half_year = true;
assert.equal(read('researchMetrics(state.report)[0].value'), 30);
assert.equal(read('researchMetrics(state.report)[1].value'), 6);
period.risky = true;
assert.doesNotMatch(read('researchSummary(state.report)'), /class="rs-spark /);
assert.equal(read('researchMetrics(state.report)[0].change'), null);
assert.doesNotMatch(read('researchTrends(state.report,"cash")'), /比较列/);
assert.match(read('researchSummary(state.report)'), /暂不判断|暂不比较/);
console.log('Research workspace: PASS');
