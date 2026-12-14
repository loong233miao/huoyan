"use strict";

// Analyst desk: financial facts, contextual judgments and optional corroboration.
const TONE = { watch: "需要关注", positive: "表现积极", neutral: "基本平稳", insufficient: "数据不足" };
const ANALYST_ORDER = ["growth", "cash", "receivables", "inventory", "margin", "nonrecurring"];

// Use a complete sentence, never a character cutoff that could split a number or qualifier.
function readingPreview(value) {
  const text = String(value || "").trim();
  return text.match(/^[\s\S]*?[。！？](?:[”’」』])?/)?.[0] || text;
}

function analystTopic(id) {
  return (state.report?.analysis?.topics || []).find(t => t.id === id) || null;
}

function analystEvidence(t) {
  if (!t.evidence?.length) return "";
  const line = l => `<li>${provTag(l.tag)}<span>${esc(l.text)}</span>${srcLink(l.evidence_id, l.page)}</li>`;
  return `<details class="an-basis"><summary>判断依据 · ${t.evidence.length} 条</summary><ul>${t.evidence.map(line).join("")}</ul>${t.limits ? `<p class="an-limit">边界：${esc(t.limits)}</p>` : ""}</details>`;
}

function analystAction(a) {
  const job = state.analystJob?.status;
  if (job === "running") return `<div class="an-running" role="status"><span class="spinner"></span>正在研读财报与相关公开披露…</div>`;
  if (job === "failed" || a.model_failed) return `<div class="model-error" role="alert"><strong>调用模型功能暂时失效</strong><p>本次未生成 AI 研判。规则复算和已保存的研判并非本次模型输出。</p><button class="btn" data-action="run-analyst">重新调用</button></div>`;
  if (!state.status?.model_configured) return `<span class="an-engine-note">本地分析引擎 · 不调用模型</span>`;
  if (a.can_refresh) {
    const label = state.status?.agentarts_configured && a.provider !== "agentarts" ? "用 AgentArts 重新研判" : "更新 AI 研判";
    return `<button class="btn an-cta" data-action="run-analyst">${label}</button>`;
  }
  if (a.mode === "model") return `<span class="an-engine-note done">${icon("check")}AI 研判已保存 · 打开即可查看</span>`;
  return `<button class="btn an-cta" data-action="run-analyst">${icon("eye")}调用 AI 深度研判<small>判断、依据与应对条件</small></button>`;
}

function investmentJudgments(result) {
  if (!result) return "";
  const judgments = result.judgments || [];
  const m = result.market_context;
  const coverage = {checked: "已查近 90 天官方公告标题", partial: "仅覆盖近期部分公告标题", unavailable: "近期公告暂未取得", not_available: "无可用的官方公告查询上下文"};
  const later = result.filing_verification;
  const used = new Set(judgments.flatMap(item => item.later_keys || []));
  const selected = later?.facts?.filter(fact => used.has(fact.key)) || [];
  const provider = {agentarts: "AgentArts", direct: "直连模型"}[result.provider];
  const source = [provider, result.model].filter(Boolean).map(esc).join(" · ");
  return `<section class="an-investment" aria-label="投资研究视角"><header><h3>投资研究视角</h3>${source ? `<small>${source}</small>` : ""}</header>
    ${judgments.length ? `<div class="an-investment-grid">${judgments.map(item => `<article class="period-driver"><small>${item.basis === "experience" ? "经验推断" : "基于公司材料的判断"}</small><h4>${esc(item.conclusion)}</h4><p>${esc(item.reason)}</p><p><b>判断建议：</b>${esc(item.suggestion)}</p>${(item.sources || []).map(source => typeof marketLink === "function" ? marketLink(source.url, `${esc(source.date)} · ${esc(source.title)}`) : "").join("")}</article>`).join("")}</div>` : `<p class="subtle">本次未生成有依据的综合判断，财报可核实的结果仍可单独查看。</p>`}
    ${m?.as_of ? `<p class="an-investment-note">${esc(coverage[m.status] || "近期来源有限")} · 查询截至 ${esc(m.as_of)}；不代表实时行情，也不以标题判断公告细节。</p>` : ""}
    ${selected.length && typeof filingVerification === "function" ? filingVerification({...later, facts: selected, continuity: (later.continuity || []).filter(item => selected.some(fact => fact.label === item.label))}) : ""}
  </section>`;
}

function semanticReading(a) {
  const s = a.semantic;
  if (!s) return `<div class="an-reading-intro"><strong>让判断多一层原文依据</strong><p>启用 AI 深度研判后，自动检索增长原因、产品结构、客户集中度与风险披露，将公司原话与系统解读放在一起。</p></div>`;
  const labels = {support: "补充依据", counter: "限制或反向线索", context: "解释背景"};
  return `<section class="an-reading" id="report-reading"><header><div><span class="an-kicker">正文与附注研读</span><h3>公司怎么说，这对判断意味着什么</h3><p class="an-reading-guide">先读导读摘要，完整解释与限制保留在展开内容中。</p></div><small>检索 ${esc(s.pages_scanned)} 页/段 · 研读 ${esc(s.candidate_count)} 个候选片段</small></header>
    <div class="an-reading-grid">${(s.disclosures || []).map(d => `<article class="an-disclosure relation-${esc(d.relation)}"><header><strong>${esc(d.title)}</strong><span>${esc(labels[d.relation] || labels.context)}</span></header><p class="an-reading-verdict">${esc(readingPreview(d.reading))}</p><details class="an-disclosure-detail"><summary>完整解读与公司原话</summary><div class="an-disclosure-body"><span class="an-detail-label">系统解读</span><p>${esc(d.reading)}</p><span class="an-detail-label">公司原话</span><blockquote>${esc(d.quote)}</blockquote><small>公司披露 · 摘录位置已校验，解释未经独立证实</small></div></details><div class="an-reading-source">${srcLink(d.evidence_id, d.page)}</div></article>`).join("")}</div><p class="an-note">${esc(s.note)}</p></section>`;
}

function analystDesk() {
  const a = state.report?.analysis;
  if (!a) return "";
  const topics = ANALYST_ORDER.map(id => a.topics.find(t => t.id === id)).filter(Boolean);
  const tally = ["watch", "positive", "neutral", "insufficient"].filter(k => a.counts?.[k]).map(k => `<span class="tone-${k}"><i></i>${TONE[k]} ${a.counts[k]}</span>`).join("");
  const model = a.mode === "model";
  const modelNote = String(a.model_note || "").replace("再次打开不重复计费", "再次打开直接读取").replace("失败请求也可能计费", "可稍后重新调用");
  return `<section class="analyst-desk view-enter" id="analyst-desk">
    <header class="an-head">
      <div class="an-title"><span class="an-kicker">研判结论</span>
        <div class="an-pattern"><span class="an-stamp">${esc(a.pattern)}</span><span class="an-engine ${model ? "model" : ""}">${model ? a.provider === "agentarts" ? "AgentArts · AI 研判" : "AI 分析师撰写" : "本地分析引擎"}</span></div>
        <h2>${esc(a.summary)}</h2>
        <div class="an-tally">${tally}</div>
      </div>
      <aside class="an-watch"><span class="an-kicker">综合研判</span>
        <div class="an-action">${analystAction(a)}</div>
      </aside>
    </header>
    ${model ? investmentJudgments(a) : ""}
    ${state.analystJob?.status === 'failed' && typeof filingVerification === "function" ? filingVerification(state.analystJob.filing_verification) : ""}
    <div class="an-section-guide"><span>报告期事实与解读</span><small>展开查看数字依据和判断边界</small></div>
    <div class="an-grid">${topics.map((t, i) => `<article class="an-card tone-${esc(t.tone)}" style="--i:${i}">
      <header><span class="an-no">${String(i + 1).padStart(2, "0")}</span><strong>${esc(t.title)}</strong><span class="an-tone">${TONE[t.tone]}</span></header>
      <h3>${esc(t.verdict)}</h3>
      ${t.analysis.length ? `<p class="an-preview">${esc(readingPreview(t.analysis[0]))}</p>` : ""}
      ${t.analysis.length || t.limits ? `<details class="an-reasoning"><summary><span>展开完整分析</span></summary><div class="an-reasoning-body">${t.analysis.length ? `<div class="an-why"><span class="an-detail-label">为什么这样判断</span>${t.analysis.map(p => `<p>${esc(p)}</p>`).join("")}</div>` : ""}${t.limits ? `<p class="an-limit">判断边界：${esc(t.limits)}</p>` : ""}</div></details>` : ""}
      <footer>${analystEvidence(t)}<span class="an-src ${t.source}">${t.source === "model" ? "AI 解读" : "规则研判"}${t.tone !== "insufficient" ? ` · 置信度 ${esc(t.confidence)}` : ""}</span></footer>
    </article>`).join("")}</div>
    ${semanticReading(a)}
    <details class="an-method"><summary>分析方法与适用边界</summary><p class="an-note">${esc(modelNote)} ${esc(a.notice)}</p></details>
  </section>`;
}

// Compact system reading for a diagnosis card, replacing the old "how to verify" homework list.
function analystNote(id) {
  const t = analystTopic(id);
  if (!t) return "";
  return `<div class="an-inline tone-${esc(t.tone)}"><span class="an-inline-label">系统研判 · ${TONE[t.tone]}</span><p class="an-inline-verdict">${esc(t.verdict)}</p>${t.analysis[0] ? `<p>${esc(t.analysis[0])}</p>` : ""}</div>`;
}
