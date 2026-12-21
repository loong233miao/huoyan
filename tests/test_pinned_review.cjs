const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const storage = new Map();
const context = vm.createContext({
  localStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value)},
  $: () => null, esc: value => String(value).replaceAll('<','&lt;'), screenAmount: value => String(value),
  screenButton: () => '', marketLink: () => '',
  data: {row:{code:'600001',period:'2025Q4',id:'111',name:'<公司>'},review:{conclusion:'<原判断>',
    checks:[{key:'core',label:'扣非',change:-10},{key:'revenue',label:'收入',change:5}]}},
});
const run = source => vm.runInContext(source, context);
run(fs.readFileSync('web/tracking.js','utf8'));
run('pinMarketReview(data);pinMarketReview(data)');
assert.equal(run('pinnedReviews().length'), 1);
context.result = {code:'600001', period:'2026Q1', date:'2026-04-25', anchor:'111', status:'ready', original:context.data.review.checks,
  checks:[{key:'core',change:6},{key:'revenue',change:3}]};
context.marketApi = async path => {
  assert.equal(path, 'follow-up/600001?period=2025Q4');
  return context.result;
};
(async () => {
  await run('refreshPinnedReviews()');
  await run('refreshPinnedReviews()');
  assert.equal(run('pinnedReviews()[0].history.length'), 1);
  assert.match(run('pinnedPanel()'), /&lt;原判断>.*出现反证.*历史回放/s);
  context.result.checks = [{key:'core',change:-2}];
  await run('refreshPinnedReviews()');
  assert.equal(run('pinnedReviews()[0].history[1].title'), '证据不足');
  context.result.anchor = '112';
  await run('refreshPinnedReviews()');
  assert.match(run('pinnedPanel()'), /暂停复盘/);
  assert.equal(run('pinnedReviews()[0].history.length'), 2);
  storage.clear();
  run(fs.readFileSync('web/business-case.js','utf8'));
  run(fs.readFileSync('web/market-screen.js','utf8'));
  context.state = {status:{tracking_sync:true}};
  context.document = {hidden:false};
  context.icon = () => '';
  context.data.row = {...context.data.row, industry:'示例',industrial:true,flags:[],rates:{revenue:5,inventory:18},yoy:{revenue:10},
    quarter:{revenue:100,core:10,profit:12},base:{revenue:90,core:8},ttm:{revenue:400,core:40}};
  context.data.review.model = {label:'样本',driver:'数量和单价',check:'核实收入'};
  context.data.review.risks = [{title:'<存货>',check:'查库存'}];
  context.data.history = Array.from({length:8},(_,index) => ({quarter:{revenue:index < 4 ? 100 : 90,capex:5,cash:10}}));
  context.data.basis = Array.from({length:4},(_,index) => ({period:`2026Q${index+1}`,base_period:`2025Q${index+1}`,industry:'示例',base:{revenue:100,core:10,cash:0}}));
  context.data.plan = run('quarterScenario(data.row,data.basis,10,-2)');
  assert.equal(context.data.plan.targets[0].core.toFixed(2), '8.80');
  assert.equal(run('quarterScenario(data.row,data.basis,-100,0)'),null);
  assert.equal(run('quarterScenario({...data.row,industrial:false},data.basis,8,2).targets[0].core'),null);
  assert.equal(run('quarterScenario(data.row,data.basis.map(item=>({...item,comparable:false})),10,0).targets[0].revenue'),null);
  assert.match(run('researchReading(researchNote(data))'),/研究覆盖与缺口.*扣非变化主要来自规模.*6 个可用视角.*&lt;存货>/s);
  assert.doesNotMatch(run('researchNote(data).conflict'),/支持证据遇到/);
  context.data.plan.valuation = {annual:10,required:44,assumptions:[100,20,3,10,2]};
  run('pinMarketReview(data);pinMarketReview(data)');
  assert.equal(run('pinnedReviews().length'), 1);
  context.result.anchor = '111';
  context.result.basis = context.data.basis;
  context.result.periods = context.data.basis.map(({period},index) => ({period, status:index===1 ? 'pending' : 'ready', date:'2026-03-01',document:period,
    quarter:{revenue:100,core:7,cash:index===3 ? null : -1}}));
  await run('refreshPinnedReviews()');
  await run('refreshPinnedReviews()');
  assert.equal(run('pinnedReviews()[0].history.length'),3);
  assert.match(run('pinnedPanel()'),/2026Q2 未匹配.*利润率偏差贡献.*缺证/s);
  assert.doesNotMatch(run('pinnedPanel()'),/四季实际扣非/);
  context.result.periods[1].status = 'ready';
  context.result.periods[0].quarter.core = 12;
  await run('refreshPinnedReviews()');
  assert.match(run('pinnedPanel()'),/四季实际扣非 33 元.*此前复盘版本/s);
  assert.equal(run('pinnedReviews()[0].history.length'),5);
  context.result.basis = context.data.basis.slice(1);
  await run('refreshPinnedReviews()');
  assert.match(run('pinnedPanel()'),/暂停复盘/);
  run('data.plan=quarterScenario(data.row,data.basis,3,1);pinMarketReview(data)');
  assert.equal(run('pinnedReviews().length'),2);
  assert.equal(run('pinnedReviews()[1].plan.growth'),10);
  run('savePinnedReviews([{...pinnedReviews()[0],online:true}])');
  let requests = 0;
  context.marketApi = async (path,options) => { assert.equal(options.method,'POST'); requests++; return context.result; };
  await run('refreshPinnedReviews()');
  await run('refreshPinnedReviews()');
  assert.equal(requests,1);
  console.log('Quarterly hypothesis history: PASS');
})().catch(error => { console.error(error); process.exitCode = 1; });
