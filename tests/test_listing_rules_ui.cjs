const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const esc = v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const ctx = vm.createContext({esc, icon: () => '', console, state: {report: null}});
vm.runInContext(fs.readFileSync('web/market.js', 'utf8'), ctx);
ctx.result = {status: 'checked', code: '002783', annual: {year: 2025}, as_of: '2026-11-19', quote_as_of: '2026-11-18',
  rule_url: 'https://www.szse.cn/lawrules/rule/stock/t20260424_620193.html', checks: [
    {group: '财务类 *ST', article: '9.3.1（二）', title: '净资产为负', condition: '归母净资产 < 0', detail: '26 亿元', status: 'not_met',
      sources: [{url: 'https://static.cninfo.com.cn/finalpage/2026-04-25/1225189804.PDF', label: '期末归母净资产', page: 73}]},
    {group: '重大违法退市', article: '9.5.2（一）', title: '欺诈发行', condition: '处罚决定', detail: '尚缺监管认定', status: 'unknown',
      sources: [{url: 'javascript:alert(1)', label: 'bad'}]},
  ]};
const content = vm.runInContext('listingRulesMarkup(result)', ctx);
assert.match(content, /未触及 1 项/);
assert.match(content, /证据不足 1 项/);
assert.match(content, /9\.3\.1（二）/);
assert.match(content, /触发条件/);
assert.match(content, /本次核查/);
assert.match(content, /26 亿元/);
assert.match(content, /#page=73/);
assert.match(content, /归母净资产 &lt; 0/);
assert.doesNotMatch(content, /javascript:|不存在退市风险/);
assert.match(vm.runInContext('listingRulesMarkup({status:"unavailable", notice:"源不可用"})', ctx), /重试核查/);
console.log('listing rules ui ok');
