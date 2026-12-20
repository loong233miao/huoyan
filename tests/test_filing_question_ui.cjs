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
assert.match(answer, /模型直连生成 · 未经过 AgentArts/);
assert.match(vm.runInContext('filingQuestionResult({...q, provider:"agentarts"})', ctx), /回答由华为云 AgentArts 生成/);
assert.match(vm.runInContext('filingQuestionResult({...q, findings:[], provider:"agentarts", model_invoked:true, reason:"no_validated_answer"})', ctx), /华为云 AgentArts/);
ctx.publicResult = {...ctx.q, provider:'direct', findings: [
  {section:'核心判断',answer:'不能只看增速',source:{kind:'check',quote:'复算内容',scope:'单季',sources:[]}},
  {section:'公告交叉验证',answer:'仍需区分时点',source:{kind:'announcement',date:'2026-10-27',page:2,title:'<测试>',quote:'公告摘录',url:'https://invalid.test/test.pdf'}}
],research:{methods:['增长分析'],public:{status:'partial',sources:[{title:'业绩预告',date:'2026-10-27',url:'https://static.cninfo.com.cn/finalpage/2026-10-27/123456.pdf'}]}}};
const research = vm.runInContext('filingQuestionResult(publicResult)',ctx);
assert.match(research,/模型直连生成 · 未经过 AgentArts.*核心判断.*程序复算 · 单季.*公告交叉验证.*&lt;测试>.*文章方法库.*增长分析.*仅检索部分公告.*static.cninfo.com.cn/s);
assert.doesNotMatch(research,/invalid.test/);
assert.match(research, /模型直连生成 · 未经过 AgentArts/);
assert.match(answer, /模型直连生成 · 未经过 AgentArts/);
assert.match(answer, /成本变化 &lt;b>/);
assert.match(answer, /为什么？/);
assert.match(answer, /同比下降 6\.05/);
assert.match(answer, /原话&lt;script>/);
assert.match(answer, /data-action="evidence"/);
assert.doesNotMatch(answer, /推理跳跃/);
assert.match(vm.runInContext('filingQuestionResult({status:"model_failed", question:"问题", provider:"agentarts", model_invoked:true, failure_reason:"HTTP 502"})', ctx), /华为云 AgentArts.*已发起调用.*HTTP 502/);
assert.match(vm.runInContext('filingQuestionResult({status:"not_configured", provider:"agentarts", model_invoked:false, failure_reason:"未配置凭据"})', ctx), /AgentArts.*未发起调用.*未配置凭据/);
assert.match(vm.runInContext('filingQuestionResult({status:"no_evidence", reason:"no_validated_answer", provider:"agentarts", model_invoked:true, findings:[]})', ctx), /模型已返回内容.*没有段落通过.*证据校验/);
assert.match(vm.runInContext('filingQuestionResult({status:"no_evidence", reason:"no_filing_evidence", provider:"agentarts", model_invoked:false, findings:[]})', ctx), /AgentArts 通道 · 未调用模型[\s\S]*没有找到足以支持回答的财报原文/);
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
assert.match(overview, /AgentArts 生成.*gpt-6\.2-sol/);
assert.match(overview, /data-action="evidence"/);
assert.doesNotMatch(vm.runInContext('askResult({status:"model_failed", question:"问题"})', ctx), /AgentArts/);
assert.match(vm.runInContext('askResult({status:"no_evidence", findings:[], provider:"agentarts", model:"gpt-6.2-sol", model_invoked:true, reason:"no_validated_answer"})', ctx), /华为云 AgentArts/);
async function checkDock() {
  vm.runInContext(fs.readFileSync('web/research.js', 'utf8'), ctx);
  const calls = [];
  const desk = {id:'sample', tab:'deep', query:''};
  Object.assign(ctx.state, {view:'workspace', research:desk, claimDraft:'独立草稿'});
  ctx.state.report.question_model_configured = true;
  ctx.state.report.question_model_provider = 'agentarts';
  ctx.state.status = {ask:'agentarts', agentarts_configured:true, agentarts_connected:true};
  for (const tab of ['summary','numbers','history','sources','deep']) {
    const bar = ctx.researchAsk({...desk, tab});
    assert.match(bar, /华为云 AgentArts · 待验证/);
    assert.match(bar, /value="local"[\s\S]*value="model"/);
    assert.doesNotMatch(bar, /问答成功|网关已验证/);
  }
  ctx.state.status.agentarts_gateway_verified = true;
  assert.match(ctx.researchAsk(desk), /AgentArts · 网关已验证/);
  assert.match(ctx.researchQuestionRoute({question_model_configured:true, question_model_provider:'direct'}, desk), /模型直连 · 未经 AgentArts/);
  assert.match(ctx.researchQuestionRoute({question_model_configured:false}, desk), /仅查原文/);
  ctx.$ = () => null;
  ctx.confirm = message => { assert.match(message, /华为云 AgentArts/); return false; };
  ctx.api = async (path, options) => {
    calls.push([path, JSON.parse(options.body)]);
    return {...ctx.q, provider:'agentarts', model:'cloud-model', question_id:'1234567890abcdef'};
  };
  const form = {elements: {query: {value:'为什么？'}}};
  await ctx.researchSearch(form, true);
  assert.equal(calls.length, 0);
  ctx.confirm = () => true;
  await ctx.researchSearch(form, true);
  assert.deepEqual(calls, [['/api/reports/sample/question',{text:'为什么？',consent:true,research:true,provider:'agentarts'}]]);
assert.match(desk.results, /回答由华为云 AgentArts 生成.*cloud-model.*核对编号.*1234567890abcdef/s);
  assert.match(ctx.researchAsk(desk), /AgentArts · 上次问答成功/);
  assert.equal(ctx.state.claimDraft, '独立草稿');
  ctx.api = async () => ({status:'model_failed'});
  await ctx.researchSearch(form, true);
  assert.match(ctx.researchAsk(desk), /AgentArts · 上次调用失败/);
  assert.doesNotMatch(ctx.researchAsk(desk), /1234567890abcdef|上次问答成功/);
  ctx.api = async () => ({status:'no_evidence', findings:[]});
  await ctx.researchSearch(form, true);
  assert.doesNotMatch(ctx.researchAsk(desk), /核对编号|上次问答成功/);
  ctx.api = async () => { ctx.state.report = {id:'another'};ctx.state.research = {id:'another',tab:'deep'};return ctx.q; };
  await ctx.researchSearch(form, true);
  assert.equal(ctx.state.research.results, undefined);
  console.log('Filing question UI: PASS');
}
checkDock().catch(error => { console.error(error); process.exitCode = 1; });
