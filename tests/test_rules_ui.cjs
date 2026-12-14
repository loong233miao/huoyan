const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const source = fs.readFileSync('web/app.js', 'utf8');
const rules = source.match(/function rulesView\(\) \{[\s\S]*?\n\}/);
assert.ok(rules, 'Rules view must exist');
const html = vm.runInNewContext(`${rules[0]}\nrulesView()`);
assert.ok(!html.includes('三人协作建议'), 'Team planning belongs in docs, not the product UI');
assert.ok(!html.includes('team-grid'), 'No internal team allocation in the rules page');
assert.ok(html.includes('先检查口径，再进行计算'));
assert.ok(!html.includes('金额核对'));
assert.ok(html.includes('同比核对'));
assert.ok(!html.includes('方向核对'));
for (const title of ['增长质量', '利润含金量', '应收与回款', '存货与备货', '盈利结构', '扣非与归母分化']) {
  assert.ok(html.includes(title), `Missing diagnosis method: ${title}`);
}
assert.ok(html.includes('10个百分点'));
assert.ok(html.includes('80%'));
assert.ok(html.includes('20个百分点'));
assert.ok(html.includes('关键词线索'));
assert.ok(html.includes('不是因果结论'));
assert.ok(html.includes('待核对金额和原文页码'));
assert.ok(!html.includes('高级人工核查'));
assert.ok(html.includes('自动初筛'));
assert.ok(html.includes('method-workflow'));
console.log('Rules UI content: PASS');
