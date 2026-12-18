"use strict";

// Sticky in-report navigator: one place to jump between sections and to share the verdict.
const TONE_TEXT = { watch: "需要关注", positive: "表现积极", neutral: "基本平稳", insufficient: "数据不足" };

const engineLabel = status => status ? "本地规则引擎 · 已就绪" : "服务状态待确认";

function navTitle(report) {
  if (report.interim_view) return `${reportTitle(report).name} ${periodLabel(report.interim_view)}`;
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
  const links = [["report-top", "概览"], ["workspace-panel", "深入核查"]];
  const period = report.interim_view;
  if (report.diagnosis || period) links.push(["report-opinion", "火眼观点"]);
  return `<nav class="report-nav" aria-label="报告内导航">
    <div class="rn-id"><span class="rn-dot"></span><strong>${esc(navTitle(report))}</strong>${a ? `<em>${esc(a.pattern)}</em>` : ""}</div>
    <div class="rn-links">${links.map(([id, label]) => `<button type="button" data-nav="${id}">${label}</button>`).join("")}</div>
    <div class="rn-actions">${a || period?.diagnosis?.length ? `<button type="button" class="rn-btn primary" data-action="copy-digest" title="复制一段可直接发给队友的研判摘要">${icon("file")}<span>复制摘要</span></button>` : ""}${period ? `<a class="rn-btn" download href="/api/reports/${encodeURIComponent(report.id)}/export?format=json">${icon('download')}<span>导出</span></a>` : `<button type="button" class="rn-btn" data-action="export">${icon("download")}<span>导出</span></button>`}
      <details class="rn-more"><summary class="rn-btn" aria-label="更多操作">${icon("sliders")}<span>更多</span></summary><div class="rn-menu">
        ${a ? `<button type="button" data-action="research-tab" data-id="analyst">${icon("eye")}AI 深度研判</button>` : ''}
        ${report.review && state.status?.ask === "model" ? `<button type="button" data-action="model-review">${icon("search")}AI 筛选证据</button>` : ''}
        <button type="button" data-action="print">${icon("file")}打印诊断备忘录</button>
        ${period ? `${period.ai && period.reading?.length ? `<button data-action="period-jump" data-id="period-ai">${icon('eye')}AI 深度研判</button>` : ''}
          <button data-action="period-jump" data-id="period-guide">${icon('file')}速读顺序</button>
          <button data-action="research-tab" data-id="sources">${icon('search')}原文与公告</button>
          <button data-action="upload">${icon('plus')}补传同公司财报</button>` : `<button type="button" data-action="${rerun.action}">${icon("eye")}${rerun.label}</button>`}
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
  if (report?.interim_view) return [`火眼研判｜${navTitle(report)}`,
    ...(report.interim_view.diagnosis || []).map(card => `· ${card.scope}｜${card.detail}`),
    '不预测股价，不构成投资建议。'].join('\n');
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
function updateReportNav() {
  const buttons = [...document.querySelectorAll(".report-nav [data-nav]")];
  if (!buttons.length) return;
  const atEnd = document.documentElement.scrollHeight - window.innerHeight - window.scrollY <= 2;
  const threshold = atEnd ? window.innerHeight : Math.max(155, window.innerHeight * 0.35);
  const current = buttons.findLast(button => document.getElementById(button.dataset.nav)?.getBoundingClientRect().top <= threshold) || buttons[0];
  buttons.forEach(button => button.classList.toggle("active", button === current));
}

function watchReportNav() {
  window.removeEventListener("scroll", updateReportNav);
  window.removeEventListener("resize", updateReportNav);
  if (!document.querySelector(".report-nav")) return;
  window.addEventListener("scroll", updateReportNav, {passive: true});
  window.addEventListener("resize", updateReportNav);
  updateReportNav();
}
