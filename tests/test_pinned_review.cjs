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
  console.log('Quarterly hypothesis history: PASS');
})().catch(error => { console.error(error); process.exitCode = 1; });
