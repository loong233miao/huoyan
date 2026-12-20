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
context.state.view = 'workspace';
assert.match(read('researchMast("tracking")'), /data-view="tracking" aria-current="page">我的跟踪/);
assert.match(read('researchMast("library")'), /data-view="library"[^>]+aria-current="page"/);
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
const summary = read('researchOpinion(state.report) + reportCockpit()');
assert.match(summary, /火眼观点/);
assert.doesNotMatch(summary, /<script>|云天化|交互小样/);
assert.match(summary, /正文&lt;script>/);
assert.match(summary, /data-action="research-basis"[^>]*aria-haspopup="dialog"[^>]*>查看判断依据/);
assert.doesNotMatch(summary, /rs-proof/);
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
assert.match(read('researchOpinion(state.report)'), /合并判断/);
assert.equal(read('researchBasisList(state.report).cards.length'), 1);
report.cycle_reading = {title: '销量和库存分化', detail: '产销差已核对', watch: '下期回款<script>', scope: '全年同比',
  questions: ['volume', 'cycle', 'economics', 'cash_check'].map(id => ({id, title: `问题-${id}`, detail: `解释-${id}`, limit: '反证', sources: []}))};
let modalBody = '';
context.openModal = (title, body) => { modalBody = body; };
const cycle = read('researchOpinion(state.report)');
assert.match(cycle, /销量和库存分化/);
assert.match(cycle, /下期回款&lt;script>/);
assert.match(cycle, /research-watch/);
assert.match(cycle, /查看全部 5 条依据/);
read('researchAction("research-basis")');
assert.equal(modalBody.match(/<article>/g).length, 5);
assert.match(modalBody, /问题-volume[\s\S]*问题-economics[\s\S]*问题-cash_check/);
assert.match(modalBody, /解释-cycle/);
assert.match(modalBody, /正文&lt;script>/);
const example = {id:'annual', cycle_reading:{title:'库存快于销量', detail:'销量增长 10%。库存增长 30%。',
  questions:[{title:'产销',detail:'销量增长 10%。库存增长 30%。期末库存相当于全年销量的 18.5%，上年为 15%。',sources:[]}]}};
context.example = example;
const opinion = () => read('researchOpinion(example)');
assert.match(opinion(), /关键依据[\s\S]*期末库存相当于全年销量的 18\.5%，上年为 15%。/);
assert.equal(opinion().match(/销量增长 10%/g).length, 1);
example.cycle_reading.questions[0].detail = '销量增长 10%。库存增长 30%。';
assert.doesNotMatch(opinion(), /rs-proof/);
example.cycle_reading.questions.push({title:'现金', detail:'经营现金增加 2 亿元。<script>未显示的第二句。'});
assert.doesNotMatch(opinion(), /rs-proof|经营现金增加/);
example.cycle_reading.title = '经营现金的变化';
assert.match(opinion(), /关键依据[\s\S]*经营现金增加 2 亿元。/);
assert.doesNotMatch(opinion(), /第二句/);
context.state.report = example;
read('researchAction("research-basis")');
assert.match(modalBody, /<h3>现金<\/h3>[\s\S]*第二句[\s\S]*<h3>产销<\/h3>/);
assert.equal(example.cycle_reading.questions[0].title, '产销');
context.state.report = report;
example.cycle_reading.questions[1].detail = '若经营现金增长 15%，则可以覆盖支出。经营现金增长 10%<script>。';
assert.match(opinion(), /经营现金增长 10%&lt;script>/);
assert.doesNotMatch(opinion(), /15%/);
assert.doesNotMatch(opinion(), /<script>/);
example.cycle_reading.questions = [];
assert.doesNotMatch(opinion(), /research-basis|rs-proof|0 条依据/);
assert.match(opinion(), /data-id="sources"/);
example.cycle_reading.questions = [{title:'现金测算',id:'outlook',detail:'经营现金增加 1 亿元。'}];
assert.doesNotMatch(opinion(), /rs-proof/);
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
assert.doesNotMatch(read('researchOpinion(state.report)'), /research-market-check/);
report.cycle_reading.market_reference = {profit_yuan: '80000000'};
for (const id of ['pricing','outlook']) report.cycle_reading.questions.push({id, title: id, detail:`解释-${id}`, sources: []});
assert.match(read('researchCycleAnswer(state.report, "增收不增利是议价能力下降吗？")'), /解释-pricing/);
assert.match(read('researchCycleAnswer(state.report, "明年利润还能增长吗？")'), /解释-outlook/);
const marketAnswer = read('researchCycleAnswer(state.report, "股价预期差和成交量呢？")');
assert.match(marketAnswer, /利润同比和市场预期是两回事/);
assert.doesNotMatch(marketAnswer + read('researchOpinion(state.report)'), /核对市场预期|research-market-/);
report.cycle_reading.questions.push({id:'profit_review', title:'复盘', detail:'核对上年判断', sources:[]});
assert.match(read('researchCycleAnswer(state.report, "去年的判断兑现了吗？")'), /核对上年判断/);
assert.match(read('researchOpinion(state.report)'), /research-basis/);
report.cycle_reading.cross_check = '交叉结论<script>';
report.cycle_reading.perspectives = [{name:'芒格', focus:'逆向排除', title:'标题<script>', detail:'试读', check:'核实<script>', sources:[]}];
report.cycle_reading.contrast = '交叉分歧<script>';
assert.match(read('researchOpinion(state.report)'), /data-action="research-masters" aria-haspopup="dialog">看看大师怎么说/);
let dialog;
context.openModal = (title, body) => {dialog = title + body;};
read('researchAction("research-masters")');
assert.match(dialog, /大师视角.*[\s\S]*不是本人发言/);
assert.match(dialog, /<details open>[\s\S]*芒格/);
assert.match(dialog, /交叉分歧&lt;script>/);
assert.doesNotMatch(dialog, /<script>/);
assert.match(read('masterPerspectives({...state.report, synthetic: true})'), /合成演示/);
assert.doesNotMatch(read('masterPerspectives({...state.report, interim_view: {risky:true}})'), /芒格/);
assert.match(read('masterPerspectives({})'), /暂不推演/);
assert.match(read('researchOpinion(state.report)'), /交叉核对.*交叉结论&lt;script>/);
report.cycle_reading.thesis = 'funding_test';
report.cycle_reading.questions.push({id:'funding_test', title:'投入还是回款', finding:'回款<script>', evidence:'测算依据',
  alternative:'保持支出不变', limit:'不代表回报', detail:'经营现金不足', sources:[], scenario:{cashflow:'100',capex:'95'}});
report.cycle_reading.synthesis = {conclusion:'判断<script>', check:'关注收款', tests:['funding_test']};
report.cycle_reading.perspectives[0].challenge = '收款反证<script>';
const debate = read('masterPerspectives(state.report)');
assert.ok(debate.indexOf('收款反证&lt;script>') < debate.indexOf('哪些假设会改变判断'));
assert.match(debate, /<details open>[\s\S]*数据依据[\s\S]*反过来看[\s\S]*改判条件/);
assert.match(debate, /综合判断.*判断&lt;script>/);
assert.match(debate, /改判条件.*不代表回报/);
assert.match(debate, /type="range"/);
assert.doesNotMatch(debate, /<script>/);
context.officialPdf = url => url.startsWith('https://static.cninfo.com.cn/') ? url : '';
report.industry_chain = {name:'光通信', year:2025, current:{growth:10, pages:[1]}, ready:1,
  lead:'增速高于样本<script>', detail:'同业范围', tests:{[report.cycle_reading.perspectives[0].name]:'反推金额<script>'},
  rows:[{status:'ready', role:'同业', name:'样本<script>', growth:0, margin_delta:-2.5, business_page:10,
    pages:[8,21], url:'https://static.cninfo.com.cn/finalpage/2026-04-22/123.PDF'},
    {status:'pending', role:'上游'}, {status:'ready', url:'javascript:alert(1)', pages:[5]}]};
const chain = read('researchOpinion(state.report)');
assert.match(chain, /产业链核查[\s\S]*research-chain[\s\S]*0.00%[\s\S]*-2.50 个百分点/);
assert.match(chain, /123.PDF#page=10[\s\S]*noopener noreferrer[\s\S]*123.PDF#page=21/);
assert.doesNotMatch(chain, /<script>|javascript:|NaN|undefined/);
assert.match(read('masterPerspectives(state.report)'), /同业对照[\s\S]*换成同业表现[\s\S]*反推金额&lt;script>/);
assert.equal(read('industryChainPanel({...state.report, synthetic:true})'), '');
delete report.industry_chain;
const sensitivity = {sales:'1200000', cost:'840000', sold:'120', made:'128', unit:'万只'};
context.sensitivity = sensitivity;
assert.match(read('grossSensitivity(sensitivity,-5,0,0)'), /30.00 万元.*-16.67%.*增加 20.00%.*144.00 万只.*多 16.00 万只/);
assert.match(read('grossSensitivity(sensitivity,-5,0,20)'), /0.00%.*20.00%/);
assert.match(read('grossSensitivity(sensitivity,-30,0,10)'), /无法保住/);
assert.match(read('grossSensitivity(sensitivity,0,-10,0)'), /最多可下降/);
assert.equal(read('grossSensitivity(sensitivity,NaN,0,0)'), '');
assert.equal(read('grossSensitivity({sales:0,cost:0},0,0,0)'), '');
report.cycle_reading.driver_ids = ['unit_test'];
report.cycle_reading.perspectives[0].driver = 'unit_test';
report.cycle_reading.questions.push({id:'unit_test', title:'成本试算', detail:'情景<script>', sources:[], proxy:true, scenario:sensitivity});
const driverPanel = read('growthDrivers(state.report)');
assert.match(driverPanel, /增长从哪里来[\s\S]*假设试算[\s\S]*情景&lt;script>/);
assert.equal(driverPanel.match(/type="range"/g).length, 3);
assert.doesNotMatch(driverPanel, /<script>|NaN|Infinity/);
assert.match(read('researchCycleAnswer(state.report,"降价后需要多卖多少")'), /成本试算/);
assert.match(read('masterPerspectives(state.report)'), /成本试算[\s\S]*情景&lt;script>/);
assert.equal(read('growthDrivers({...state.report, synthetic:true})'), '');
report.cycle_reading.questions.pop();
delete report.cycle_reading.driver_ids;
delete report.cycle_reading.perspectives[0].driver;
assert.match(read('researchOpinion(state.report)'), /反过来算.*回款&lt;script>/);
assert.match(read('researchCycleAnswer(state.report, "现金缺口")'), /投入还是回款/);
assert.match(read('fundingBalance({cashflow:100,capex:95}, -20, 0)'), /缺口 15.00 元/);
assert.match(read('fundingBalance({cashflow:100,capex:95}, 0, -20)'), /余量 24.00 元/);
assert.match(read('fundingBalance({cashflow:-100,capex:95}, 20, 0)'), /缺口 175.00 元/);
assert.equal(read('fundingBalance({cashflow:null,capex:95}, 0, 0)'), '');
const base = {profit:'100000000', revenue:'1000000000', sources:[]};
context.reverseBase = base;
assert.match(read('reverseEarnings(reverseBase, 40, 10, 2)'), /4.00 亿元.*100.00%.*40.00 亿元/);
for (const invalid of ['0,10,2','10,-2,1','NaN,10,1','20,10,2.5','20,10,11']) {
  assert.equal(read(`reverseEarnings(reverseBase, ${invalid})`), '');
}
report.cycle_reading.reverse_basis = base;
report.cycle_reading.review_ids = ['collection_test'];
report.cycle_reading.questions.push({id:'collection_test', finding:'反证<script>', evidence:'收现', alternative:'重算', limit:'非回款率', sources:[]});
assert.match(read('researchOpinion(state.report)'), /投研核查[\s\S]*反证&lt;script>[\s\S]*市值倒推/);
assert.equal(read('filingChecks({...state.report, synthetic:true})'), '');
assert.equal(read('filingChecks({...state.report, interim_view:{risky:true}})'), '');
delete report.cycle_reading.reverse_basis;
delete report.cycle_reading.review_ids;
for (const [query, id] of [['净现比','cash_test'], ['应收增速','gap_receivables'], ['库存偏离','gap_inventory'], ['利润增量','profit_bridge']]) {
  report.cycle_reading.questions.push({id, title: `核对-${id}`, detail:'分解', limit:'验证条件', sources:[]});
  assert.match(read(`researchCycleAnswer(state.report, '${query}')`), new RegExp('核对-' + id));
}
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
assert.match(read('kpiTile(state.report, researchMetrics(state.report)[0])'), /上季 8.00 元 → 本期 9.00 元/);
context.state.research = {};
assert.equal(read('researchPoints(state.report,researchMetrics(state.report,"single")[0])[0].label'), '上季');
assert.match(read('researchTrends(state.report,"cash")'), /2025年第3季度<small> · 比较列/);
period.cumulative[1].sources = [{page: 2}, {page: 11}];
period.cumulative[1].yoy = '50.00';
const profitButton = basis => read(`kpiTile(state.report,researchMetrics(state.report,"${basis}")[1])`);
assert.doesNotMatch(profitButton('total'), /rs-spark/);
period.cumulative[1].previous = '4';
assert.match(profitButton('total'), /rs-spark rs-up[\s\S]*上年同期 4.00 元 → 本期 6.00 元/);
period.rows.push({key: 'profit', current: '1', yoy_previous: '2', yoy_previous_sources: [{page: 8}], unit: '元'});
assert.match(profitButton('single'), /rs-spark rs-down[\s\S]*上年同期 2.00 元 → 本期 1.00 元/);
assert.match(read('researchTrends(state.report,"profit")'), /比较列[\s\S]*4.00 元/);
period.half_year = true;
assert.equal(read('researchMetrics(state.report)[0].value'), 30);
assert.equal(read('researchMetrics(state.report)[1].value'), 6);
period.risky = true;
assert.doesNotMatch(profitButton('total'), /class="rs-spark /);
assert.equal(read('researchMetrics(state.report)[0].change'), null);
assert.doesNotMatch(read('researchTrends(state.report,"cash")'), /比较列/);
assert.match(read('researchOpinion(state.report)'), /暂不判断|暂不比较/);
assert.doesNotMatch(read('researchOpinion(state.report)'), /rs-proof|research-basis/);
console.log('Research workspace: PASS');
