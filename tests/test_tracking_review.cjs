const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const storage = new Map();
const state = {reports: [], status: {tracking_sync: true}};
const ctx = vm.createContext({state, localStorage: {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value)},
  esc: value => String(value ?? '').replaceAll('<', '&lt;'), periodShortValue: String, periodDelta: String,
  $: () => null, verifyCatalog: data => data, document: {hidden: false}});
const load = name => vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), ctx);
load('insights'); load('tracking');
const code = '600519';
function fixture(year, quarter, inventory, profit, id = `${year}-${quarter}`) {
  const tracking = {inventory: {value: inventory, previous: 1, page: 9, evidence_id: 'p9'},
    revenue: {value: 120, previous: 100}, profit: {value: profit, previous: 10}, cashflow: {value: 30, previous: 25}};
  return {id, interim: {code, year, quarter, tracking}, disclosure: {code, year, date: `${year}-0${quarter * 3}-30`, id}};
}
const start = fixture(2024, 1, 40, 14), later = fixture(2025, 1, 60, 10), last = fixture(2026, 1, 59, 15);
const risky = structuredClone(later);
risky.interim.risky = true;
risky.interim.tracking.profit.yoy = 100;
assert.equal(ctx.trackedMetrics(risky, ['profit'])[0].change, null);
assert.equal(ctx.trackedMetrics(later, ['inventory'])[0].change, null);
assert.equal(ctx.trackedMetrics(later, ['inventory'], start)[0].change, 50);
assert.equal(ctx.trackedMetrics(later, ['inventory'], last)[0].change, null);
assert.equal(ctx.trackedMetrics(later, ['inventory'], fixture(2024, 2, 10, 10))[0].change, null);
const negative = structuredClone(later);
negative.interim.tracking.profit = {value: 5, previous: -10, yoy: 150};
assert.equal(ctx.trackedMetrics(negative, ['profit'])[0].change, null);
const options = {source: start, rules: ['inventory', 'profit'], auto: false};
const save = () => ctx.saveTracking(code, '公司', ['inventory', 'profit'], '私人笔记', false, options);
const item = () => ctx.getTracking()[0];
state.reports = [start]; save();
state.reports = [later, start]; ctx.recordTracking();
const first = item().history;
assert.equal(first.length, 2);
assert.equal(first[1].verdict, '出现反证');
assert.equal(ctx.trackingUnread(), 1);
ctx.markTrackingRead(code);
assert.equal(ctx.trackingUnread(), 0);
state.reports.unshift(last); ctx.recordTracking();
assert.deepEqual(item().history.slice(0, 2), first);
assert.equal(item().history[2].verdict, '得到支持');
assert.equal(ctx.trackingUnread(), 1);
storage.clear(); save();
assert.deepEqual(item().history.slice(0, 2).map(row => row.checks), first.map(row => row.checks));
assert.match(ctx.trackingPanel(), /历史回放/);
assert.match(ctx.trackingPanel(), /paired-evidence/);
const before = item().history;
ctx.saveTracking(code, '公司', ['cash'], '新问题', false, {rules: ['cash']});
assert.deepEqual(item().history, before);
assert.equal(item().plans[0].question, '私人笔记');
assert.equal(item().plans[1].question, '新问题');
assert.doesNotMatch(ctx.trackingPrompt(item()), /私人笔记|新问题/);
const revised = fixture(2026, 1, 60, 8, 'revised');
revised.disclosure.date = '2026-05-02';
state.reports.unshift(revised); ctx.recordTracking(); ctx.recordTracking();
assert.equal(item().history.length, 4);
assert.match(ctx.trackingPanel(), /同一期/);
storage.clear(); state.reports = [start, risky]; save();
assert.equal(item().history.at(-1).verdict, '口径不可比');
storage.clear(); state.reports = [start, {...later, synthetic: true}]; save();
assert.equal(item().history.length, 1);
storage.clear(); state.reports = [start, last]; save();
const missing = item().history.at(-1);
assert.equal(missing.verdict, '证据不足');
assert.match(ctx.trackingPanel(), /2025 年一季报/);
state.reports.unshift(later); ctx.recordTracking();
assert.deepEqual(item().history[1], missing);
assert.equal(ctx.latestTrackingEntry(item()).verdict, '得到支持');
assert.match(ctx.trackingPanel(), /补证前/);
assert.equal(item().history.at(-1).replay, true);
storage.clear(); state.reports = [later, start];
ctx.saveTracking(code, '公司', ['inventory','profit'], '', false, {...options, inverse: ['inventory']});
assert.equal(item().history.at(-1).verdict, '部分承压');
assert.match(ctx.trackingPanel(), /符合：存货增速更快/);
assert.match(ctx.trackingPanel(), /反证：归母利润增速落后/);
storage.clear(); state.reports = [start]; save();
console.log('Tracking review, chronology and immutable evidence: PASS');

async function syncTest() {
  const calls = [], imports = [];
  const rows = [last, later].map(report => ({...report.disclosure, kind: 'q1'}));
  let offline = false;
  ctx.marketApi = async (path, options) => {
    calls.push({path, options});
    if (path.endsWith('/sync')) {
      if (offline) throw new Error('offline');
      return {code, complete: true};
    }
    return {rows, kind: 'all'};
  };
  ctx.importMarketFiling = async row => {
    imports.push(row.id);
    state.reports.push(row.id === later.id ? later : last);
  };
  ctx.refreshReports = async () => ctx.recordTracking();
  await ctx.refreshTracking(true);
  assert.deepEqual(imports, []);
  assert.equal(ctx.trackingUnread(), 1);
  options.auto = true;
  save(); offline = true;
  await ctx.refreshTracking(true);
  assert.deepEqual(imports, []);
  offline = false;
  await Promise.all([ctx.refreshTracking(true), ctx.refreshTracking(true)]);
  await ctx.refreshTracking(true);
  assert.deepEqual(imports, [later.id, last.id]);
  assert.doesNotMatch(JSON.stringify(calls), /私人笔记/);
  assert.equal(item().history.length, 3);
  assert.equal(item().history[1].verdict, '出现反证');
  console.log('Opt-in sequential filing imports, fallback and privacy: PASS');
}
syncTest().catch(error => { console.error(error); process.exitCode = 1; });
