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
console.log('Market screen: PASS');
context.capacity = {status:'matched',period:'2026Q3',sector:'通用设备制造业',rate:70,delta:-2,published:'2026-10-19',url:'https://www.stats.gov.cn/sj/zxfb/202610/t20261019_1965611.html'};
assert.match(run('capacityReading(capacity, {row, breadth:{inventory_gap:5}})'), /70.00%.*供给扩张.*偏快.*国家统计局原表/s);
assert.doesNotMatch(run('capacityReading({...capacity,status:"unmapped",url:"https://example.com"}, {row})'), /href|70.00%/);
