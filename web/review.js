"use strict";

function reviewPanel(result) {
  const r = result || state.report?.review;
  if (!r) return "";
  if (r.model_failed) return `<section class="review-desk model-error" role="alert"><strong>调用模型功能暂时失效</strong><p>本次未生成 AI 证据筛选结果，未将本地候选片段冒充模型结论。请稍后再试。</p><button class="btn" data-action="model-review">重新调用</button></section>`;
  const modelNote = String(r.model_note || "").replace("失败请求也可能计费", "可稍后重新调用");
  const source = s => s.evidence_id ? `<button class="evidence-tag" data-action="evidence" data-id="${esc(s.evidence_id)}">${icon("file")}第 ${esc(s.page)} ${locationLabel()} · 原文</button>` : "";
  return `<section class="review-desk"><header class="review-header"><div><span class="ledger-kicker">自动核查</span><h3>系统先查，你看依据。</h3><p>已自动检索 ${esc(r.pages_scanned)} 个原文位置，围绕毛利、研发、应收和存货补查披露。</p></div><button class="btn btn-orange" data-action="model-review">${icon("eye")}${r.cached ? "查看 AI 缓存" : "调用 AI 筛选证据"}</button></header>
    <div class="review-mode">${r.mode === "model" ? "AI 已筛选 · 引用存在性已校验，语义和因果未验证" : "本地自动检索 · 不调用模型"}${r.cached ? " · 缓存命中，本次不重复请求" : ""}<p>${esc(modelNote)}</p></div>
    <div class="review-grid">${r.topics.map(t => `<article class="review-topic"><h4>${esc(t.title)}</h4>${t.calculations.length ? `<div class="review-computed"><strong>程序已完成的数值核对</strong>${t.calculations.map(c => `<p>${esc(c.text)} ${source(c)}</p>`).join("")}</div>` : ""}
      ${t.checks.map(c => `<section class="review-check"><h5>${esc(c.label)}</h5><p>${esc(c.result)}</p>${c.selected.length ? c.selected.map(s => `<blockquote>${esc(s.quote)}<footer>${source(s)}</footer></blockquote>`).join("") : ""}
        ${c.sources.length ? `<details><summary>${c.selected.length ? "查看候选片段" : "已找到的原文候选"} · ${c.sources.length} 处</summary>${c.sources.map(s => `<blockquote>${esc(s.quote)}<footer>${source(s)}</footer></blockquote>`).join("")}</details>` : ""}
        <div class="review-gap"><span>尚缺的依据 / 判断边界</span><p>${esc(c.limitation)}</p></div></section>`).join("")}</article>`).join("")}</div><p class="lens-note">${esc(r.notice)} 模型每次未缓存核查最多请求一次，两个服务分别限每小时 6 次；进程重启会清空缓存和计数。</p></section>`;
}
