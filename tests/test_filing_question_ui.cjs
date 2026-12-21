const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  esc: v => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '', periodSources: () => '<button data-action="evidence">原文依据</button>',
  state: {report: {id: 'sample', question_model_configured: true, interim_view: {half_year: false}}},
});
for (const name of ['market', 'lens']) vm.runInContext(fs.readFileSync(`web/${name}.js`, 'utf8'), ctx);
assert.match(vm.runInContext('claimPanel()', ctx), /value="model"[^>]*>.*调用 AgentArts 验真/);
assert.doesNotMatch(vm.runInContext('claimPanel()', ctx), /仅规则核对|value="rules"/);
assert.match(vm.runInContext('claimPanel()', ctx), /调用 AgentArts 验真/);
for (const interim of [undefined, {quarter: 3}, {quarter: 2, half_year: true}]) {
  ctx.state.report.interim_view = interim;
  for (const configured of [true, false, undefined]) {
    ctx.state.report.question_model_configured = configured;
    const panel = vm.runInContext('claimPanel()', ctx);
    if (configured === true) assert.match(panel, /type="submit" name="mode" value="model"/);
    else assert.match(panel, /AgentArts 未配置，暂不可调用/);
  }
}
ctx.q = {status: 'answered', question: '为什么？', conclusion: '同比下降 6.05 个百分点。', findings: [{answer: '成本变化 <b>', source: {quote: '原话<script>'}}], sources: []};
const answer = vm.runInContext('filingQuestionResult(q)', ctx);
assert.match(vm.runInContext('claimResult({kind:"filing_question_job",job:{question:"问题是什么？",status:"running"}})', ctx), /后台处理中.*问题是什么？.*切换页面不会中断/);
assert.doesNotMatch(fs.readFileSync('web/lens.js', 'utf8'), /research: true, provider:/);
assert.match(answer, /回答由华为云 AgentArts 生成/);
assert.match(vm.runInContext('filingQuestionResult({...q, provider:"agentarts"})', ctx), /回答由华为云 AgentArts 生成/);
assert.match(vm.runInContext('filingQuestionResult({...q, findings:[], provider:"agentarts", model_invoked:true, reason:"no_validated_answer"})', ctx), /华为云 AgentArts/);
ctx.publicResult = {...ctx.q, provider:'agentarts', findings: [
  {section:'核心判断',answer:'不能只看增速',source:{kind:'check',quote:'复算内容',scope:'单季',sources:[]}},
  {section:'公告交叉验证',answer:'仍需区分时点',source:{kind:'announcement',date:'2026-10-27',page:2,title:'<测试>',quote:'公告摘录',url:'https://invalid.test/test.pdf'}}
],research:{methods:['增长分析'],public:{status:'partial',sources:[{title:'业绩预告',date:'2026-10-27',url:'https://static.cninfo.com.cn/finalpage/2026-10-27/123456.pdf'}]}}};
const research = vm.runInContext('filingQuestionResult(publicResult)',ctx);
assert.match(research,/回答由华为云 AgentArts 生成.*核心判断.*程序复算 · 单季.*公告交叉验证.*&lt;测试>.*文章方法库.*增长分析.*仅检索部分公告.*static.cninfo.com.cn/s);
assert.doesNotMatch(research,/invalid.test/);
assert.match(research, /回答由华为云 AgentArts 生成/);
assert.match(answer, /回答由华为云 AgentArts 生成/);
assert.match(answer, /成本变化 &lt;b>/);
assert.match(answer, /为什么？/);
assert.match(answer, /同比下降 6\.05/);
assert.match(answer, /原话&lt;script>/);
assert.match(answer, /data-action="evidence"/);
assert.doesNotMatch(answer, /推理跳跃/);
assert.match(vm.runInContext('filingQuestionResult({status:"model_failed", question:"问题", provider:"agentarts", model_invoked:true, failure_reason:"HTTP 502"})', ctx), /华为云 AgentArts.*已发起调用.*HTTP 502/);
assert.match(vm.runInContext('filingQuestionResult({status:"not_configured", provider:"agentarts", model_invoked:false, failure_reason:"未配置凭据"})', ctx), /AgentArts.*未发起调用.*未配置凭据/);
assert.doesNotMatch(vm.runInContext('filingQuestionResult({status:"route_changed", provider:"agentarts"})', ctx), /AgentArts 服务已切换/);
assert.match(vm.runInContext('filingQuestionResult({status:"no_evidence", reason:"no_validated_answer", provider:"agentarts", model_invoked:true, findings:[]})', ctx), /模型已返回内容.*没有段落通过.*证据校验/);
assert.match(vm.runInContext('filingQuestionResult({status:"no_evidence", reason:"no_filing_evidence", provider:"agentarts", model_invoked:false, findings:[]})', ctx), /AgentArts 通道 · 未调用模型[\s\S]*没有找到足以支持回答的财报原文/);
assert.doesNotMatch(vm.runInContext('filingQuestionResult({status:"no_evidence", conclusion:"只有复算", findings:[]})', ctx), /AI 大模型分析/);
ctx.company = {id: 'sample', listing_risk: {code:'002783'}, company_brief: {industry: {value: '化学制品', url:'https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/Index?type=web&code=SZ002783', source_label:'东方财富 F10 · 行业分类'}}};
assert.match(vm.runInContext('companyOverview(company)', ctx), /emweb\.securities\.eastmoney\.com.*东方财富 F10/);
console.log('Filing question UI: PASS');
