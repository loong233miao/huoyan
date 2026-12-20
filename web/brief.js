"use strict";

// v0.5 "brief desk": one-page conclusion with provenance tags, 问火眼 (loose questions → confirmed reading → sourced answer),
// and management-explanation checks with a follow-up question list. All values come from the API.
const PROV = { "原文": "src", "计算": "calc", "规则": "rule", "缺失": "miss", "研判": "judge" };
const EXPLAIN_VERDICT = { consistent: "与数据吻合", partial: "只解释了一部分", contradicted: "与数据方向相反", unverifiable: "无法核对" };
const ASK_EXAMPLES = ["赚得不少，钱怎么没到账？", "东西是不是卖不出去了", "管理层怎么解释的", "和去年比是不是变差了", "现在能买吗"];

const provTag = tag => `<span class="prov ${PROV[tag] || "rule"}">${esc(tag)}</span>`;
const srcLink = (eid, page) => eid ? `<button class="page-link" data-action="evidence" data-id="${esc(eid)}">p.${esc(page)}</button>` : "";
const provLine = l => `<li>${provTag(l.tag)}<span>${esc(l.text)}</span>${srcLink(l.evidence_id, l.page)}</li>`;

function modeBadge() {
  if (state.status?.ask === "agentarts") return state.status.agentarts_configured === false
    ? `<span class="mode-badge">${agentArtsPreviewUrl() ? "本地预览 · AgentArts 未联机" : "AgentArts · 未配置"}</span>`
    : `<span class="mode-badge model">问答由 AgentArts 处理</span>`;
  return state.status?.ask === "model"
    ? `<span class="mode-badge model">模型理解 · 数字防火墙</span>`
    : `<span class="mode-badge">规则模式 · 未接入大模型</span>`;
}

function agentArtsPreviewUrl() {
  if (typeof location === "undefined" || !["127.0.0.1", "localhost"].includes(location.hostname)
    || !["8767", "8769"].includes(location.port)) return "";
  const reportPath = state.report?.id ? `/reports/${encodeURIComponent(state.report.id)}` : "/status";
  return `http://127.0.0.1:8768${reportPath}`;
}

function agentArtsPreviewHint() {
  const url = agentArtsPreviewUrl();
  return url
    ? `<p class="ask-hint">当前是本地预览。启动联机服务后，<a href="${esc(url)}">到 AgentArts 联机版打开此报告</a>。</p>`
    : `<p class="ask-hint">此服务尚未配置 AgentArts，配置完成后即可提问。</p>`;
}

function briefDesk() {
  const n = state.report?.narrative;
  if (!n) return "";
  const b = n.brief;
  return `<section class="brief-desk view-enter" id="brief-desk">
    <article class="memo">
      <header><span class="memo-kicker">关键事实</span><span class="memo-legend">${["原文", "计算", "规则", "缺失"].map(provTag).join("")}</span></header>
      <h2>${esc(b.headline)}</h2>
      <ol class="memo-lines">${b.sentences.map(provLine).join("")}</ol>
      <p class="memo-note">${esc(b.notice)}</p>
    </article>
    <aside class="ask-box">
      <header><span class="memo-kicker">问火眼</span>${modeBadge()}</header>
      ${state.status?.ask === "agentarts" && state.status.agentarts_configured === false ? agentArtsPreviewHint() : `<h3>说不清楚也没关系，<br>先说出你的疑问。</h3>
      <form class="ask-form" data-form="ask"><input name="q" maxlength="300" autocomplete="off" placeholder="例：利润挺高，钱怎么没到账？" aria-label="向火眼提问" value="${esc(state.askDraft || "")}"><button class="btn btn-orange" type="submit">${icon("arrow")}<span>提问</span></button></form>
      <div class="ask-examples">${ASK_EXAMPLES.map((t, i) => `<button type="button" class="chip" data-action="ask-example" data-id="${i}">${esc(t)}</button>`).join("")}</div>
      <p class="ask-hint">${state.status?.ask === "agentarts" ? "火眼会检索这份财报，用已复算的指标和原文回答，并标明依据的页码。" : `火眼先复述它理解的问题，用年报里已复算的数字作答，并在最后直接给出研判。${state.status?.ask === "model" ? "已启用模型辅助；提问时调用模型理解问题并组织回答。" : "当前使用本地规则问答，不调用模型。"}`}</p>`}
    </aside>
    ${state.ask ? askResult(state.ask) : ""}
  </section>`;
}

function askResult(a) {
  if (a.model_failed || a.mode === "unavailable" || a.status === 'model_failed') {
    const route = a.provider === 'agentarts' ? '华为云 AgentArts' : a.provider === 'direct' ? '模型直连 · 未经过 AgentArts' : '模型调用';
    const stateText = a.model_invoked === true ? '已发起调用' : a.model_invoked === false ? '未发起调用' : '调用状态未知';
    return `<section class="ask-answer model-error" role="alert"><div class="ask-q"><span>你问</span><q>${esc(a.question)}</q></div><strong>${route} · ${stateText}</strong><p>本次未生成回答，也没有用规则猜测替代。</p>${a.failure_reason ? `<small>原因：${esc(a.failure_reason)}</small>` : '<small>请稍后重新提交问题。</small>'}<small>报告中已有的本地复算结果不受影响。</small></section>`;
  }
  if (a.status) return `<div class="ask-answer" aria-live="polite">${filingQuestionResult(a)}</div>`;
  const alt = a.alternatives?.length ? `<div class="ask-alt"><span>不是这个意思？</span>${a.alternatives.map(x => `<button type="button" class="chip" data-action="ask-intent" data-id="${esc(x.intent)}">${esc(x.label)}</button>`).join("")}</div>` : "";
  const summary = a.summary ? `<div class="ask-summary"><p>${esc(a.summary)}</p>${a.firewall_dropped ? `<small>数字防火墙：已删除 ${a.firewall_dropped} 句含未经程序计算数字的模型输出。</small>` : ""}</div>` : "";
  let body = "";
  if (a.route === "claim" && a.claim) body = claimResult(a.claim);
  else if (a.route === "search") body = a.hits.length ? `<ul class="ask-hits">${a.hits.map(h => `<li>${srcLink(h.evidence_id, h.page)}<span>${highlight(h.snippet, h.term)}</span></li>`).join("")}</ul>` : "";
  else body = `<div class="ask-blocks">${a.blocks.map(b => `<section><h4>${esc(b.title)}</h4><ul class="memo-lines">${b.lines.map(provLine).join("")}</ul></section>`).join("")}</div>`;
  return `<section class="ask-answer view-enter"><div class="ask-q"><span>你问</span><q>${esc(a.question)}</q></div><p class="ask-understood">${esc(a.understood)}</p>${alt}${summary}${body}<p class="lens-note">${esc(a.mode_note)} ${esc(a.notice)}</p></section>`;
}

function questionsText() {
  const n = state.report?.narrative;
  return (n?.questions || []).map((q, i) => `${i + 1}. ${q.question}\n   依据：${q.basis}${q.page ? `（第 ${q.page} 页）` : ""}`).join("\n");
}

function explainPanel() {
  const n = state.report?.narrative;
  if (!n) return `<div class="empty"><p>这份报告还没有经营诊断。</p></div>`;
  const topicFor = { receivables: "receivables", inventory: "inventory", gross_margin: "margin", research: "margin", selling: "margin", administrative: "margin", revenue: "growth", cashflow: "cash" };
  const judged = e => {
    const t = typeof analystTopic === "function" ? analystTopic(topicFor[e.id]) : null;
    return t && t.tone !== "insufficient" ? `<p class="explain-judge"><span>火眼研判</span>${esc(t.verdict)}</p>` : "";
  };
  const card = e => `<article class="explain-card ${esc(e.verdict)}"><header><strong>${esc(e.label)}</strong><span class="verdict">${EXPLAIN_VERDICT[e.verdict]}</span></header><blockquote>“主要系${esc(e.reason)}”${srcLink(e.evidence_id, e.page)}</blockquote><p>${esc(e.detail)}</p>${judged(e)}</article>`;
  return `<div class="lens-wrap">
    <section class="explain-hero"><div><span class="ledger-kicker">管理层解释核对</span><h2>年报说的“主要原因”，数字认不认？</h2><p>自动找出年报里“××变动主要系……”的原话，用两期数据检查方向和幅度：方向相反会标红；“随收入增长”却跑赢收入很多，标为只解释了一部分。</p></div>
      <div class="explain-count">${["consistent", "partial", "contradicted"].map(k => `<span class="${k}"><b>${n.explanations.filter(e => e.verdict === k).length}</b>${EXPLAIN_VERDICT[k]}</span>`).join("")}</div></section>
    ${n.explanations.length ? `<div class="explain-grid">${n.explanations.map(card).join("")}</div>` : `<div class="lens-empty"><h3>没有找到“主要系……”形式的变动解释。</h3><p>火眼不会替管理层补写原因。可以用全文检索查看相关章节。</p></div>`}
    <p class="lens-note">${esc(n.notice)}</p>
  </div>`;
}
