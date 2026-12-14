"use strict";

// Sticky in-report navigator: one place to jump between sections and to share the verdict.
const TONE_TEXT = { watch: "需要关注", positive: "表现积极", neutral: "基本平稳", insufficient: "数据不足" };

const engineLabel = status => status ? "本地规则引擎 · 已就绪" : "服务状态待确认";

function navTitle(report) {
  const p = report.profile || {};
  const name = p.short_name?.value || report.name || "年报";
  return `${name}${p.year?.value ? ` ${p.year.value} 年报` : ""}`;
}

function readingCount(a) {
  return a?.semantic?.status === "completed" ? (a.semantic.disclosures || []).length : 0;
}

function reportNav() {
  const report = state.report;
  if (!report) return "";
  const a = report.analysis;
  const rerun = rerunAction(report);
  const links = [["report-top", "概览"], ["report-guide", "速读顺序"], a ? ["analyst-desk", "研判结论"] : null,
    readingCount(a) ? ["report-reading", "原文研读"] : null,
    report.narrative ? ["brief-desk", "关键事实与问答"] : null, ["workspace-panel", "深入核查"]].filter(Boolean);
  return `<nav class="report-nav" aria-label="报告内导航">
    <div class="rn-id"><span class="rn-dot"></span><strong>${esc(navTitle(report))}</strong>${a ? `<em>${esc(a.pattern)}</em>` : ""}</div>
    <div class="rn-links">${links.map(([id, label]) => `<button type="button" data-nav="${id}">${label}</button>`).join("")}</div>
    <div class="rn-actions">${a ? `<button type="button" class="rn-btn primary" data-action="copy-digest" title="复制一段可直接发给队友的研判摘要">${icon("file")}<span>复制摘要</span></button>` : ""}<button type="button" class="rn-btn" data-action="export">${icon("download")}<span>导出</span></button>
      <details class="rn-more"><summary class="rn-btn" aria-label="更多操作">${icon("sliders")}<span>更多</span></summary><div class="rn-menu">
        <button type="button" data-action="print">${icon("file")}打印诊断备忘录</button>
        <button type="button" data-action="${rerun.action}">${icon("eye")}${rerun.label}</button>
        <button type="button" data-action="back">${icon("plus")}新建分析</button>
      </div></details></div>
  </nav>`;
}

function rerunAction(report) {
  return { action: "automatic", label: report.automatic ? "重新自动分析" : "自动分析" };
}

// Plain-text digest for chat apps: verdicts and their source-checked facts.
function analystDigest() {
  const report = state.report;
  const a = report?.analysis;
  if (!a) return "";
  const lines = [`火眼研判｜${navTitle(report)}`, `【${a.pattern}】${a.summary}`, ""];
  const decided = (a.topics || []).filter(t => t.tone !== "insufficient");
  if (decided.length) lines.push("分主题结论：", ...decided.map(t => `· ${t.title}（${TONE_TEXT[t.tone]}）：${t.verdict}`), "");
  const readings = readingCount(a) ? a.semantic.disclosures.slice(0, 4) : [];
  if (readings.length) lines.push("年报原文怎么说：", ...readings.map(d => `· ${d.title}（第 ${d.page} 页）：${d.reading}`), "");
  const check = a.filing_verification;
  if (check) {
    lines.push(`后续财报复核${check.filing ? `｜${check.filing.label}` : ""}`, check.note);
    if (typeof filingFinding === "function") lines.push(...check.facts.map(f => `· ${filingFinding(f)}（后续原文第 ${(f.pages || [f.page]).join("、")} 页）`));
    if (check.filing) lines.push(check.filing.url);
    lines.push("");
  }
  lines.push(a.notice || "不预测股价，不构成投资建议。");
  return lines.join("\n");
}

async function copyDigest() {
  const text = analystDigest();
  if (!text) return false;
  try { await navigator.clipboard.writeText(text); return true; }
  catch {
    // Clipboard API needs a secure context; fall back for plain-http LAN access.
    const area = document.createElement("textarea");
    area.value = text; area.setAttribute("readonly", ""); area.style.cssText = "position:fixed;opacity:0";
    document.body.append(area); area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  }
}

// Highlight the section currently in view.
let navObserver;
function watchReportNav() {
  navObserver?.disconnect();
  const buttons = [...document.querySelectorAll(".report-nav [data-nav]")];
  if (!buttons.length || typeof IntersectionObserver === "undefined") return;
  navObserver = new IntersectionObserver(entries => {
    const visible = entries.filter(e => e.isIntersecting).sort((x, y) => x.boundingClientRect.top - y.boundingClientRect.top)[0];
    if (!visible) return;
    buttons.forEach(b => b.classList.toggle("active", b.dataset.nav === visible.target.id));
  }, { rootMargin: "-140px 0px -60% 0px" });
  buttons.forEach(b => { const el = document.getElementById(b.dataset.nav); if (el) navObserver.observe(el); });
}
