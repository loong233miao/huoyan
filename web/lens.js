"use strict";

// v0.4 "lens" features: profit→cash bridge, claim check and change ledger. Values come from the API only.
const VERDICT = { consistent: "与年报一致", partial: "部分成立", contradicted: "与年报不符", unverifiable: "无法核对" };
const MOVE_TONE = { new: "attention", resolved: "calm", persisting: "attention", calm: "quiet", unknown: "quiet" };
const SIGNAL_SHORT = { attention: "关注", observed: "未触发", insufficient: "暂不判断" };
const CLAIM_EXAMPLES = [
  "收入增加，但净利润没有明显增长，说明增速变缓、接近周期末期，股价即将下跌",
  "营收大增但现金流没跟上，利润是虚的，可能财务造假",
  "存货暴增，说明产品卖不出去",
  "毛利率下降，费用率上升"
];
const PERIOD_CLAIM_EXAMPLES = ["毛利率下降是哪个产品拖累的？", "单季营收同比下降", "经营现金流环比改善"];
const claimExamples = () => state.report?.interim_view ? PERIOD_CLAIM_EXAMPLES : CLAIM_EXAMPLES;
const yiText = v => v === null || v === undefined ? "—" : fixed(Number(v) / YI);
const signed = (v, digits = 2) => `${Number(v) >= 0 ? "+" : "−"}${fixed(Math.abs(Number(v)), digits)}`;
const pageButton = (eid, page, label) => eid ? `<button class="page-link" data-action="evidence" data-id="${esc(eid)}">${label ? `${esc(label)} · ` : ""}第 ${esc(page)} 页</button>` : "";

function cashPerProfit(bridge, side = "current") {
  if (!bridge || bridge.status !== "balanced") return null;
  const n = Number(bridge.net_profit[side]), t = Number(bridge.total[side]);
  return n > 0 ? t / n : null;
}

function bridgeSteps(b, side) {
  const row = id => b.rows.find(r => r.id === id);
  const num = v => v === null || v === undefined ? 0 : Number(v);
  const steps = [{ kind: "start", label: "净利润", value: num(b.net_profit[side]), page: row("net_profit")?.page, eid: row("net_profit")?.evidence_id }];
  const plan = [["noncash", "折旧、摊销与减值加回", "group"], ["nonoperating", "投资、筹资类损益剔除", "group"], ["tax", "递延所得税", "group"],
    ["inventory", "存货变动", "row"], ["receivables", "经营性应收变动", "row"], ["payables", "经营性应付变动", "row"], ["other", "其他", "row"]];
  for (const [id, label, kind] of plan) {
    const members = kind === "group" ? b.rows.filter(r => r.group === id) : [row(id)].filter(Boolean);
    if (!members.length) continue;
    const value = kind === "group" ? num((b.groups.find(g => g.id === id) || {})[side]) : num(members[0][side]);
    const src = members.find(m => m[side] !== null) || members[0];
    steps.push({ kind: "delta", id, label, value, members, page: src.page, eid: src.evidence_id });
  }
  steps.push({ kind: "end", label: "经营活动现金流量净额", value: num(b.total[side]), page: b.total.page, eid: b.total.evidence_id });
  return steps;
}

function waterfall(b, side) {
  const steps = bridgeSteps(b, side);
  let running = 0;
  const spans = steps.map(s => {
    if (s.kind === "start") { running = s.value; return [0, s.value]; }
    if (s.kind === "end") return [0, s.value];
    const from = running; running += s.value; return [from, running];
  });
  const extent = Math.max(...steps.map(s => Math.abs(s.value)), YI / 100);
  const rawStep = extent / 2;
  const magnitude = 10 ** Math.floor(Math.log10(rawStep));
  const step = [1, 2, 2.5, 5, 10].map(n => n * magnitude).find(n => n >= rawStep);
  const hi = Math.ceil(extent / step) * step, lo = -hi, range = hi - lo;
  const pct = v => ((v - lo) / range * 100).toFixed(2);
  const ticks = Array.from({length: Math.round(range / step) + 1}, (_, i) => lo + i * step);
  const digits = Math.min(8, Math.max(0, -Math.floor(Math.log10(step / YI)) + 1));
  const axis = `<div class="wf-axis"><span>项目</span><div class="wf-axis-track">${ticks.map(v => `<span style="left:${pct(v)}%">${Number((v / YI).toFixed(digits))}</span>`).join("")}</div><span>本步金额 / 亿</span></div>`;
  const grid = ticks.map(v => `<span class="wf-grid-line${v === 0 ? " zero" : ""}" style="left:${pct(v)}%"></span>`).join("");
  return `<p class="wf-guide">读法：每根箭头都从零基准线出发。黑色总额向右（负值则向左）；红色 → 增加，绿色 ← 减少。横轴统一为亿元，箭头长度表示本步金额；累计变化另列在下方文字，不再用条的位置表示。</p><div class="wf" style="--zero:${pct(0)}%">${axis}${steps.map((s, i) => {
    const [a, z] = spans[i];
    const left = pct(Math.min(0, s.value)), width = (Math.abs(s.value) / range * 100).toFixed(4);
    const tone = s.kind !== "delta" ? "total" : s.value >= 0 ? "plus" : "minus";
    const parts = s.kind === "delta" && s.members.length > 1 ? s.members.filter(m => m[side] !== null) : [];
    const detail = parts.length ? `<small class="wf-members">${parts.map(m => `${esc(m.label)} ${yiText(m[side])}`).join(" · ")}</small>` : "";
    const cumulative = s.kind === "delta" ? `累计 ${fixed(a / YI)} → ${fixed(z / YI)} 亿` : `累计 ${fixed(z / YI)} 亿`;
    const direction = z > a ? "right" : z < a ? "left" : "zero";
    const directionText = direction === "right" ? "→" : direction === "left" ? "←" : "·";
    const arrow = direction === "zero" ? "" : `<span class="wf-arrow ${direction}" style="left:${pct(s.value)}%;--arrow-width:${width}%" aria-hidden="true"></span>`;
    return `<div class="wf-row ${tone}" style="--i:${i}"><div class="wf-label"><strong>${esc(s.label)}</strong>${detail}${pageButton(s.eid, s.page)}</div><div class="wf-plot"><div class="wf-track" role="img" aria-label="${esc(s.label)}：从零起 ${directionText} ${yiText(s.value)} 亿；${esc(cumulative)}">${grid}<i class="wf-shaft ${direction}" style="--l:${left}%;--w:${width}%"></i>${arrow}</div><small class="wf-cumulative"><span class="wf-direction" aria-hidden="true">${directionText}</span> ${cumulative}</small></div><b class="wf-val">${s.kind === "delta" ? signed(s.value / YI) : fixed(s.value / YI)}<small>亿</small></b></div>`;
  }).join("")}</div>`;
}

function financialBridgeTable(bridge) {
  if (bridge?.status !== 'balanced') {
    return `<p class="subtle">${esc(bridge?.reason || '暂无可核对的利润现金调节表。')}</p>`;
  }
  const amount = value => value == null ? '空' : yiText(value);
  const row = item => `<tr><th scope="row">${esc(item.label)}${item.column_by === 'reconciliation' ? '<small class="note-tag">单值行，列归属由勾稽唯一确定</small>' : ''}</th>
    <td class="number">${amount(item.current)}</td><td class="number">${amount(item.previous)}</td><td>${pageButton(item.evidence_id, item.page)}</td></tr>`;
  return `<div class="table-scroll"><table aria-label="利润现金调节表"><thead><tr><th>项目</th><th>本期（亿元）</th><th>上期（亿元）</th><th>来源</th></tr></thead>
    <tbody>${bridge.rows.map(row).join('')}</tbody><tfoot>${row({...bridge.total, label: '经营活动现金流量净额'})}</tfoot></table></div>`;
}

function bridgePanel() {
  const b = state.report.bridge;
  if (!b) return `<div class="empty"><p>这份报告还没有生成利润→现金对账单。</p><button class="btn btn-orange" data-action="automatic">重新自动分析 ${icon("arrow")}</button></div>`;
  if (b.status !== "balanced") return `<div class="lens-empty"><span class="ledger-kicker">PROFIT → CASH / 未生成</span><h3>补充资料没有通过勾稽，火眼停止解读。</h3><p>${esc(b.reason)}</p><p class="subtle">只有“净利润 + 各调节项 = 经营现金流净额”两期都成立时才展示对账单，避免漏行或错列造成错误解读。</p></div>`;
  const side = state.bridgeSide || "current";
  const ratio = cashPerProfit(b), prevRatio = cashPerProfit(b, "previous");
  return `<div class="lens-wrap">
    <section class="bridge-hero"><div><span class="cockpit-kicker">利润 → 现金对账</span><h2>利润去哪了？逐项追到现金。</h2><p>来自现金流量表补充资料“将净利润调节为经营活动现金流量”，第 ${esc(b.page)} 页起。两期勾稽残差 ${esc(b.residual.current)} / ${esc(b.residual.previous)} 元。</p><div class="bridge-checks">${b.checks.map(c => `<span class="${c.ok ? "ok" : "bad"}">${c.ok ? "✓" : "✗"} ${esc(c.label)}</span>`).join("")}</div></div>
      <div class="bridge-ratio"><small>每 1 元净利润带来</small><strong>${ratio === null ? "—" : fixed(ratio)}</strong><span>元经营现金</span>${prevRatio !== null ? `<em>上期 ${fixed(prevRatio)} 元</em>` : ""}</div></section>
    <div class="bridge-insights">${b.insights.map((x, i) => `<article class="insight ${esc(x.tone)}" style="--i:${i}"><h3>${esc(x.title)}</h3><p>${esc(x.body)}</p><code>${esc(x.formula)}</code></article>`).join("")}</div>
    <section class="bridge-flow"><div class="lens-head"><div><h3>利润 → 现金 · 零基准对账图</h3><span>红色增加现金，绿色减少现金；点击页码回到原文</span></div><div class="seg" role="group" aria-label="选择期间"><button class="${side === "current" ? "on" : ""}" data-action="bridge-side" data-id="current">本期</button><button class="${side === "previous" ? "on" : ""}" data-action="bridge-side" data-id="previous">上期</button></div></div>${waterfall(b, side)}</section>
    <details class="lens-details"><summary>查看补充资料逐行明细（${b.rows.length} 行）</summary>${financialBridgeTable(b)}</details>
    <p class="lens-note">${esc(b.notice)}</p>
  </div>`;
}

function claimPanel() {
  const c = state.claim;
  const draft = state.claimDraft ?? "";
  const pending = c?.kind === 'filing_question_job' && c.job.status !== 'done';
  const interim = state.report?.interim_view;
  const model = state.report?.question_model_configured;
  const route = model ? '华为云 AgentArts' : '华为云 AgentArts 尚未配置';
  const help = model
    ? '输入观点后将调用 AgentArts：核对财报事实、分析经营原因与替代假设，列出反证、文章方法和下期改判条件。' + (interim
      ? `未注明时，${interim.half_year ? "半年报按半年累计" : "季报按单季"}，默认对比上年同期。`
      : '同时检索巨潮资讯近 90 天公司公告。')
    : '本机尚未配置 AgentArts IAM 凭据，无法生成 AI 验真结论。请先配置运行时，之后在此输入观点并调用模型。';
  const actions = model
    ? `<button class="btn btn-orange" type="submit" name="mode" value="model" ${pending ? 'disabled' : ''}>${icon("eye")}${pending ? 'AgentArts 后台分析中' : '调用 AgentArts 验真'}</button>`
    : '<button class="btn btn-orange" type="button" disabled aria-disabled="true">AgentArts 未配置，暂不可调用</button>';
  return `<div class="lens-wrap">
    <section class="claim-hero"><div><span class="ledger-kicker">观点验真 · ${route}</span><h2>输入你的观点</h2><p>${help}</p></div>
      <form class="claim-form" data-form="claim"><textarea name="text" maxlength="500" rows="3" placeholder="例：毛利率下降是哪个产品拖累的？" aria-label="输入你的观点或问题" ${model && !pending ? '' : 'disabled'}>${esc(draft)}</textarea><div class="claim-form-foot"><div class="claim-examples">${claimExamples().map((t, i) => `<button type="button" class="chip" title="${esc(t)}" data-action="claim-example" data-id="${i}" ${model && !pending ? '' : 'disabled'}>${esc(t.length > 16 ? t.slice(0, 16) + "…" : t)}</button>`).join("")}</div><div class="market-actions">${actions}</div></div></form></section>
    <div data-claim-output aria-live="polite">${c ? claimResult(c) : ''}</div>
  </div>`;
}

function filingResearch(research) {
  if (!research) return '';
  const {methods = [], public: coverage = {}, checks = []} = research;
  const announcements = coverage.sources || [];
  const status = {checked: '已检索', partial: '仅检索部分公告', unavailable: '联网失败，本次仅用本地材料', not_available: '缺少可核对的公司或 PDF，未联网检索'};
  const inspected = announcements.filter(item => item.page).length;
  return `<aside class="filing-research"><div><b>文章方法库</b> ${methods.length ? `检索到：${methods.map(esc).join('、')}` : '未匹配到可用方法卡'}</div>
    <div><b>巨潮资讯</b> ${esc(status[coverage.status] || '未检索')}${coverage.since ? ` · ${esc(coverage.since)} 至 ${esc(coverage.as_of)}` : ''}
    ${['checked','partial'].includes(coverage.status) ? ` · 筛出 ${announcements.length} 份公告，提取 ${inspected} 份正文片段` : ''}</div>
    ${announcements.length ? `<details><summary>查看公开披露（标题不作为归因依据）</summary>${announcements.map(item => `<p>${esc(item.date)} · ${esc(item.title)} · ${item.page ? `摘录第 ${esc(item.page)} 页` : '仅标题'} ${marketLink(item.url)}</p>`).join('')}</details>` : ''}</aside>
    ${checks.length ? `<section class="filing-checks"><h4>财报复算与判断边界 · 本地核对</h4>${checks.map(item => `<div><b>${esc(item.title)} · ${esc(item.scope)}</b><p>${esc(item.text)}</p>${item.limit ? `<p class="subtle">${esc(item.limit)}</p>` : ''}${periodSources(item.sources, '复算依据')}</div>`).join('')}</section>` : ''}`;
}

function filingParagraph(finding) {
  const source = finding.source;
  const announcement = source.kind === 'announcement';
  const label = announcement ? `巨潮资讯 · ${esc(source.date)} · ${esc(source.title)} · 第 ${esc(source.page)} 页` : source.kind === 'check' ? `程序复算 · ${esc(source.scope)}` : `财报原文${source.page ? ` · 第 ${esc(source.page)} 页` : ''}`;
  return `<article>${finding.section ? `<h4>${esc(finding.section)}</h4>` : ''}<p>${esc(finding.answer)}</p>
    <details><summary>${label}</summary><blockquote>${esc(source.quote)}</blockquote>${announcement ? marketLink(source.url) : periodSources(source.sources || [source], source.kind === 'check' ? '复算依据' : '查看原文')}</details></article>`;
}

function filingQuestionResult(result) {
  const notes = {model_failed: 'AgentArts 调用失败，本次未生成回答。', not_configured: 'AgentArts 未配置，本次没有发出模型请求。', busy: 'AgentArts 请求达到并发或频率限制，本次没有发出模型请求。'};
  const callState = result.model_invoked === true ? '已发起调用' : '未发起调用';
  if (notes[result.status]) return `<section class="claim-result filing-answer" role="alert"><header><strong class="filing-byline">观点验真 · 华为云 AgentArts · ${callState}</strong></header><p>${notes[result.status]}</p>${result.failure_reason ? `<p class="subtle">原因：${esc(result.failure_reason)}</p>` : ''}</section>`;
  const analysis = (result.findings || []).filter(f => f.answer && f.source);
  const answered = result.status === 'answered' && analysis.length;
  const label = answered ? '回答由华为云 AgentArts 生成'
    : result.model_invoked ? '已通过华为云 AgentArts 调用 · 未生成可核验回答' : 'AgentArts 通道 · 未调用模型';
  const reason = result.reason === 'no_filing_evidence' ? '本地检索没有找到足以支持回答的财报原文，因此没有调用模型。'
    : result.reason === 'no_validated_answer' ? '模型已返回内容，但没有段落通过证据校验（财报引文与数字），火眼没有把未经核验的内容显示为答案。' : '';
  const receipt = /^[a-f0-9]{16}$/.test(result.question_id || '') ? ` · 核对编号 ${esc(result.question_id)}` : '';
  return `<section class="claim-result filing-answer"><header><strong class="filing-byline">${label}</strong>${answered && result.model ? ` · ${esc(result.model)}` : ''}${receipt}<h3>${esc(result.question)}</h3></header>
    ${answered ? analysis.map(filingParagraph).join('') : `<p>${reason || '本次未生成有原文支持的模型分析。'}</p>`}
    ${result.conclusion ? `<article><h4>可核实的事实</h4><p class="filing-answer-conclusion">${esc(result.conclusion)}</p>${periodSources(result.sources, '复算依据')}</article>` : ''}
    ${filingResearch(result.research)}</section>`;
}

const activeFilingQuestions = new WeakSet();
function confirmFilingQuestion(report) {
  const target = '华为云 AgentArts 及其配置的模型';
  return confirm(`将按证券代码在巨潮资讯检索近 90 天同公司公告，不向搜索站点发送你的问题。将问题、相关指标、财报与公告摘录、匹配的文章方法摘要发送给${target}，可能产生 API 费用。不发送整份文件。是否继续？`);
}

async function submitFilingQuestion(form, text, model) {
  const report = state.report;
  const output = form.closest('.lens-wrap')?.querySelector('[data-claim-output]');
  if (!report || !output || form.getAttribute('aria-busy') === 'true' || activeFilingQuestions.has(report)) return;
  if (model && report.question_model_configured === false) {
    state.claim = {kind: 'filing_question', result: {status: 'not_configured'}};
    output.innerHTML = claimResult(state.claim);
    return;
  }
  if (model && !confirmFilingQuestion(report)) return;
  const buttons = form.querySelectorAll('[type="submit"]');
  const active = () => state.view === 'workspace' && state.report === report && form.isConnected && output.isConnected;
  activeFilingQuestions.add(report);
  form.setAttribute('aria-busy', 'true');
  buttons.forEach(button => { button.disabled = true; });
  output.innerHTML = `<p class="filing-answer-loading" role="status">${model ? '已提交后台验真。你可以切换到其他页面，回来后会继续显示结果…' : '正在对照财报数据…'}</p>`;
  try {
    const result = await api(`/api/reports/${encodeURIComponent(report.id)}/${model ? 'question' : 'claim'}`, {
      method: 'POST', body: JSON.stringify(model ? {text, consent: true, research: true} : {text, rules_only: true}),
      ...(model ? {headers: {'X-Huoyan-Background': 'true'}} : {}),
    });
    if (state.report !== report) return;
    if (model) {
      if (!result.id || !['queued', 'running', 'done'].includes(result.status)) {
        state.claim = {kind: 'filing_question', result};
        if (active()) output.innerHTML = claimResult(state.claim);
        return;
      }
      state.claim = {kind: 'filing_question_job', job: result};
      if (active()) output.innerHTML = claimResult(state.claim);
      if (result.status !== 'done') void pollFilingQuestion(report.id, result.id);
      return;
    }
    state.claim = model ? {kind: 'filing_question', result} : result;
    if (active()) output.innerHTML = claimResult(state.claim);
  } catch (error) {
    if (model && state.report === report) state.claim = {kind: 'filing_question', result: {status: 'model_failed', provider: 'agentarts', model_invoked: Boolean(error.model_invoked), failure_reason: error.message || 'AgentArts 调用失败'}};
    if (!active()) return;
    output.innerHTML = model ? claimResult(state.claim) : '<p class="filing-answer-loading" role="alert">观点核对暂不可用，请稍后重试。</p>';
  } finally {
    form.removeAttribute('aria-busy');
    buttons.forEach(button => { button.disabled = false; });
    activeFilingQuestions.delete(report);
  }
  if (active()) output.querySelector('.claim-result')?.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest'});
}

function claimResult(c) {
  if (c.kind === 'filing_question_job') return `<section class="claim-result filing-answer"><header><strong class="filing-byline">观点验真 · 华为云 AgentArts · 后台处理中</strong><h3>${esc(c.job.question)}</h3></header><p class="filing-answer-loading" role="status">已转到火眼后台分析。切换页面不会中断，回来后自动显示回答。</p></section>`;
  if (c.kind === 'filing_question') return filingQuestionResult(c.result);
  if (c.kind === "answer") return `<div class="claim-result claim-answer"><div class="claim-question-note">你输入的是一个问题，而不是待核对的财务陈述。火眼已切换为经营分析，不会要求你补财务关键词。</div>${askResult(c.answer)}</div>`;
  const labels = c.period ? {...VERDICT, consistent: "与财报一致", contradicted: "与财报不符", answered: "财报数据"} : VERDICT;
  const atom = a => `<article class="atom ${esc(a.verdict)}"><span class="verdict">${labels[a.verdict]}</span><blockquote>“${esc(a.clause)}”</blockquote><p>${esc(a.detail)}</p><div class="atom-src">${c.period ? periodSources(a.sources, "核对依据") : a.sources.map(s => pageButton(s.evidence_id, s.page, s.label)).join("")}</div></article>`;
  const ev = (list, kind) => list.length ? `<ul class="ev ${kind}">${list.map(e => `<li>${esc(e.text)}${e.evidence_id ? pageButton(e.evidence_id, e.page) : ""}</li>`).join("")}</ul>` : "";
  const leap = l => `<article class="leap"><div class="leap-top"><span>推理跳跃</span><b>“${esc(l.trigger)}”</b></div><h4>${esc(l.title)}</h4><p>${esc(l.why)}</p>${l.support.length ? `<h5>年报中支持的迹象</h5>${ev(l.support, "sup")}` : ""}${l.counter.length ? `<h5>年报中的反向证据</h5>${ev(l.counter, "con")}` : ""}${l.needs.length ? `<h5>要下这个结论，还缺</h5><ul class="ev need">${l.needs.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}</article>`;
  const bar = c.explanations.length ? `<section class="explain"><div class="lens-head"><div><h3>透过现象看结构：利润率变化拆解</h3><span>正值推高利润率，负值压低；“其余因素”为倒挤，口径混合</span></div></div>${c.explanations.map(e => { const v = Number(e.value); return `<div class="ex-row"><span>${esc(e.label)}</span><div class="ex-track"><i class="${v >= 0 ? "plus" : "minus"}" style="--w:${Math.min(50, Math.abs(v) * 2.5).toFixed(1)}%"></i></div><b class="${v >= 0 ? "up" : "down"}">${signed(v)}${esc(e.unit)}</b><small>${esc(e.note)}</small></div>`; }).join("")}</section>` : "";
  return `<section class="claim-result view-enter" aria-live="polite"><div class="claim-headline"><div class="claim-score">${["consistent", "partial", "contradicted", "unverifiable"].filter(k => !c.period || c.counts[k]).map(k => `<span class="${k}"><b>${c.counts[k]}</b>${labels[k]}</span>`).join("")}${!c.period || c.leaps.length ? `<span class="leaps"><b>${c.leaps.length}</b>推理跳跃</span>` : ""}</div><p>${esc(c.headline)}</p></div>
    ${c.atoms.length ? `<div class="lens-head"><div><h3>事实部分</h3><span>${c.conclusion ? `推论起点：“${esc(c.conclusion.slice(0, 24))}${c.conclusion.length > 24 ? "…" : ""}”` : "未识别到“说明 / 所以 / 意味着”等推论词"}</span></div></div><div class="atoms">${c.atoms.map(atom).join("")}</div>` : ""}
    ${c.leaps.length ? `<div class="lens-head"><div><h3>推论部分</h3><span>不判断对错，只列出缺口与证据</span></div></div><div class="leaps-grid">${c.leaps.map(leap).join("")}</div>` : ""}
    ${bar}
    ${c.signals.length ? `<div class="claim-signals">${c.signals.map(s => `<button class="signal ${esc(s.status)}" data-action="jump-signal" data-id="${esc(s.id)}" aria-haspopup="dialog"><i></i><strong>${esc(s.title)}</strong><small>${SIGNAL_SHORT[s.status] || ""} · 查看诊断依据</small></button>`).join("")}</div>` : ""}
    <p class="lens-note">${esc(c.notice)}</p></section>`;
}

function sparkline(points) {
  const vals = points.map(p => p.value === null || p.value === undefined ? null : Number(p.value));
  const known = vals.filter(v => v !== null);
  if (known.length < 2) return '<span class="subtle">数据不足</span>';
  const lo = Math.min(...known), hi = Math.max(...known), span = hi - lo || 1;
  const xy = vals.map((v, i) => v === null ? null : [12 + i * (276 / Math.max(1, vals.length - 1)), 44 - (v - lo) / span * 32]);
  const path = xy.filter(Boolean).map((p, i) => `${i ? "L" : "M"}${p[0]} ${p[1].toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 300 56" aria-hidden="true"><path d="${path}"/>${xy.map((p, i) => p ? `<circle cx="${p[0]}" cy="${p[1].toFixed(1)}" r="${i === xy.length - 1 ? 4 : 3}"/>` : "").join("")}</svg>`;
}

function changesPanel() {
  const c = state.changes;
  if (!c) return `<div class="empty"><span class="loading-message"><span class="spinner"></span>正在比对资料库中的上年报告…</span></div>`;
  if (c.status !== "ready") return `<div class="lens-empty"><span class="ledger-kicker">暂无可比报告</span><h3>上传同一家公司的上一年年报，变化账本会自动出现。</h3><p>${esc(c.reason)}</p><p class="subtle">变化账本只用资料库里已保存的报告：信号是新出现还是已消退、增速是加快还是放缓、比较期数字是否与上年原披露一致。</p></div>`;
  const dir = { accelerating: ["加快", "up"], decelerating: ["放缓", "down"], flat: ["持平", ""] };
  return `<div class="lens-wrap">
    <section class="changes-hero"><div><span class="cockpit-kicker">变化账本 · ${esc(c.code)}</span><h2>${esc(c.prior_year)} → ${esc(c.year)}：哪些问题变了？</h2><p>与资料库中的《${esc(c.prior.name)}》${esc(c.prior_year)} 年报自动配对。</p></div><div class="restate ${c.restated_count ? "warn" : "ok"}"><strong>${c.restated_count ? c.restated_count : "✓"}</strong><span>${c.restated_count ? "项比较期数字与上年原披露不一致" : `${c.restatements.length} 项比较期数字与上年原披露一致`}</span></div></section>
    <section><div class="lens-head"><div><h3>增速在加快还是放缓？</h3><span>年度数据只有两个增速点，只能说明方向，不能判断周期位置</span></div></div><div class="trend-grid">${c.trend.map(t => `<article class="trend ${t.direction ? dir[t.direction][1] : ""}"><span>${esc(t.label)}</span><div class="trend-nums"><div><small>${esc(c.prior_year)} 同比</small><b>${t.prior_growth === null ? "—" : `${esc(t.prior_growth)}%`}</b></div><i>→</i><div><small>${esc(c.year)} 同比</small><b>${t.growth === null ? "—" : `${esc(t.growth)}%`}</b></div></div><p>${t.direction ? `增速${dir[t.direction][0]} ${esc(signed(Math.abs(Number(t.change_pp))).slice(1))} 个百分点` : "缺少可比数据"}</p></article>`).join("")}</div></section>
    <section><div class="lens-head"><div><h3>六个信号的跨年变化</h3><span>点击查看本年诊断依据</span></div></div><div class="moves">${c.signals.map(s => `<button class="move ${MOVE_TONE[s.move]}" data-action="jump-signal" data-id="${esc(s.id)}" aria-haspopup="dialog"><strong>${esc(s.title)}</strong><span>${SIGNAL_SHORT[s.before] || "—"} → ${SIGNAL_SHORT[s.after] || "—"}</span><em>${esc(s.move_label)}</em></button>`).join("")}</div></section>
    <section><div class="lens-head"><div><h3>三年比率轨迹</h3><span>${esc(c.year - 2)} 与 ${esc(c.year - 1)} 年数值分别来自两份年报的比较期</span></div></div><div class="spark-grid">${c.series.map(s => `<article><span>${esc(s.label)}</span>${sparkline(s.points)}<div class="spark-axis">${s.points.map(p => `<small>${esc(p.year)}<b>${p.value === null || p.value === undefined ? "—" : `${esc(p.value)}%`}</b></small>`).join("")}</div></article>`).join("")}${c.cash_conversion.prior && c.cash_conversion.current ? `<article class="cash-turn"><span>每 1 元净利润带来的经营现金</span><div class="cash-turn-nums"><b>${fixed(Number(c.cash_conversion.prior) / 100)}</b><i>→</i><b>${fixed(Number(c.cash_conversion.current) / 100)}</b></div><small>${esc(c.prior_year)} → ${esc(c.year)} · 来自两年的补充资料</small></article>` : ""}</div></section>
    <details class="lens-details" ${c.restated_count ? "open" : ""}><summary>比较期数字 vs 上年原披露（${c.restatements.length} 项）</summary><div class="table-scroll"><table><thead><tr><th>指标</th><th>上年报告原披露</th><th>本年报告比较期</th><th>差异</th></tr></thead><tbody>${c.restatements.map(r => `<tr class="${r.same ? "" : "diff"}"><td>${esc(r.label)}</td><td class="number">${yiText(r.reported)} 亿<small>上年报告 第 ${esc(r.reported_page)} 页</small></td><td class="number">${yiText(r.comparative)} 亿 ${pageButton(r.comparative_evidence_id, r.comparative_page)}</td><td>${r.same ? '<span class="same">一致</span>' : `<span class="changed">${esc(r.diff)} 元</span>`}</td></tr>`).join("")}</tbody></table></div></details>
    <p class="lens-note">${esc(c.notice)}</p>
  </div>`;
}
