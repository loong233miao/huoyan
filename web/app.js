"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const main = $("#main-content");
const modal = $("#modal");
const state = { view: "workspace", report: null, reports: [], tab: "diagnosis", filter: "all", search: "", busy: false, selected: new Set(), libQuery: "", libSort: "recent", libFilter: "all", compare: null };
const views = { workspace: "核查工作台", library: "报告资料库", compare: "并排对比", tracking: "我的跟踪", statistics: "年报经营坐标", rules: "规则与方法", status: "运行状态" };
const kinds = { growth: "同比增幅", direction: "变化方向", amount: "披露金额" };
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const count = status => (state.report?.findings || []).filter(item => item.status === status).length;
const locationLabel = () => state.report?.source_type === "txt" ? "段" : "页";
const formatDate = value => value ? new Date(value).toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" }) : "刚刚";
const pretty = value => {
  const n = Number(value);
  return value !== "" && Number.isFinite(n) ? n.toLocaleString("zh-CN", { maximumFractionDigits: 2 }) : "—";
};

async function api(path, options = {}) {
  try {
  const response = await fetch(path, { ...options, headers: options.body && !(options.body instanceof FormData) ? { "Content-Type": "application/json", ...options.headers } : options.headers });
  if (!response.ok) {
    let message = "请求未成功，请稍后重试。";
    if (response.status === 404) message = state.status?.workspace === "guest" && path.startsWith("/api/reports/")
      ? "这份报告不在当前工作台，或已被删除。私有报告链接不能直接分享给他人。"
      : "这份报告或资源不存在，可能已被删除。";
    else if (response.status === 413) message = "文件过大，请选择 12 MB 以内的报告。";
    else if (response.status === 422) message = "输入格式有误，请检查文件类型和必填项。";
    else if (response.status === 428) message = "请刷新页面以启动访客工作台，再试一次。";
    else if (response.status === 401 || response.status === 403) message = "访问验证已失效，请重新登录后重试。";
    console.error("Request failed", path, response.status);
    throw Object.assign(new Error(message), { userSafe: true, status: response.status });
  }
  if (response.status === 204) return null;
  return await response.json();
  } catch (error) {
    console.error("Request error", error);
    if (error.userSafe) throw error;
    throw Object.assign(new Error("连接暂时中断，请确认服务已启动后重试。"), { userSafe: true });
  }
}

let toastTimer;
function toast(message, error = false) {
  const element = $("#toast");
  element.textContent = message;
  element.className = `toast visible${error ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.remove("visible"), error ? 6500 : 3500);
}

async function task(message, action) {
  if (state.busy) return;
  state.busy = true;
  const overlay = document.createElement("div");
  overlay.className = "busy-overlay";
  overlay.setAttribute("role", "status");
  overlay.innerHTML = `<div class="busy-box"><div class="loading-message"><span class="spinner"></span>${esc(message)}</div></div>`;
  document.body.append(overlay);
  document.body.setAttribute("aria-busy", "true");
  try { await action(); } catch (error) { console.error(error); toast(error.userSafe ? error.message : "操作未完成，请稍后重试。", true); }
  finally { overlay.remove(); state.busy = false; document.body.removeAttribute("aria-busy"); }
}

async function loadChanges() {
  if (state.report?.interim_view) return;
  const id = state.report?.id;
  if (!id || state.changes?.for === id) return;
  state.changes = null;
  try {
    const result = await api(`/api/reports/${id}/changes`);
    if (state.report?.id !== id) return;
    state.changes = { ...result, for: id };
  } catch (error) {
    state.changes = { status: "none", reason: error.message, for: id };
  }
  if (state.tab === "changes" && state.view === "workspace") renderWorkspacePanel();
}

function resetLens() { state.tab = "diagnosis"; state.research = null; state.claim = null; state.claimDraft = ""; state.changes = null; state.bridgeSide = "current"; state.ask = null; state.askDraft = ""; state.analystJob = state.report?.analysis_job || null; }

// The model analysis runs server-side in the background; update just its panel.
const periodAnalysisPolls = new Map();

async function updatePeriodAnalysis(rid, start = false) {
  if (periodAnalysisPolls.has(rid)) return;
  const token = {};
  periodAnalysisPolls.set(rid, token);
  const active = () => state.view === "workspace" && state.report?.id === rid && state.report.interim_view;
  const renderPanel = data => {
    if (!active()) return;
    state.report.interim_view.ai = {...state.report.interim_view.ai, ...data};
    const panel = $("#period-ai");
    if (panel) panel.outerHTML = periodAiPanel(state.report.interim_view);
  };
  const path = `/api/reports/${encodeURIComponent(rid)}/interim-analysis`;
  try {
    if (start) renderPanel({job: {status: "running"}});
    let data = await api(path, start ? {method: "POST", body: JSON.stringify({consent: true})} : {});
    renderPanel(data);
    for (let i = 0; active() && data.job?.status === "running" && i < 70; i++) {
      await new Promise(resolve => setTimeout(resolve, 3000));
      if (!active()) return;
      try { data = await api(path); } catch { continue; }
    }
    if (!active()) return;
    renderPanel(data.job?.status === "running" ? {job: {status: "failed"}} : data);
  } catch {
    renderPanel({job: {status: "failed"}});
  } finally {
    if (periodAnalysisPolls.get(rid) === token) periodAnalysisPolls.delete(rid);
  }
}

async function pollAnalyst(rid, tries = 0) {
  if (state.report?.id !== rid) return;
  if (tries > 70) {
    state.analystJob = {status: "failed"};
    renderAnalystDesk();
    toast("调用模型功能暂时失效，暂未取得结果，请稍后重新查看。", true);
    return;
  }
  let data;
  try { data = await api(`/api/reports/${rid}/analysis`); } catch { setTimeout(() => pollAnalyst(rid, tries + 1), 4000); return; }
  if (state.report?.id !== rid) return;
  if (data.job.status === "running") { setTimeout(() => pollAnalyst(rid, tries + 1), 3000); return; }
  state.analystJob = data.job;
  if (data.job.status === "done" && data.analysis?.mode === "model") state.report.analysis = data.analysis;
  renderAnalystDesk();
  if (data.job.status === "done" && data.analysis?.mode === "model") toast("AI 研判已完成并保存，再次打开即可查看。");
  else toast("调用模型功能暂时失效，本次未生成 AI 研判。", true);
}

async function refreshReports() {
  state.reports = await api("/api/reports");
  $("#library-count").textContent = state.reports.length;
  try { await prepareTrackingReports(getTracking().map(item => item.code)); recordTracking(); }
  catch { toast('浏览器未能保存本次跟踪记录，请检查存储空间。', true); }
}

function setView(view, updateHistory = true) {
  if (updateHistory) routeVersion++;
  state.view = view;
  $("#page-name").textContent = views[view];
  document.querySelectorAll("[data-view]").forEach(element => {
    const active = element.dataset.view === view;
    element.classList.toggle("active", active);
    if (element.classList.contains("nav-item")) element.setAttribute("aria-current", active ? "page" : "false");
  });
  closeSidebar();
  if (updateHistory) {
    const path = view === "workspace" ? (state.report ? `/reports/${encodeURIComponent(state.report.id)}` : "/") : `/${view}`;
    const query = view === "compare" && state.compare ? `?ids=${state.compare.reports.map(r => encodeURIComponent(r.id)).join(",")}` : "";
    if (location.pathname + location.search !== path + query) history.pushState(null, "", path + query);
  }
  render();
  if (updateHistory) window.scrollTo(0, 0);
}

let routeVersion = 0;
function comparePath(ids) {
  return `/api/compare?${new URLSearchParams({ids: [...ids].join(",")})}`;
}

async function restoreRoute() {
  const version = ++routeVersion;
  const parts = location.pathname.split("/").filter(Boolean);
  try {
    if (parts[0] === "reports" && parts[1]) {
      const report = await api(`/api/reports/${encodeURIComponent(decodeURIComponent(parts[1]))}`);
      if (version !== routeVersion) return;
      state.report = report; resetLens();
      setView("workspace", false);
      const evidenceId = new URLSearchParams(location.search).get("evidence");
      if (evidenceId) showEvidence(evidenceId);
    } else if (parts[0] === "compare") {
      const ids = [...new Set((new URLSearchParams(location.search).get("ids") || "").split(",").filter(Boolean))];
      let comparison = null, notice = "";
      if (ids.length >= 2) {
        try { comparison = await api(comparePath(ids)); }
        catch (error) {
          if (error.status !== 404 && error.status !== 422) throw error;
          notice = error.status === 404 && state.status?.workspace === "guest"
            ? "这条对比链接里的报告不在当前浏览器的访客工作台。请在当前浏览器导入年报，再选择 2–4 份对比。"
            : "这条对比链接已失效或报告不符合对比条件，请重新选择 2–4 份年报。";
        }
      }
      if (version !== routeVersion) return;
      state.selected = new Set(comparison ? ids : []);
      state.compare = comparison;
      state.compareNotice = notice;
      setView("compare", false);
    } else if (!parts.length || Object.hasOwn(views, parts[0])) {
      if (!parts.length) state.report = null;
      setView(parts[0] || "workspace", false);
    } else throw new Error("Unknown route");
  } catch (error) {
    if (version !== routeVersion) return;
    $('.rs-mast').outerHTML = researchMast(parts[0] === 'reports' ? 'library' : parts[0]);
    console.error(error);
    main.innerHTML = `<section class="empty route-empty"><h1>暂时无法打开这个页面</h1><p>${error.userSafe ? esc(error.message) : "页面地址可能已变更，请从资料库重新选择报告。"}</p><button class="btn btn-primary" data-view="library">前往资料库</button></section>`;
  }
}
addEventListener("popstate", restoreRoute);

let disposeStatisticsDemo;
function render() {
  disposeStatisticsDemo?.();
  disposeStatisticsDemo = null;
  $('.rs-mast').outerHTML = researchMast();
  main.classList.toggle('rs-secondary', state.view !== 'workspace');
  if (state.view === "workspace") main.innerHTML = researchWorkspace();
  else if (state.view === "library") {
    main.innerHTML = libraryView();
    if (state.libraryMode === 'screen') loadMarketScreen();
    else if (state.libraryMode !== 'saved') loadCatalog();
  }
  else if (state.view === "compare") main.innerHTML = compareView();
  else if (state.view === 'tracking') { main.innerHTML = trackingPanel(); refreshPinnedReviews(); }
  else if (state.view === "statistics") {
    if (new URLSearchParams(location.search).get("mode") === "demo") {
      main.innerHTML = statisticsDemoView();
      disposeStatisticsDemo = bindStatisticsDemo(main.firstElementChild);
    } else {
      const focus = statisticsFocusedReports(location.search);
      const cohorts = statisticsAnnualCohorts(state.reports, focus);
      const { cohort } = statisticsAnnualSelection(cohorts, location.search);
      main.innerHTML = statisticsAnnualView(cohorts, cohort, focus);
      if (cohort?.points.length) disposeStatisticsDemo = bindStatisticsDemo(main.firstElementChild, { cohort, focus });
      $("[data-cloud-year]")?.addEventListener("change", event => {
        const url = new URL(location.href);
        url.searchParams.set("year", event.target.value);
        history.pushState(null, "", url);
        render();
        $("[data-cloud-year]")?.focus({ preventScroll: true });
      });
    }
  }
  else if (state.view === "rules") main.innerHTML = rulesView();
  else main.innerHTML = statusView();
  main.firstElementChild?.classList.add("view-enter");
  renderTray();
  bindDropzone();
  const pill = $(".local-pill");
  if (pill && typeof engineLabel === "function") pill.lastChild.textContent = engineLabel(state.status);
  if (typeof watchReportNav === "function") watchReportNav();
  if (state.view === "workspace" && state.report && typeof loadReportRisk === "function") loadReportRisk();
  if (state.view === "workspace" && state.report && typeof loadCompanyOverview === "function") loadCompanyOverview();
  if (state.view === 'workspace' && state.report?.interim_view) loadTrendBases(state.report);
  if (state.view === 'workspace' && state.analystJob?.status === 'running' && state.report?.analysis) pollAnalyst(state.report.id);
  if (state.view === 'workspace' && state.report?.interim_view?.ai?.job?.status === 'running') updatePeriodAnalysis(state.report.id);
  if (state.view === 'tracking') refreshTracking();
}

function renderTray() {
  let tray = $("#compare-tray-host");
  if (!tray) { tray = document.createElement("div"); tray.id = "compare-tray-host"; document.body.append(tray); }
  tray.innerHTML = state.view === "library" ? compareTray() : "";
}

function intake() {
  const privacy = state.status?.workspace === "guest" ? '<p class="subtle"><b>私有访客工作台</b> · 上传、导入和分析结果仅当前访客可见。换浏览器或清除站点数据后无法找回，重要结果请先导出。</p>' : "";
  return `<div class="intake-grid intake-upload-only"><section class="upload-card" id="dropzone" aria-label="上传报告，支持拖放"><div class="upload-symbol">${icon("upload")}</div><div><h3>拖入财报，或点击上传</h3><p>年报 / 半年报 / 季报 · PDF 或 UTF-8 TXT · 12 MB 以内</p>${privacy}<button class="btn btn-primary" data-action="upload">${icon("plus")}上传报告</button></div></section></div>`;
}

function homeView() {
  const n = state.reports.length;
  return `<div class="home"><section class="home-head"><div><p class="home-kicker">核查工作台${n ? ` · ${n} 份报告` : ""}</p><h1>从一份财报开始。</h1><p class="home-lede home-hook"><span class="home-hook-accessible">利润涨了，现金跟上没有？上传即出结果，不用填指标。每一条判断，都能回到原文页码。</span><span class="home-hook-lines" aria-hidden="true"><span>利润涨了，现金跟上没有？</span><span>上传即出结果，不用填指标。</span><span>每一条判断，都能回到原文页码。</span></span></p></div><button class="palette-trigger" data-palette type="button">${icon("search")}<span>查找报告或功能</span><kbd>Ctrl K</kbd></button></section>${intake()}<ol class="home-steps"><li><b>上传</b>PDF / TXT</li><li><b>复算</b>收入 · 利润 · 现金</li><li><b>回看</b>数字一点即回原页</li></ol><section class="home-recent"><div class="section-header"><h2>最近的报告</h2><button class="btn-text" data-view="library" data-library="saved">全部报告 ${icon("arrow")}</button></div>${reportList(state.reports.slice(0, 3))}</section></div>`;
}

function reportList(reports) {
  return reports.length ? `<div class="lib-grid">${reports.map(libraryCard).join("")}</div>` : `<div class="empty">${icon("file")}还没有报告，上传一份财报开始分析。</div>`;
}

function confirmDeleteReport(id) {
  const report = state.reports.find(r => r.id === id) || (state.report?.id === id ? state.report : null);
  if (!report) return;
  openModal("删除报告？", `<div class="modal-body"><h3>${esc(report.name)}</h3><p>将删除这份报告在火眼中保存的原始文件、提取文字、录入数据和分析结果。不会删除你电脑上原来的文件，也不影响其他报告。</p><p class="ledger-issues">此操作不可恢复，如需留存，请先导出报告。</p></div>`, `<div class="modal-actions"><button class="btn" data-action="close-modal">取消</button><button class="btn btn-danger" data-action="confirm-delete-report" data-id="${esc(id)}">确认删除</button></div>`);
}

function reportView() {
  const report = state.report;
  const legacy = !report.diagnosis && !report.interim_view ? `<div class="report-banner real">${icon("file")}<span>${esc(report.description)}</span></div>` : "";
  const content = workspacePanelContent();
  return `<div id="report-top">${scanPanel(report)}${typeof reportNav === "function" ? reportNav() : ""}${report.synthetic ? `<div class="report-banner">${icon("alert")}<span>当前为合成演示：公司、数字、陈述和页码均为自拟，不代表真实企业。</span></div>` : ""}
    ${reportCockpit()}${legacy}
    <section class="workspace-panel" id="workspace-panel"><div class="tabs" role="tablist" aria-label="核查内容">${tabButton("diagnosis", "经营诊断", report.diagnosis?.attention_count ?? "")}${tabButton("explain", "管理层解释", report.narrative?.explanations.length || "")}${tabButton("bridge", "利润→现金", report.bridge?.status === "balanced" ? "✓" : "")}${tabButton("claim", "观点验真", "")}${tabButton("changes", "变化账本", "")}${tabButton("evidence", "全文检索", "")}</div><div role="tabpanel">${content}</div><div class="panel-note">${icon("eye")}经营诊断由规则复算和财报原文支撑，可调用 AI 分析师深化解读。不预测股价，不构成投资建议。</div></section></div>`;
}

function scanPanel(report) {
  if (!report.scan_preview) return "";
  const {checked, recognized} = report.scan_preview;
  const rows = report.ocr_candidates || [];
  const originalText = state.research?.tab === 'sources' ? ['focus-search', 'evidence-search']
    : ["open-tab", "evidence"];
  const amounts = rows.map(r => `<tr><th scope="row">${esc(r.metric)}</th><td>${esc(r.unit)}</td><td><strong>${esc(r.current)}</strong><small>${esc(r.current_period)}</small></td><td><strong>${esc(r.prior)}</strong><small>${esc(r.prior_period)}</small></td><td>${esc(Math.round(r.confidence * 100))}%</td><td>${srcLink(r.evidence_id, r.page)}</td></tr>`).join("");
  return `<details class="period-section ocr-panel"${rows.length ? " open" : ""}><summary>扫描件识别 · ${rows.length} 项金额待核对</summary><p class="subtle">检查 ${esc(checked)} 个无文字页，识别到 ${esc(recognized)} 页。OCR 金额仅供对照原件，经营诊断和风险提示使用可核验数据。</p>${rows.length ? `<div class="table-scroll"><table><thead><tr><th>财务指标</th><th>单位</th><th>本期金额</th><th>比较期金额</th><th>识别置信度</th><th>原文</th></tr></thead><tbody>${amounts}</tbody></table></div>` : '<p>未识别到期间、单位与金额列均清晰的主要指标表。</p>'}<button class="btn-text" data-action="${originalText[0]}" data-id="${originalText[1]}">在识别文字中搜索 ${icon("arrow")}</button></details>`;
}

function workspacePanelContent() {
  if (state.report.interim_view) return periodWorkspacePanel(state.report);
  const panels = {diagnosis: diagnosisPanel, bridge: bridgePanel, claim: claimPanel, explain: explainPanel, changes: changesPanel, evidence: evidencePanel};
  if (!Object.hasOwn(panels, state.tab)) state.tab = "diagnosis";
  return panels[state.tab]();
}

// Keep the report overview, expanded readings and form drafts mounted while switching tabs.
function renderWorkspacePanel() {
  if (state.view !== "workspace" || !state.report) return;
  const panel = $("#workspace-panel [role=tabpanel]");
  if (!panel) return render();
  panel.innerHTML = workspacePanelContent();
  panel.setAttribute("aria-label", $(`[data-tab="${state.tab}"]`)?.textContent || "核查内容");
  document.querySelectorAll("#workspace-panel [data-tab]").forEach(button => {
    const active = button.dataset.tab === state.tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  updateReportNav();
}

function renderAnalystDesk() {
  const desk = $("#analyst-desk");
  if (!desk || state.view !== "workspace") return;
  desk.outerHTML = analystDesk();
  $("#analyst-desk")?.classList.remove("view-enter");
}

const tabButton = (id, label, badge) => `<button class="tab ${state.tab === id ? "active" : ""}" role="tab" aria-selected="${state.tab === id}" data-tab="${id}">${label}${badge !== "" && badge !== 0 ? `<span>${badge}</span>` : ""}</button>`;

const sourceReader = { report: null, page: 1, zoom: 100 };

function pageTableResults(result) {
  if (!result.tables.length) return `<p>本页未识别到可用表格，请核对 PDF 原页。</p>`;
  const methods = {grid: "表格线", alignment: "文字对齐", ocr_alignment: "扫描 OCR"};
  return `<p>物理页 ${esc(result.page)} · ${result.tables.length} 张候选表格 · 以 PDF 原页为准</p>` + result.tables.map((table, index) => {
    const confidence = table.confidence == null ? "" : ` · 最低文字置信度 ${Math.round(table.confidence * 100)}%`;
    return `<details class="reader-table-item" ${index === 0 ? "open" : ""}>
      <summary>表格 ${index + 1} · ${esc(methods[table.method] || "版式识别")}${confidence}${table.truncated ? " · 仅显示部分内容" : ""}</summary>
      <div class="reader-table-scroll" tabindex="0" role="region" aria-label="第 ${esc(result.page)} 页表格 ${index + 1}">
        <table aria-label="表格 ${index + 1} 候选单元格"><tbody>${table.rows.map(row => `<tr>${row.map(cell => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table>
      </div></details>`;
  }).join("");
}

async function readPageTables(button) {
  const panel = $("#reader-table-results");
  if (!panel || !sourceReader.report) return;
  const {report, page} = sourceReader;
  button.disabled = true;
  panel.setAttribute("aria-busy", "true");
  panel.textContent = "正在本地识别本页表格…";
  try {
    const result = await api(`/api/reports/${encodeURIComponent(report.id)}/pages/${page}/tables`);
    if (panel.isConnected) panel.innerHTML = pageTableResults(result);
  } catch (error) {
    if (panel.isConnected) panel.textContent = error.status === 503 ? "识别繁忙，请稍后重试。" : "本页识别失败，请查看 PDF 原页。";
  } finally {
    panel.setAttribute("aria-busy", "false");
    button.disabled = false;
  }
}

function zoomSource(delta) {
  sourceReader.zoom = delta ? Math.max(75, Math.min(250, sourceReader.zoom + delta)) : 100;
  const sheet = $("#source-page-image");
  if (sheet) sheet.style.width = `${sourceReader.zoom}%`;
  const label = $("#source-zoom-label");
  if (label) label.textContent = `${sourceReader.zoom}%`;
}

function openSourceReader(page, report = state.report) {
  if (!report) return;
  if (page < 1 || page > report.pages) return;
  sourceReader.report = report;
  sourceReader.page = page;
  sourceReader.zoom = 100;
  const e = report.evidence.find(item => item.page === page);
  openModal("原件阅读", `<div class="reader-toolbar"><div class="reader-position"><button class="btn" data-action="source-prev" aria-label="上一页" ${page === 1 ? "disabled" : ""}>←</button><strong>物理页 ${page} <span>/ ${report.pages}</span></strong><button class="btn" data-action="source-next" aria-label="下一页" ${page === report.pages ? "disabled" : ""}>→</button></div><div class="reader-zoom"><button class="btn" data-action="source-out" aria-label="缩小页面">−</button><span id="source-zoom-label">100%</span><button class="btn" data-action="source-in" aria-label="放大页面">＋</button><button class="btn" data-action="source-fit">适应宽度</button></div><a class="btn" target="_blank" rel="noopener" href="/api/reports/${report.id}/source#page=${page}">打开原 PDF ${icon("arrow")}</a></div><div class="reader-caption">${esc(report.name)}<span>原始 PDF 页面 · 保留表格版式 · 非重新排版</span></div><div class="reader-stage" id="reader-stage" aria-busy="true"><p class="reader-loading" id="reader-loading" role="status">正在加载原始页面…</p><img id="source-page-image" class="source-page-image" alt="${esc(report.name)}，PDF 物理页 ${page}" src="/api/reports/${report.id}/pages/${page}.png"><p class="reader-error" id="reader-error" role="alert" hidden>页面预览未能加载。请点击「打开原 PDF」，或查看下方备用文字。</p></div><details class="reader-raw raw-source"><summary>提取文字（备用，可能丢失表格排版）</summary><pre>${esc(e?.text || "此页未提取到文字，请以原件为准。")}</pre></details>`);
  modal.classList.add("source-reader");
  if (state.status?.table_layout) {
    $(".reader-caption").insertAdjacentHTML("afterend", `<section class="reader-tables">
      <button type="button" class="btn" data-action="source-tables" aria-controls="reader-table-results">${icon("search")} 识别本页表格</button>
      <div id="reader-table-results" aria-live="polite"></div>
    </section>`);
  }
  const image = $("#source-page-image");
  const stage = $("#reader-stage");
  const finish = ok => {
    if (!image.isConnected) return;
    stage.setAttribute("aria-busy", "false");
    $("#reader-loading").hidden = true;
    $("#reader-error").hidden = ok;
    image.hidden = !ok;
  };
  image.addEventListener("load", () => finish(true), { once: true });
  image.addEventListener("error", () => finish(false), { once: true });
  if (image.complete) finish(image.naturalWidth > 0);
}

function evidencePanel() {
  return `<div class="panel-toolbar"><label class="search-box">${icon("search")}<input id="evidence-search" placeholder="搜索全文，如：存货跌价、前五名客户、政府补助" aria-label="搜索原文证据" value="${esc(state.search)}"></label><span class="subtle">${state.report.synthetic ? "仅合成片段，无真实 PDF" : "提取文字保留来源，复杂表格请回查原件"}</span></div><div class="evidence-list" id="evidence-list">${evidenceRows()}</div>`;
}

function evidenceRows() {
  const normalize = text => String(text ?? "").replace(/(?<=[\p{Script=Han}、，。；：])\s+(?=[\p{Script=Han}、，。；：])/gu, "").replace(/\s+/g, " ");
  const q = normalize(state.search.trim());
  const lower = q.toLowerCase();
  const report = state.report;
  const evidence = report.evidence.flatMap(entry => {
    const text = q ? normalize(entry.text) : entry.text;
    const hits = q ? text.toLowerCase().split(lower).length - 1 : 0;
    return !q || hits || normalize(`${entry.section} ${entry.page}`).toLowerCase().includes(lower) ? [{entry, text, hits}] : [];
  });
  const unit = locationLabel();
  const head = q ? `<p class="search-summary">“${esc(q)}” 匹配 <b>${evidence.length}</b> ${unit}，正文共 <b>${evidence.reduce((sum, match) => sum + match.hits, 0)}</b> 处${evidence.length > 80 ? "，仅显示前 80 个" : ""}</p>` : "";
  const canReadPdf = report.source_type === "pdf" && !report.synthetic;
  const pdfFallback = canReadPdf ? `，或<a class="btn-text" href="/api/reports/${encodeURIComponent(report.id)}/source" target="_blank" rel="noopener">打开 PDF 原件</a>按目录查找` : "";
  return head + (evidence.length ? evidence.slice(0, 80).map(({entry, text, hits}) => `<article class="evidence-row"><div class="page-block"><small>${unit === "段" ? "PART" : "PAGE"}</small><strong>${esc(entry.page)}</strong></div><div><h4>${esc(entry.section)}${q ? `<span class="hit-count">${hits ? `${hits} 处` : "章节或页码"}</span>` : ""}</h4><p>${highlight(snippet(text, q, q ? 110 : 140), q)}</p><button class="btn-text" data-action="evidence" data-id="${esc(entry.id)}">${canReadPdf ? "查看 PDF 原页" : "展开原文"} ${icon("arrow")}</button></div></article>`).join("") : `<div class="empty">${q ? `提取文字中没搜到不代表未披露。试试更短的关键词${pdfFallback}。` : `暂无可检索文字${canReadPdf ? `，请${pdfFallback.replace("，或", "")}` : ""}。`}</div>`);
}

function openReportSearch(query) {
  if (!state.report) return;
  state.search = String(query ?? "").trim();
  const section = document.getElementById("workspace-panel");
  state.tab = "evidence";
  renderWorkspacePanel();
  const field = $("#evidence-search");
  if (field) {
    field.value = state.search;
    field.focus({preventScroll: true});
  }
  section?.scrollIntoView({block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
}

function libraryView() {
  const attention = state.reports.filter(r => (r.diagnosis?.attention_count ?? 0) > 0).length;
  const mode = ['screen', 'saved'].includes(state.libraryMode) ? state.libraryMode : 'all';
  const modes = {all: '全市场财报', screen: '全市场筛选', saved: `已入库 · ${state.reports.length}`};
  const tabs = Object.entries(modes).map(([key, label]) => `<button class="btn ${mode === key ? 'btn-primary' : ''}" data-action="catalog-mode" data-id="${key}" aria-pressed="${mode === key}">${label}</button>`).join('');
  return `<div><div class="library-heading"><div class="eyebrow"><i></i>资料库</div><h1>报告资料库</h1><p><b>${state.reports.length}</b> 份已入库报告<span class="dot-sep"></span><b>${attention}</b> 份有关注信号<span class="dot-sep"></span>勾选 2–4 份年报可对比</p></div><nav class="catalog-switch" aria-label="资料库范围">${tabs}</nav>${mode === 'screen' ? '<section id="market-screen" aria-live="polite"></section>' : mode === 'all' ? catalogView() : `${intake()}<div class="lib-toolbar"><label class="search-box">${icon("search")}<input id="lib-search" placeholder="搜索公司、代码或年份" aria-label="搜索报告" value="${esc(state.libQuery)}"></label><div class="lib-filters">${[["all", "全部"], ["attention", "有关注信号"], ["calm", "未触发"], ["interim", "季报 / 半年报"], ["none", "未诊断"]].map(([k, n]) => `<button class="filter ${state.libFilter === k ? "active" : ""}" data-action="lib-filter" data-id="${k}">${n}</button>`).join("")}</div><label class="lib-sort">排序<select id="lib-sort"><option value="recent" ${state.libSort === "recent" ? "selected" : ""}>最近上传</option><option value="attention" ${state.libSort === "attention" ? "selected" : ""}>关注信号多→少</option><option value="name" ${state.libSort === "name" ? "selected" : ""}>公司名称</option></select></label></div><div id="lib-results">${libraryGrid()}</div>`}</div>`;
}

function rulesView() {
  const topics = [
    ["01", "增长质量", "收入涨，利润跟上没有？", "收入增速高出归母利润 10个百分点 以上，且利润率下降", "收入同比 − 归母利润同比 ≥ 10pp"],
    ["02", "利润含金量", "利润里有多少真金白银？", "经营现金 / 净利润 < 80%，或下降 20个百分点 以上", "现金覆盖 < 80%，或变化 ≤ −20pp"],
    ["03", "应收与回款", "收入涨，钱收回来没有？", "应收增速高出收入 10个百分点 以上，占比上升", "应收增速 − 收入增速 ≥ 10pp"],
    ["04", "存货与备货", "库存多了，是备货还是积压？", "存货增速高出收入 10个百分点 以上，占比上升", "存货增速 − 收入增速 ≥ 10pp"],
    ["05", "盈利结构", "毛利与费用，是否两头挤压？", "毛利率下降，同时四项费用率合计上升", "毛利率 ↓  且  期间费用率 ↑"],
    ["06", "扣非与归母分化", "利润来自主业，还是一次性？", "归母涨、扣非跌，或二者增速相差 10个百分点 以上", "归母增速 − 扣非增速 ≥ 10pp"]
  ];
  return `<div class="methods-page">
    <section class="methods-hero"><div class="methods-hero-copy"><div class="eyebrow"><i></i>分析框架</div><h1>先算清，<br>再下判断。</h1><p>事实、计算、证据分开放，每一步都能追问。</p><div class="methods-tags"><span>本地规则运行中</span><span>证据可回溯</span></div></div><div class="methods-hero-aside"><span class="methods-edition">方法说明</span><div class="methods-big-number">06<span>诊断主题</span></div><div class="methods-hero-stats"><div><strong>13</strong><small>财务事实</small></div><div><strong>03</strong><small>初筛指标</small></div></div><p>信号是线索，不是评级。</p></div></section>
    <div class="method-workflow">${[["01", "提取事实", "金额 · 期间 · 单位 · 页码"], ["02", "程序计算", "不让模型心算"], ["03", "识别信号", "显式阈值，逐条可查"], ["04", "回到原文", "支持与反证都摆出来"]].map(([n, title, text]) => `<div><span>${n}</span><h3>${title}</h3><p>${text}</p></div>`).join("")}</div>
    <div class="methods-section-heading"><div><span class="methods-overline">01 · 经营信号</span><h2>六个视角，看穿表面增长。</h2></div><p>上传后自动生成 · 阈值是初筛，不是会计标准</p></div>
    <div class="methods-topics">${topics.map(([n, title, question, rule, formula]) => `<article class="methods-topic"><div class="methods-topic-top"><span>${n}</span><small>已上线</small></div><h3>${title}</h3><h4>${question}</h4><p>${rule}</p><div class="methods-rule-expression">${formula}</div></article>`).join("")}</div>
    <section class="methods-evidence"><div><span class="methods-overline">证据而非假设</span><h2>发现信号之后，<br>先摆证据。</h2><p>关键词线索只是调查入口，不是因果结论。</p></div><ol><li><strong>事实与计算</strong><span>两期数值、公式、原文页码</span></li><li><strong>可能解释</strong><span>列出其他解释，不只给一个答案</span></li><li><strong>边界</strong><span>没触发 ≠ 没风险；缺数据就不判断</span></li></ol></section>
    <div class="methods-section-heading"><div><span class="methods-overline">02 · 自动初筛</span><h2>复算同比，核对披露。</h2></div><p>收入 · 归母净利润 · 经营现金流</p></div>
    <div class="methods-checks"><article><span>计算方法</span><h3>同比核对</h3><p>自动提取主要指标表的本期、比较期及披露同比。</p><code>(本期 − 上期) ÷ 上期 × 100%</code><small>容差：0.05 个百分点；基期为零、负数或数据缺失时不强行判断。</small></article><article><span>来源</span><h3>原文可回溯</h3><p>每项结果附原文页码，点击即可核对数据来源。</p></article><article><span>判断边界</span><h3>一致不等于经营良好</h3><p>规则内一致只表示披露同比与程序复算吻合，不是风险评级或舞弊认定。</p></article></div>
    <section class="methods-boundaries"><div><span class="methods-overline">能力边界</span><h2>先检查口径，再进行计算</h2></div><div><p><strong>口径不一致，不硬算。</strong>期间、币种、合并范围对不上时暂不判断。</p><p><strong>扫描件识别。</strong>结构清晰的主要指标表会显示待核对金额和原文页码。</p><p><strong>不预测股价。</strong>两期数据看不出周期，也推不出涨跌。</p></div></section>
  </div>`;
}

function statusView() {
  const st = state.status || {};
  const row = (ic, name, note, badge, ok = true) => `<article class="service"><div class="service-icon">${icon(ic)}</div><div><strong>${name}</strong><p>${note}</p></div><span class="badge ${ok ? "connected" : "disconnected"}">${badge}</span></article>`;
  const agentArtsBadge = st.agentarts_connected ? "最近调用通过" : st.agentarts_gateway_verified ? "网关已验证" : st.agentarts_configured ? "已配置 · 待验证" : "待录入 IAM 凭据";
  const live = [
    row("sliders", "三项自动初筛", "收入 · 归母净利润 · 经营现金流，同比复算", "已运行"),
    row("file", "文档与存储", "PDF / TXT · 原文可回看", "已运行"),
    ...(st.ocr ? [row("file", "扫描件识别", `本地 OCR · 最多处理 ${esc(st.ocr.page_limit)} 个无文字页 · 金额可回到原页核对`, "已上线")] : []),
    ...(st.table_layout ? [row("columns", "通用表格识别", "PDF 原件阅读 → 识别本页表格 · 支持有框表、对齐无框表和扫描表候选", "已上线")] : []),
    row("sliders", "六大经营诊断", "规则诊断 + 原文线索", "已运行"),
    row("pulse", "利润→现金对账", "两期勾稽平衡才展示", "已运行"),
    row("columns", "变化账本", "自动配对上一年年报", "已运行"),
    row("columns", "并排对比", "2–4 份报告同屏", "已运行"),
    row("file", "管理层解释核对", "原话 vs 两期数据", "已运行"),
    row("search", "观点验真", "一句话拆成事实与推论", "已运行"),
    row("alert", "数字防火墙", "模型说的数字必须查得到", "已运行"),
    row("search", "问火眼", st.ask === "agentarts" && st.agentarts_configured ? "火眼问答通过华为云 AgentArts 处理" : st.ask === "model" ? "模型理解口语提问" : "本地词典理解口语提问", st.ask === "agentarts" && st.agentarts_configured ? "AgentArts 模式" : st.ask === "model" ? "模型模式" : "规则模式"),
    row("eye", "AI 分析师", st.model_configured ? "六大主题结论 + 跟踪信号" : "配置模型后启用", st.model_configured ? "AI 可用" : "本地引擎"),
    row("eye", "正文与附注研读", "按报告运行，摘录与页码程序校验", st.semantic_extraction?.configured ? "已配置" : "待配置模型", !!st.semantic_extraction?.configured),
    row("pulse", "华为云 AgentArts", st.agentarts_configured ? "年报与定期财报 AI 研判 · 财报证据与经营判断" : "在本机 PowerShell 运行 start-agentarts.ps1 并按提示录入凭据", agentArtsBadge, !!(st.agentarts_connected || st.agentarts_gateway_verified))
  ];
  return `<div class="status-page"><div class="subpage-heading"><div class="eyebrow"><i></i>能力清单</div><h1>能做什么，<br>一目了然。</h1><p><b>${live.length}</b> 项能力</p></div><h2 class="status-group">当前能力</h2><div class="status-list">${live.join("")}</div></div>`;
}

function analysisConsent() {
  const target = state.status?.agentarts_configured ? "华为云 AgentArts 及其配置的模型" : "已配置的模型服务";
  return `${target}将收到本期复算指标、经营判断、少量原文和相关公开公告材料。跨年对照还会发送同公司上年年报的复算摘要和页码。出现值得验证的变化时，才补用后续财报中核实过的指标。整份 PDF 和跟踪笔记不发送。调用可能产生费用，是否继续？`;
}

document.addEventListener('input', event => {
  if (event.target.matches('.rs-reverse input')) updateReverse(event.target);
  if (event.target.matches('#ms-quarter-plan [name=share], #ms-quarter-plan [name=gross]') && activeMarketReview) {
    delete activeMarketReview.adopted;
    $('#ms-linked-basis').textContent = '已改为手填业务假设。';
  }
  if (event.target.matches('#screen-detail .rs-reverse input, #ms-quarter-plan input')) updateQuarterPlan();
  if (event.target.matches('#ms-valuation input')) updateValuation(event.target.closest('#ms-valuation'), activeMarketReview);
  if (event.target.matches('.rs-gross input')) updateGross(event.target);
  if (event.target.matches('.rs-depreciation input')) updateDepreciation(event.target);
  if (event.target.matches('.rs-sample-options input')) {
    delete state.report.sampleComparison;
    event.target.closest('.rs-samples').querySelector('[role="status"]').textContent = '';
  }
});

function openModal(title, body, actions = "") {
  modal.classList.remove("source-reader");
  $("#modal-content").innerHTML = `<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2><button class="icon-button" data-action="close-modal" aria-label="关闭弹窗">${icon("close")}</button></div>${body}${actions}`;
  modal.showModal();
}

function showEvidence(id) {
  showReportEvidence(state.report, id);
}

function showReportEvidence(report, id) {
  const e = report?.evidence.find(item => item.id === id);
  if (!e) return;
  if (report.source_type === "pdf") return openSourceReader(e.page, report);
  openModal(`第 ${e.page} ${report.source_type === 'txt' ? '段' : '页'} · 原文证据`, `<div class="modal-body"><div class="evidence-heading"><span>${esc(report.name)} · ${esc(e.section)}</span><span class="badge">${report.synthetic ? "合成片段" : "TXT 提取文字"}</span></div><blockquote class="evidence-quote">${esc(e.text)}</blockquote><p>${report.synthetic ? "合成资料，没有真实 PDF 原件。" : "这是文本资料，不存在 PDF 页面。"}</p></div>`);
}

let pairedEvidenceRequest = 0;
async function openPairedEvidence(rid, eid, trigger) {
  const token = ++pairedEvidenceRequest;
  const report = state.report;
  const view = state.view;
  const active = () => pairedEvidenceRequest === token && state.view === view && state.report === report && trigger.isConnected;
  trigger.disabled = true;
  try {
    const source = await api(`/api/reports/${encodeURIComponent(rid)}/evidence/${encodeURIComponent(eid)}`);
    if (active() && modal.open === modal.contains(trigger)) showReportEvidence(source, eid);
  } catch (error) {
    if (active()) toast(error.userSafe ? error.message : "配对原文暂不可用。", true);
  } finally {
    trigger.disabled = false;
  }
}

function exportDialog() {
  const report = state.report;
  openModal("导出核查报告", `<div class="modal-body"><p>${esc(report.name)}</p><p>${report.automatic ? `Markdown / JSON 包含经营诊断（如已生成）、可能解释、验证路径、同比复算与原文；CSV 仅导出三项核心指标。无需手填即可导出。` : "导出已保存的报告与原文；如需指标复算结果，请先自动分析。"}</p><p>Markdown 适合阅读和撰写参赛材料；JSON 保留完整输入、原文和结构化结果，便于联调。</p></div>`, `<div class="modal-actions">${report.automatic ? `<a class="btn" download href="/api/reports/${report.id}/export?format=csv">${icon("download")}CSV（3项核心指标）</a>` : ""}<a class="btn" download href="/api/reports/${report.id}/export?format=json">${icon("download")}JSON</a><a class="btn btn-primary" download href="/api/reports/${report.id}/export?format=md">${icon("download")}Markdown 报告</a></div>`);
}

async function uploadFile(file) {
  if (!file) return;
  if (!/\.(pdf|txt)$/i.test(file.name)) return toast("仅支持 PDF 与 UTF-8 TXT。", true);
  if (file.size > 12 * 1024 * 1024) return toast("文件超过 12 MB，请先压缩或拆分。", true);
  await task("正在读取财报、提取指标并生成结果，请稍候…", async () => {
    const form = new FormData();
    form.append("file", file);
    state.report = await api("/api/reports/upload", { method: "POST", body: form }); resetLens();
    state.search = "";
    state.filter = "all";
    await refreshReports();
    setView("workspace");
    toast(state.report.scan_preview ? "已处理扫描页，金额候选可回到原页核对。" : state.report.interim_view ? "已按定期财报研读，可补传同公司相邻报告。" : "自动结果已生成，可直接查看与导出，无需填写指标。");
  });
  $("#file-input").value = "";
}

function bindDropzone() {
  const zone = $("#dropzone");
  if (!zone) return;
  zone.addEventListener("dragover", e => { e.preventDefault(); zone.classList.add("dragging"); });
  zone.addEventListener("dragleave", e => { if (!zone.contains(e.relatedTarget)) zone.classList.remove("dragging"); });
  zone.addEventListener("drop", e => { e.preventDefault(); zone.classList.remove("dragging"); uploadFile(e.dataTransfer.files[0]); });
}

function closeSidebar() { $("#sidebar").classList.remove("open"); $("#sidebar-shade").classList.remove("open"); $("#menu-button").setAttribute("aria-expanded", "false"); }
$("#menu-button").addEventListener("click", () => { const open = $("#sidebar").classList.toggle("open"); $("#sidebar-shade").classList.toggle("open", open); $("#menu-button").setAttribute("aria-expanded", String(open)); });
$("#sidebar-shade").addEventListener("click", closeSidebar);
$("#file-input").addEventListener("change", e => uploadFile(e.target.files[0]));
document.addEventListener("input", e => {
  if (e.target.form?.dataset.form === 'screen-cost') e.target.form.nextElementSibling.textContent = '';
  if (e.target.id === 'research-query' && state.research) state.research.query = e.target.value;
  if (e.target.name === "text" && e.target.form?.dataset.form === "claim") state.claimDraft = e.target.value;
  if (e.target.id === "evidence-search") { state.search = e.target.value; $("#evidence-list").innerHTML = evidenceRows(); }
  if (e.target.id === "lib-search") { state.libQuery = e.target.value; $("#lib-results").innerHTML = libraryGrid(); }
});
document.addEventListener("change", e => {
  const input = e.target;
  if (input.matches('input[type="checkbox"][data-action="toggle-compare"]')) {
    const {id} = input.dataset;
    if (state.busy || (input.checked && !state.selected.has(id) && state.selected.size >= 4)) {
      input.checked = state.selected.has(id);
      if (!state.busy) toast("最多同时对比 4 份报告。", true);
      return;
    }
    input.checked ? state.selected.add(id) : state.selected.delete(id);
    input.closest(".lib-card")?.classList.toggle("picked", input.checked);
    renderTray();
  }
  if (e.target.id === "lib-sort") { state.libSort = e.target.value; $("#lib-results").innerHTML = libraryGrid(); }
  if (e.target.matches('select') && e.target.form?.dataset.form === "catalog") applyCatalogForm(e.target.form);
  if (e.target.matches('select') && e.target.form?.dataset.form === 'market-screen') e.target.form.requestSubmit();
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    closeSidebar();
  }
  // "/" jumps to the most relevant search box, like many research tools.
  if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "") && !modal.open) {
    const box = $("#research-query") || $("#cockpit-search") || $("#evidence-search") || $("#lib-search");
    if (box) { e.preventDefault(); box.focus(); }
  }
});
modal.addEventListener("click", e => { if (e.target === modal) { const rect = modal.getBoundingClientRect(); if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) modal.close(); } });

document.addEventListener("click", async event => {
  const element = event.target.closest("[data-action], [data-view], [data-tab], [data-filter], [data-nav]");
  if (!element) return;
  if (element.matches("a[data-action]")) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
  }
  if (state.busy) return;
  if (element.dataset.view) {
    if (element.dataset.library) state.libraryMode = element.dataset.library;
    if (element.id === 'go-workspace') state.report = null;
    return setView(element.dataset.view);
  }
  if (element.dataset.nav) {
    element.closest(".rn-more")?.removeAttribute("open");
    if (element.dataset.nav === "report-opinion" && state.tab !== "diagnosis") {
      state.tab = "diagnosis";
      renderWorkspacePanel();
    }
    document.getElementById(element.dataset.nav)?.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start"});
    return;
  }
  if (element.dataset.tab) { state.tab = element.dataset.tab; renderWorkspacePanel(); if (state.tab === "changes") loadChanges(); return; }
  if (element.dataset.filter) { state.filter = element.dataset.filter; renderWorkspacePanel(); return; }
  const action = element.dataset.action;
  const id = element.dataset.id;
  if (action?.startsWith('research-')) return researchAction(action, id);
  element.closest(".rn-more")?.removeAttribute("open");
  if (action === "upload") $("#file-input").click();
  else if (action === "catalog-mode") { state.libraryMode = id; render(); }
  else if (action === "catalog-page") { loadCatalog(Number(id)); }
  else if (action === 'screen-page') loadMarketScreen(Number(id));
  else if (action === 'screen-detail') openScreenDetail(id, element.dataset.period);
  else if (action === 'screen-products') await loadPublicEvidence(element, 'products', productBreakdown, '正在核对公开产品分项与同期口径…');
  else if (action === 'screen-capacity') await loadPublicEvidence(element, 'capacity', capacityReading, '正在核对国家统计局单季原表…');
  else if (action === 'screen-operations') await loadPublicEvidence(element, 'operations', operationsReading, '正在查巨潮经营公告、定期报告及同期原件…');
  else if (action === 'screen-investigate') await investigateCompany(element);
  else if (action === 'screen-annual-evidence') await loadPublicEvidence(element, 'annual-evidence', annualReading, '正在核对近两份年报文字层、附注与经营目标…');
  else if (action === 'screen-long-review') await loadPublicEvidence(element, 'long-review', longReading, '正在查询十年三表、资本配置、分配记录和最新机构预期…');
  else if (action === 'screen-forensics') await loadPublicEvidence(element, 'forensics', forensicReading, '正在比对本期和上年同期三表明细…');
  else if (action === 'check-close') await checkClosingValue(element);
  else if (action === 'apply-close') {
    applyClosingValue(element);
    if (element.closest('#screen-detail')) updateQuarterPlan();
  }
  else if (action === 'use-business-base') adoptOperatingBase(activeMarketReview,element.closest('#ms-quarter-plan'));
  else if (action === 'pin-review') {
    try { updateQuarterPlan(); pinMarketReview(activeMarketReview); modal.close(); setView('tracking'); }
    catch (error) { toast(error.message, true); }
  }
  else if (action === 'review-refresh') refreshPinnedReviews(true);
  else if (action === 'review-online') {
    const entries = pinnedReviews();
    const item = entries.find(entry => entry.id === id);
    if (!item || !state.status?.tracking_sync) return;
    if (!item.online && !confirm('开启后，网页可见时每 30 分钟向巨潮查询该证券新公告，向东方财富补查未匹配的后续三表。只发送公开代码、主体和日期，不发送个人报告或假设。是否开启？')) return;
    item.online = !item.online;
    try { savePinnedReviews(entries); pinStatus.delete(id); rerenderTracking(); if (item.online) refreshPinnedReviews(true); }
    catch { toast('无法保存联网设置。', true); }
  }
  else if (action === 'review-remove' && confirm('删除这条判断与已有复盘？不影响原报告。')) {
    try { savePinnedReviews(pinnedReviews().filter(item => item.id !== id)); rerenderTracking(); }
    catch { toast('无法更新本地记录。', true); }
  }
  else if (action === 'screen-reset') { screenFilters = {}; loadMarketScreen(1); }
  else if (action === 'tracking-edit') editTracking(id, element.dataset.company);
  else if (action === 'tracking-refresh') await refreshTracking(true);
  else if (action === 'tracking-import') await refreshTracking(true, id);
  else if (action === 'tracking-peer') await refreshTracking(true, id, 'peer');
  else if (action === 'tracking-read') {
    try { markTrackingRead(id); rerenderTracking(); }
    catch { toast('当前浏览器无法保存已读状态。', true); }
  }
  else if (action === 'tracking-ask') await task('正在准备复盘问题…', async () => {
    const item = getTracking().find(entry => entry.code === id);
    if (!item) return;
    const entry = latestTrackingEntry(item);
    state.report = await api(`/api/reports/${encodeURIComponent(entry.id)}`);
    resetLens();
    state.research = {id: entry.id, tab: 'deep', key: 'revenue', query: ''};
    state.tab = 'claim';
    state.claimDraft = trackingPrompt(item);
    setView('workspace');
    $('.claim-form textarea')?.focus();
  });
  else if (action === 'tracking-remove') {
    if (!confirm('取消关注会删除这家公司在当前浏览器的跟踪记录和笔记，资料库财报不受影响。确定取消？')) return;
    try { saveTracking(id, '', [], '', true); modal.close(); render(); toast('已取消关注。'); }
    catch { toast('当前浏览器无法保存关注设置。', true); }
  }
  else if (action === 'tracking-catalog') {
    Object.assign(catalogFilters, {q: id, kind: 'all', year: '', board: '', page: 1});
    state.libraryMode = 'market';
    setView('library');
  }
  else if (action === "market-search") marketDialog();
  else if (action === "market-search-page") await marketSearch(element.dataset.query, Number(id));
  else if (action === "market-company") await marketCompany(id);
  else if (action === "market-risk") await marketRisk(id, element);
  else if (action === "listing-retry") await loadReportRisk(true);
  else if (action === "market-import") await marketImport(element);
  else if (action === "period-companion") await marketImport(element, state.report.id);
  else if (action === "report-search") openReportSearch(element.dataset.query);
  else if (action === 'focus-search') document.getElementById(id)?.focus();
  else if (action === "period-jump") {
    if (!document.getElementById(id) && state.report?.interim_view) {
      state.tab = id === 'period-ai' ? 'explain' : 'changes';
      renderWorkspacePanel();
    }
    const section = document.getElementById(id);
    if (section?.tagName === "DETAILS") section.open = true;
    section?.scrollIntoView({block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  }
  else if (action === "market-open") await task("正在打开报告…", () => openMarketReport(id));
  else if (action === "back") { state.report = null; resetLens(); setView("workspace"); }
  else if (action === "close-modal") modal.close();
  else if (action === "evidence") showEvidence(id);
  else if (action === "paired-evidence") await openPairedEvidence(element.dataset.report, id, element);
  else if (action === "source-prev") openSourceReader(sourceReader.page - 1, sourceReader.report);
  else if (action === "source-next") openSourceReader(sourceReader.page + 1, sourceReader.report);
  else if (action === "source-in") zoomSource(25);
  else if (action === "source-out") zoomSource(-25);
  else if (action === "source-fit") zoomSource(0);
  else if (action === "source-tables") await readPageTables(element);
  else if (action === "export") exportDialog();
  else if (action === "print") window.print();
  else if (action === "page") openSourceReader(Number(element.dataset.page));
  else if (action === "jump-signal") {
    const detail = state.report.interim_view ? periodSignalDetail(state.report.interim_view, id) : diagnosisDetail(id);
    if (detail) openModal("诊断依据", `<div class="modal-body signal-detail">${detail}</div>`);
    else toast("这项诊断暂无明细。");
  }
  else if (action === "bridge-side") { state.bridgeSide = id; renderWorkspacePanel(); }
  else if (action === "claim-example") { state.claimDraft = claimExamples()[Number(id)]; const box = $(".claim-form textarea"); if (box) { box.value = state.claimDraft; box.focus(); } }
  else if (action === "ask-example") { const box = $('[data-form="ask"] input'); if (box) { box.value = ASK_EXAMPLES[Number(id)]; box.form.requestSubmit(); } }
  else if (action === "ask-intent") {
    const inClaim = !!element.closest(".claim-answer");
    await askHuoyan((inClaim ? state.claim?.answer : state.ask)?.question || "", id, inClaim);
  }
  else if (action === "model-review") {
    if (state.report.review?.mode === "model") return showReviewResult(state.report.review);
    if (!confirm("将把少量年报片段发送到已配置的模型服务筛选证据，可能产生费用。相同报告优先使用缓存。是否继续？")) return;
    if (modal.open) modal.close();
    await task("系统正在筛选原文证据并核对引用，请稍候…", async () => {
      const rid = state.report.id;
      let result;
      try { result = await api(`/api/reports/${rid}/review`, {method: "POST", body: JSON.stringify({consent: true})}); }
      catch { result = {model_failed: true}; }
      if (state.report?.id !== rid) return;
      if (result.mode === "model") state.report.review = result;
      showReviewResult(result);
    });
  }
  else if (action === "copy-digest") {
    toast(await copyDigest() ? "研判摘要已复制，可直接粘贴给队友。" : "复制失败，请手动选择文字。", false);
  }
  else if (action === "run-analyst") {
    if (!confirm(analysisConsent())) return;
    const rid = state.report.id;
    try {
      const data = await api(`/api/reports/${rid}/analysis`, {method: "POST", body: JSON.stringify({consent: true})});
      if (state.report?.id !== rid) return;
      if (data.job.status !== "failed") state.report.analysis = data.analysis;
      state.analystJob = data.job;
      renderAnalystDesk();
      if (data.job.status === "running") setTimeout(() => pollAnalyst(rid), 3000);
      else if (data.analysis.mode === "model") toast("已读取保存的 AI 研判，本次未重复请求模型。");
    } catch (error) {
      if (state.report?.id !== rid) return;
      state.analystJob = {status: "failed"}; renderAnalystDesk();
      toast("调用模型功能暂时失效，请稍后重试。", true);
    }
  }
  else if (action === "run-period-analyst" && state.report?.interim_view?.ai?.model_configured) {
    if (confirm(analysisConsent())) await updatePeriodAnalysis(state.report.id, true);
  }
  else if (action === "open-tab") { state.tab = id; renderWorkspacePanel(); if (id === "changes") loadChanges(); $(".workspace-panel")?.scrollIntoView({ behavior: "smooth", block: "start" }); }
  else if (action === "lib-filter") { state.libFilter = id; render(); }
  else if (action === "clear-compare") { state.selected.clear(); render(); }
  else if (action === "run-compare") await task("正在并排整理已提取数据…", async () => {
    if (state.selected.size < 2 || state.selected.size > 4) return;
    state.compare = await api(comparePath(state.selected));
    state.compareNotice = "";
    setView("compare");
  });
  else if (action === "delete-report") confirmDeleteReport(id);
  else if (action === "confirm-delete-report") await task("正在删除报告…", async () => {
    await api(`/api/reports/${encodeURIComponent(id)}`, {method: "DELETE"});
    if (state.report?.id === id) { state.report = null; state.search = ""; state.filter = "all"; }
    state.selected.delete(id); state.compare = null;
    modal.close(); await refreshReports(); setView(state.view); toast("报告及其保存的原始文件、分析数据已删除。");
  });
  else if (action === "automatic") await task("正在自动提取与初筛…", async () => {
    state.report = await api(`/api/reports/${state.report.id}/automatic`, {method: "POST"}); resetLens();
    await refreshReports(); render(); toast("自动结果已更新，可直接导出。");
  });
  else if (action === "diagnosis-demo") await task("正在生成合成经营诊断…", async () => {
    state.report = await api("/api/reports/diagnosis-demo", {method: "POST"});
    state.tab = "diagnosis"; state.search = ""; state.filter = "all";
    await refreshReports(); setView("workspace"); toast("合成演示已生成，所有数据均为虚构设定。");
  });
  else if (action === "open-report") await task("正在打开报告…", async () => {
    state.report = await api(`/api/reports/${id}`); resetLens();
    state.filter = "all";
    state.search = "";
    setView("workspace");
  });

});

async function askHuoyan(text, intent, inClaim = false) {
  if (!text) return;
  if (!inClaim) state.askDraft = text;
  const cloud = state.status?.ask === 'agentarts';
  if (cloud) {
    if (text.length < 2) return toast('请输入完整的问题。', true);
    if (state.status.agentarts_configured === false) return toast('当前服务未配置 AgentArts。', true);
    if (!confirm('华为云 AgentArts 及其配置的模型将收到你的问题、相关复算指标和少量原文，不发送整份财报。调用可能产生费用，是否继续？')) return;
  }
  await task(intent ? "按你选择的意思重新回答…" : "正在理解问题并查找证据…", async () => {
    const rid = state.report.id;
    let answer;
    const body = cloud ? {text, consent: true} : intent ? {text, intent} : {text};
    try { answer = await api(`/api/reports/${rid}/ask`, { method: "POST", body: JSON.stringify(body) }); }
    catch (error) {
      if (!cloud && state.status?.ask !== "model") throw error;
      answer = {model_failed: true, question: text};
    }
    if (state.report?.id !== rid) return;
    if (inClaim) state.claim = {kind: "answer", answer};
    else state.ask = answer;
    if (inClaim) renderWorkspacePanel();
    else {
      const desk = $("#brief-desk");
      if (desk) { desk.outerHTML = briefDesk(); $("#brief-desk")?.classList.remove("view-enter"); }
    }
    $(inClaim ? ".claim-answer" : ".brief-desk .ask-answer")?.scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

document.addEventListener("submit", async event => {
  if (event.target.dataset.form === 'research') {
    event.preventDefault();
    return researchSearch(event.target, event.submitter?.value === 'model');
  }
  if (event.target.dataset.form === 'tracking') {
    event.preventDefault();
    const form = event.target;
    try {
      const choices = [...form.querySelectorAll('select[name="rule"]')];
      const source = form.dataset.source === state.report?.id || (state.view === 'workspace' && state.report && reportTitle(state.report).code === form.dataset.code) ? state.report : null;
      await prepareTrackingReports([form.dataset.code]);
      if (!form.isConnected || !modal.open) return;
      saveTracking(form.dataset.code, form.dataset.company, [...form.querySelectorAll('input[name="metric"]:checked')].map(input => input.value), form.elements.question.value, false, {
        source, auto: form.elements.auto?.checked, rules: choices.filter(input => input.value).map(input => input.dataset.key),
        inverse: choices.filter(input => input.value === 'no').map(input => input.dataset.key),
      });
      modal.close(); render(); toast('已保存到「我的跟踪」。');
      refreshTracking();
    } catch (error) { toast(error.name === 'Error' ? error.message : '当前浏览器无法保存关注设置。', true); }
    return;
  }
  if (event.target.dataset.form === 'screen-cost') {
    event.preventDefault();
    return renderCostScenario(event.target);
  }
  if (event.target.dataset.form === 'market-screen') {
    event.preventDefault();
    screenFilters = Object.fromEntries(new FormData(event.target));
    return loadMarketScreen(1);
  }
  if (event.target.dataset.form === "catalog") {
    event.preventDefault();
    return applyCatalogForm(event.target);
  }
  if (event.target.dataset.form === "market") {
    event.preventDefault();
    const q = event.target.elements.q.value.trim();
    if (q && !state.busy) return marketSearch(q);
    return;
  }
  if (event.target.dataset.form === "ask") {
    event.preventDefault();
    const text = event.target.elements.q.value.trim();
    if (!text) return toast("先输入一个问题，说得不清楚也可以。", true);
    return askHuoyan(text);
  }
  if (event.target.dataset.form === "claim") {
    event.preventDefault();
    const form = event.target;
    const text = form.elements.text.value.trim();
    state.claimDraft = text;
    if (text.length < 2) return toast("请输入完整的观点或问题。", true);
    const model = event.submitter?.value !== 'rules';
    return submitFilingQuestion(form, text, model);
  }
  if (event.target.dataset.form === "fulltext") {
    event.preventDefault();
    openReportSearch(event.target.elements.q.value);
    return;
  }

});

async function init() {
  const route = location.pathname.split('/').filter(Boolean)[0] || 'workspace';
  main.insertAdjacentHTML('beforebegin', researchMast(route === 'reports' ? 'library' : route));
  const mast = $('.rs-mast');
  mast.inert = true;
  const loading = route === 'tracking' ? '正在加载我的跟踪…' : route === 'reports' ? '正在打开财报…' : '正在连接本地工作空间…';
  main.innerHTML = `<div class="empty" role="status"><span class="loading-message"><span class="spinner"></span>${loading}</span></div>`;
  try { state.status = await api("/api/status").catch(() => null); await refreshReports(); await restoreRoute(); startTracking(); }
  catch (error) { console.error(error); main.innerHTML = `<div class="empty">${icon("alert")}本地服务暂不可用<p>请确认后端服务已启动，再刷新页面。</p><button class="btn btn-primary" onclick="location.reload()">重新连接</button></div>`; }
  finally { mast.inert = false; }
}
init();
