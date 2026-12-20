"use strict";

// One-page conclusion helpers. Model interaction lives in 观点验真.
const PROV = { "原文": "src", "计算": "calc", "规则": "rule", "缺失": "miss", "研判": "judge" };
const EXPLAIN_VERDICT = { consistent: "与数据吻合", partial: "只解释了一部分", contradicted: "与数据方向相反", unverifiable: "无法核对" };

const provTag = tag => `<span class="prov ${PROV[tag] || "rule"}">${esc(tag)}</span>`;
const srcLink = (eid, page) => eid ? `<button class="page-link" data-action="evidence" data-id="${esc(eid)}">p.${esc(page)}</button>` : "";
const provLine = l => `<li>${provTag(l.tag)}<span>${esc(l.text)}</span>${srcLink(l.evidence_id, l.page)}</li>`;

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
  </section>`;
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
