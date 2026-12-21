const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const storage = new Map();
const ctx = vm.createContext({localStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
  esc: v => String(v ?? '').replaceAll('<','&lt;'),
  state: {reports: [{id: 'h1', interim: {year: 2026, quarter: 2, half_year: true, tracking: {revenue: {value: '500', previous: '400'}, cost: {value: '300', previous: '200'}, cashflow: {value: '50', previous: '20'}}}}]},
  profileRows: [{kind: 'annual', year: 2025, date: '2026-11-18'}, {kind: 'h1', year: 2026, date: '2026-08-30'}, {kind: 'q3', year: 2026, date: '2026-10-30'}],
  reportTitle: () => ({code: '600519', name: '贵州茅台', year: '2026'}),
  periodShortValue: (n,u) => `${n} ${u}`, periodDelta: (n,u) => `${n}${u}`,
});
vm.runInContext(fs.readFileSync('web/tracking.js', 'utf8'), ctx);
const run = code => vm.runInContext(code, ctx);
assert.equal(run(`latestTrackingDisclosure(profileRows).kind`), 'q3');
assert.equal(run(`trackedMetrics(state.reports[0], ['margin','cash']).map(x => [x.value,x.change]).join(';')`), '40,-10;50,150');
assert.equal(run(`trackedMetrics(state.reports[0], ['margin'])[0].scope`), '半年累计');
run(`saveTracking('600519','贵州茅台',['margin','cash'],'<脚本>回款问题')`);
assert.match(run('trackingPanel()'), /&lt;脚本>回款问题/);
assert.match(run('trackingPanel()'), /半年累计/);
assert.doesNotMatch(run('trackingPanel()'), /营业收入/);
run(`saveTracking('600519','贵州茅台',[], '', true)`);
assert.match(run('trackingPanel()'), /还没有关注公司/);
ctx.state.reports.push({...ctx.state.reports[0]});
assert.equal(run('trackingPanel()').match(/class="track-suggestion"/g).length, 1);
ctx.state.reports = [{synthetic: true}];
assert.doesNotMatch(run('trackingPanel()'), /track-suggestion/);
assert.match(run('trackingPanel()'), /data-library="market"/);
console.log('Personal tracking UI: PASS');
