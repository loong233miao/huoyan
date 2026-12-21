const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const context = vm.createContext({
  icon: () => '', esc: value => String(value ?? '').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  reportTitle: report => report,
  data: {period:'2025Q4',periods:['2025Q4'],catalog:15,matched:14,single:12,industries:['<行业>'],rows:[],page:1,page_size:20,total:0},
  row: {quarter:{revenue:150,profit:20,core:4}, base:{revenue:100,profit:10,core:6}, ttm:{cash:10,capex:30},
    peers:{revenue:{median:10,gap:40}},flags:[],industrial:true}
});
for (const file of ['market', 'market-screen']) vm.runInContext(fs.readFileSync(`web/${file}.js`, 'utf8'), context);
const run = source => vm.runInContext(source, context);
assert.match(run('evidenceStatus("long-review",{performance:{count:4},source_review_count:6,issues:["缺快照"]})'),/连续 4 年三表，6 年报核对，1 项缺口/);
assert.match(run('screenResults(data)'), /目录 15 份，匹配三表 14 份，可算单季营收 12 家/);
assert.doesNotMatch(run('screenResults(data)'), /<行业>/);
assert.match(run('screenReportLink({code:"600001",year:"2025"})'), /2025Q4/);
assert.match(run('screenReportLink({code:"600001",year:"2025",interim:{quarter:2}})'), /2025Q2/);
assert.equal(run('screenReportLink({synthetic:true,code:"600001",year:"2025"})'), '');
assert.equal(run('screenReportLink({code:"600001",year:"2025",interim:{risky:true}})'), '');
assert.equal(run('screenPct(null)'), '—');
assert.equal(run('screenAmount(0)'), '0 元');
assert.match(run('screenChallenges(row)'), /实际多 40 元.*扣非没有支持利润改善.*缺口 20 元/s);
assert.doesNotMatch(run('screenChallenges({...row,industrial:false})'), /巴菲特/);
context.review = {model:{label:'电子制造',driver:'出货量',check:'良率'},conclusion:'<核实>',pro:['营收增加'],con:['扣非下降'],unknown:[],risks:[],perspectives:[{name:'查理·芒格',title:'剔除单季',finding:'现金',challenge:'季节性'}]};
assert.match(run('businessReview(review)'), /&lt;核实>.*良率.*营收增加.*扣非下降/s);
assert.match(run('screenChallenges(row, review)'), /查理·芒格.*季节性/s);
context.annualOverviewKeys = ['revenue', 'profit'];
context.researchMetrics = () => [{key:'revenue',value:100,sources:[{}]}, {key:'profit',value:300,sources:[]}];
context.report = {code:'600001',year:'2025'};
assert.match(run('screenDiscrepancies({code:"600001",period:"2025Q4"},{revenue:110},report)'), /有差异.*100.*110/);
assert.equal(run('screenDiscrepancies({code:"600001",period:"2025Q4"},{revenue:100,profit:20},report)'), '');
assert.equal(run('screenDiscrepancies({code:"600001",period:"2025Q3"},{revenue:110},report)'), '');
context.products = {rows:[{name:'产品<甲>',sales:120,share:100,margin:30,previous_margin:20,previous_sales:100,change:20,gross_change:16,sales_effect:4,margin_effect:12}],
  requested:'2025Q3',period:'2025Q2',prior_period:'2024Q2',symbol:'SH600001',driver:'产品<甲>',comparable:1,complete:true,total:120,revenue:130,gap:10};
assert.match(run('productBreakdown(products)'), /仅参考 2025Q2.*产品&lt;甲>.*相差 10 元.*贡献 4 元.*贡献 12 元.*合计 16 元/s);
assert.doesNotMatch(run('productBreakdown({...products, symbol:"not-valid",driver:null,financial:true})'), /F10|毛利率由/);
context.capacity = {status:'matched',period:'2026Q3',sector:'通用设备制造业',rate:70,delta:-2,published:'2026-10-19',url:'https://www.stats.gov.cn/sj/zxfb/202610/t20261019_1965611.html'};
assert.match(run('capacityReading(capacity, {row, breadth:{inventory_gap:5}})'), /70.00%.*供给扩张.*偏快.*国家统计局原表/s);
assert.doesNotMatch(run('capacityReading({...capacity,status:"unmapped",url:"https://example.com"}, {row})'), /href|70.00%/);
assert.match(run('capacityReading({...capacity,phase:"趋势",history:[capacity]}, {row})'), /趋势.*2026Q3/s);
assert.match(run('timelineReading({status:"partial",events:[{group:"<合同>",title:"<项目>"},{group:"<合同>"}]})'), /不完整.*同名线索.*&lt;项目>/s);
assert.match(run('valueChain(row,{groups:[],near:[],drivers:null})'), /不强行指定/);
assert.match(run('forensicReading({status:"matched",rows:[{notices:{}}],tests:[{label:"收现",value:-120,warning:true}]})'), /优先查.*-120 元/);
context.annual = {cutoff:'2026-04-20',reports:[{status:'read',year:2025,total:192,scanned:192,readable:179,ratios:[],
  leads:[{label:'<附注>',text:'<正文>',page:126}],plans:[{year:2025,category:'经营目标',text:'<计划>',target:120,actual:100,gap:-20,met:false}]}]};
assert.match(run('annualReading(annual)'), /179 页.*&lt;计划>.*未达到.*&lt;附注>/s);
assert.doesNotMatch(run('annualReading(annual)'), /<计划>|<正文>/);
context.operations = {coverage:'partial',cutoff:'2026-10-25',count:1,sources:[{
  title:'<公告>',id:'22',status:'read',date:'2026-10-25',pages:2,total:2,url:'https://static.cninfo.com.cn/finalpage/2026-10-25/22.pdf',
  prior_url:'https://static.cninfo.com.cn/finalpage/2025-10-25/11.pdf',
  excerpts:[{topic:'order',text:'<签约>',stage:'签约线索，非收入',page:2},{topic:'project',text:'<项目>试生产',stage:'试产线索，非达产',page:1}],
  tables:{sale:[{name:'产品<甲>',unit:'元/吨',prior:20,current:22,change:10,page:2}],purchase:[{name:'<原料>',unit:'元/吨',prior:10,current:14,change:40,page:2}],
    volume:[{name:'产品<甲>',unit:'吨',sales_change:-20,sales:80,previous_sales:100,output:90,page:2,prior_page:1,bridge:{change:-240,price:160,volume:-400,residual:0,price_page:2}}]}
}]};
const operating = run('operationsReading(operations)');
assert.match(operating, /分页未核全.*22.pdf#page=2.*11.pdf#page=1.*销量贡献.*未解释差额.*试算成本传导/s);
assert.doesNotMatch(operating, /<公告>|<甲>|<签约>|<项目>|<原料>/);
assert.equal(run('operatingPage("https://example.com/22.pdf",1)'), '');
assert.equal(run('operatingPage(operations.sources[0].url,-1)'), '');
assert.match(run('evidenceStatus("operations",operations)'), /分页不全/);
assert.match(run('evidenceStatus("products",products)'), /前期参考/);
const debate = run('evidenceDebate({operations, row, capacity, products})');
assert.match(debate, /最需要解释的分歧.*40.00%.*不是全公司收入/s);
assert.match(run('operatingConflict({row,capacity,breadth:{growing:3,count:4}},null,null)'), /3\/4.*利用率下滑/);
assert.equal(run('operatingConflict({row,capacity,breadth:{growing:2,count:2}},null,null)'), '');
assert.match(debate, /林奇.*90.91.*涨价与缩量.*段永平.*40.00%.*芒格.*非收入.*巴菲特.*-22 元.*马克斯.*格雷厄姆.*2025Q2/s);
assert.doesNotMatch(debate, /<甲>|<签约>|<原料>|<项目>/);
assert.doesNotMatch(run('evidenceDebate({operations, row:{}})'), /巴菲特|马克斯|格雷厄姆/);
assert.match(run('evidenceDebate({row})'), /缺数不推断/);
assert.match(run('evidenceDebate({row,"annual-evidence":{reports:[{year:2025,ratios:[{label:"净息差",current:1.87,delta:-.11}]}]}})'),/净息差 1.87%.*不是本季比率/);
context.tables = context.operations.sources[0].tables;
assert.equal(run('costScenario(tables,0,0,.75).net'), -1);
assert.equal(run('costScenario(tables,0,0,.75).threshold'), .5);
assert.equal(run('costScenario(tables,0,0,0)'), null);
assert.equal(run('costScenario(tables,0,1,1)'), null);
assert.equal(run('costScenario({...tables,purchase:[{...tables.purchase[0],unit:"美元/吨"}]},0,0,1)'), null);
context.operations.sources[0].contracts = {amount:100000000,growth:5,page:2};
context.operations.sources[0].excerpts[1].text = '投资建设的楼盘持续热销';
assert.doesNotMatch(run('evidenceDebate({row,operations})'), /扩产要用谁的钱/);
assert.match(run('evidenceDebate({row:{rates:{revenue:10}},operations})'), /累计新签 1.00 亿.*不能直接估算转化率/);
assert.match(run('operationsReading(operations)'), /不等于已确认收入/);

async function checkEvidenceSwitch() {
  context.$ = () => null;
  context.button = {nextElementSibling:{isConnected:true}};
  context.console = {error: error => { context.error = error.message; }};
  context.current = {row:{code:'600001',period:'2026Q3',id:'22'}};
  run('activeMarketReview = current');
  context.fetch = async () => ({ok:true,json:async () => ({code:'600002',requested:'2026Q3',document:'22'})});
  await run('loadPublicEvidence(button,"operations",operationsReading,"查询")');
  assert.match(context.error, /公告或期间变化/);
  assert.equal(context.current.operations, undefined);
  assert.equal(context.button.disabled, false);
  context.fetch = async () => {
    run('activeMarketReview = {row:{code:"600002"}}');
    return {ok:true,json:async () => ({...context.operations,code:'600001',requested:'2026Q3',document:'22'})};
  };
  await run('loadPublicEvidence(button,"operations",operationsReading,"查询")');
  assert.equal(run('activeMarketReview.operations'), undefined);
  assert.equal(context.current.operations, undefined);
  assert.equal(context.button.nextElementSibling.innerHTML, '');
}
checkEvidenceSwitch().then(() => console.log('Market screen: PASS')).catch(error => { console.error(error); process.exitCode = 1; });
