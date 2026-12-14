const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  state: {report: {source_type: 'pdf', narrative: {explanations: []}}},
  esc: v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '', locationLabel: () => '页'
});
vm.runInContext(fs.readFileSync('web/diagnosis.js', 'utf8'), ctx);
ctx.leads = [
  {terms: ['研发费用'], quote: '财务费用 -179,316,633.66 -108,243,948.94 -65.66% 主要系报告期内汇兑收益增加。研发费用 403,168,623.60 133,774,501.55 201.38% 主要系报告期内薪酬及股份支付费用增加。', page: 19, evidence_id: 'p19'},
  {terms: ['研发费用'], quote: '<img onerror="bad">研发费用其他片段', page: 20, evidence_id: 'p20'},
  {terms: ['存货'], quote: '主要系报告期内免抵税额增加。资产减值损失 -79,479,126.57 -17,090,929.66 -365.04% 主要系报告期内存货减值情况增加。', page: 19, evidence_id: 'p19'},
  {terms: ['现金流'], quote: '投资活动产生的现金流量净额 -1,497,014,138.07 -449,590,293.34 -232.97%', page: 22, evidence_id: 'p22'}
];
const render = () => vm.runInContext('diagnosisLeads(leads)', ctx);
let html = render();
assert.match(html, /研发支出花在了哪里/);
assert.equal((html.match(/class="lead-card"/g) || []).length, 3, 'one card per topic, not per raw snippet');
const visible = html.replace(/<details class="lead-raw">[\s\S]*?<\/details>/g, '');
assert.ok(!visible.includes('403,168,623.60'), 'raw precision only appears in closed details');
assert.ok(!visible.includes('汇兑收益增加'), 'unrelated financial-expense explanation is never a research summary');
assert.match(visible, /尚未整理出可直接阅读的解释/);
assert.match(visible, /不能据此判断库存积压/);
assert.match(visible, /不是经营现金流/);
assert.ok(!html.includes('<img'), 'raw excerpts remain escaped');
assert.match(html, /data-action="evidence" data-id="p20"/);
assert.ok(!html.includes('<details class="lead-raw" open'), 'raw text is collapsed by default');
ctx.state.report.narrative.explanations = [{id: 'research', label: '研发费用', reason: '报告期内薪酬及股份支付费用增加', page: 19, evidence_id: 'p19'}];
html = render();
assert.match(html, /年报中的相关解释/);
assert.match(html, /报告期内薪酬及股份支付费用增加/);
ctx.state.report.narrative.explanations[0].page = 99;
ctx.state.report.narrative.explanations[0].evidence_id = 'p99';
assert.ok(!render().includes('年报中的相关解释'), 'do not attribute an explanation to a different source page');
assert.match(vm.runInContext('diagnosisLeads([])', ctx), /未检索到/);
console.log('Readable investigation leads: PASS');
