const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  esc: v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '', periodSources: () => '<button data-action="evidence">原文依据</button>',
  state: {report: {id: 'sample', question_model_configured: true, interim_view: {half_year: false}}},
});
for (const name of ['market', 'lens']) vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), ctx);
assert.match(vm.runInContext('claimPanel()', ctx), /value="model"[^>]*>.*调用模型分析/);
assert.match(vm.runInContext('claimPanel()', ctx), /value="rules"[^>]*>.*仅规则核对/);
for (const interim of [undefined, {quarter: 3}, {quarter: 2, half_year: true}]) {
  ctx.state.report.interim_view = interim;
  for (const configured of [true, false, undefined]) {
    ctx.state.report.question_model_configured = configured;
    assert.match(vm.runInContext('claimPanel()', ctx), /type="submit" name="mode" value="model".*type="submit" name="mode" value="rules"/, 'the first submit button is AI, never rules');
  }
}
ctx.q = {status: 'answered', question: '为什么？', conclusion: '同比下降 6.05 个百分点。', findings: [{answer: '成本变化 <b>', source: {quote: '原话<script>'}}], sources: []};
const answer = vm.runInContext('filingQuestionResult(q)', ctx);
assert.match(answer, /AI 大模型分析/);
assert.match(vm.runInContext('filingQuestionResult({...q, provider:"agentarts"})', ctx), /AgentArts/);
assert.doesNotMatch(answer, /AgentArts/);
assert.match(answer, /成本变化 &lt;b>/);
assert.match(answer, /为什么？/);
assert.match(answer, /同比下降 6\.05/);
assert.match(answer, /原话&lt;script>/);
assert.match(answer, /data-action="evidence"/);
assert.doesNotMatch(answer, /推理跳跃/);
assert.match(vm.runInContext('filingQuestionResult({status:"model_failed", question:"问题"})', ctx), /调用模型功能暂时失效/);
assert.doesNotMatch(vm.runInContext('filingQuestionResult({status:"no_evidence", conclusion:"只有复算", findings:[]})', ctx), /AI 大模型分析/);
ctx.company = {id: 'sample', listing_risk: {code:'002783'}, company_brief: {industry: {value: '化学制品', url:'https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/Index?type=web&code=SZ002783', source_label:'东方财富 F10 · 行业分类'}}};
assert.match(vm.runInContext('companyOverview(company)', ctx), /emweb\.securities\.eastmoney\.com.*东方财富 F10/);
vm.runInContext(fs.readFileSync('web/brief.js', 'utf8'), ctx);
ctx.state.status = {ask: 'agentarts'};
assert.match(vm.runInContext('modeBadge()', ctx), /AgentArts/);
ctx.state.status.agentarts_configured = false;
ctx.location = {hostname: '127.0.0.1', port: '8769'};
assert.match(vm.runInContext('modeBadge()', ctx), /本地预览 · AgentArts 未联机/);
assert.match(vm.runInContext('agentArtsPreviewHint()', ctx), /http:\/\/127\.0\.0\.1:8768\/reports\/sample/);
ctx.location = {hostname: 'example.test', port: '8769'};
assert.doesNotMatch(vm.runInContext('agentArtsPreviewHint()', ctx), /127\.0\.0\.1/);
ctx.state.status.agentarts_configured = true;
assert.match(vm.runInContext('modeBadge()', ctx), /问答由 AgentArts 处理/);
const overview = vm.runInContext('askResult({...q, provider: "agentarts", model: "gpt-6.2-sol"})', ctx);
assert.match(overview, /AgentArts · gpt-6\.2-sol/);
assert.match(overview, /data-action="evidence"/);
assert.doesNotMatch(vm.runInContext('askResult({status:"model_failed", question:"问题"})', ctx), /AgentArts/);
assert.doesNotMatch(vm.runInContext('askResult({status:"no_evidence", findings:[], provider:"agentarts", model:"gpt-6.2-sol"})', ctx), /AgentArts/);
async function checkDock() {
  vm.runInContext(fs.readFileSync('web/research.js', 'utf8'), ctx);
  const calls = [];
  const desk = {id:'sample', tab:'deep', query:''};
  Object.assign(ctx.state, {view:'workspace', research:desk, claimDraft:'独立草稿'});
  ctx.state.report.question_model_configured = true;
  ctx.$ = () => null;
  ctx.confirm = () => false;
  ctx.api = async (path, options) => { calls.push([path, JSON.parse(options.body)]); return ctx.q; };
  const form = {elements: {query: {value:'为什么？'}}};
  await ctx.researchSearch(form, true);
  assert.equal(calls.length, 0);
  ctx.confirm = () => true;
  await ctx.researchSearch(form, true);
  assert.deepEqual(calls, [['/api/reports/sample/question',{text:'为什么？',consent:true}]]);
  assert.match(desk.results, /AI 大模型分析/);
  assert.equal(ctx.state.claimDraft, '独立草稿');
  ctx.api = async () => { ctx.state.report = {id:'another'};ctx.state.research = {id:'another',tab:'deep'};return ctx.q; };
  await ctx.researchSearch(form, true);
  assert.equal(ctx.state.research.results, undefined);
  console.log('Filing question UI: PASS');
}
checkDock().catch(error => { console.error(error); process.exitCode = 1; });
