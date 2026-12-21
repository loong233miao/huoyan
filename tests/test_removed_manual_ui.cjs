const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('web/app.js', 'utf8');
const getFunction = name => {
  const match = source.match(new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n\\}`));
  assert.ok(match, name);
  return match[0];
};
const context = vm.createContext({state:{tab:'diagnosis',status:{},report:{findings:[],metrics:[],claims:[],synthetic:false,diagnosis:{},narrative:{explanations:[]}}},
  icon:()=>'',esc:String,reportCockpit:()=>'',researchOpinion:()=>'',analystDesk:()=>'',briefDesk:()=>'',companyOverview:()=>'',listingRiskPanel:()=>'',
  bridgePanel:()=>'',claimPanel:()=>'',explainPanel:()=>'',changesPanel:()=>'',evidencePanel:()=>'',
  diagnosisPanel:()=>'<p>经营诊断</p>',
  tabButton:(id,label)=>`<button data-tab="${id}" aria-selected="${context.state.tab === id}">${label}</button>`});
for(const name of ['workspacePanelContent','scanPanel','reportView','statusView','rulesView']) vm.runInContext(getFunction(name),context);
vm.runInContext(fs.readFileSync('web/reading-guide.js', 'utf8'), context);
const report = vm.runInContext('reportView()',context);
for(const label of ['事实账本','人工核查','手动编辑','高级']) assert.ok(!report.includes(label),label);
assert.deepEqual([...report.matchAll(/data-tab="(\w+)"/g)].map(match=>match[1]),
  ['diagnosis','explain','bridge','claim','changes','evidence']);
assert.doesNotMatch(report,/三项初筛|automatic-list|auto-card/);
const status = vm.runInContext('statusView()',context);
assert.ok(!/确定性核查引擎|事实账本|人工核查|手动编辑/.test(status));
assert.ok(!/失败退回规则/.test(status));
const rules = vm.runInContext('rulesView()',context);
assert.ok(!/高级人工核查|金额核对|方向核对/.test(rules));
for(const tab of ['ledger','inputs','findings','automatic']){
  context.state.tab=tab;
  assert.match(vm.runInContext('workspacePanelContent()',context),/经营诊断/,'old tab state falls back to diagnosis');
  assert.equal(context.state.tab,'diagnosis');
}
vm.runInContext(fs.readFileSync('web/diagnosis.js', 'utf8'),context);
context.state.report = {description:'旧报告',automatic:{items:[]}};
context.state.tab = 'automatic';
const legacy = vm.runInContext('reportView()',context);
assert.match(legacy,/data-tab="diagnosis" aria-selected="true"/);
assert.match(legacy,/生成经营诊断/);
assert.doesNotMatch(legacy,/三项初筛|automatic-list|auto-card|summary-grid/);
console.log('Removed manual workflow UI: PASS');
