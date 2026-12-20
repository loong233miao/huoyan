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
console.log('Market screen: PASS');
