"use strict";

// Report cockpit, library grid, comparison and search helpers. All values come from stored extraction results.
const YI = 100000000;
const UNIT_FACTOR = { "元": 1, "万元": 10000, "亿元": YI };
const signalNames = { growth: "增长质量", cash: "利润含金量", receivables: "应收与回款", inventory: "存货与备货", margin: "盈利结构", nonrecurring: "扣非分化", deducted_profit: "扣非分化", investment: "投资覆盖", balance: "资产负债" };
const signalState = { attention: "值得关注", observed: "未触发", insufficient: "暂不判断" };

function factValue(fact, side = "current") {
  if (!fact || fact[side] === null || fact[side] === undefined || !UNIT_FACTOR[fact.unit]) return null;
  const n = Number(fact[side]) * UNIT_FACTOR[fact.unit];
  return Number.isFinite(n) ? n : null;
}
const fixed = (n, digits = 2) => n.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
function factGrowth(fact) {
  if (fact?.disclosed_not_applicable) return null;
  const c = factValue(fact), p = factValue(fact, "previous");
  return c === null || p === null || p <= 0 ? null : (c / p - 1) * 100;
}
function reportTitle(report) {
  const p = report.profile || {};
  return { name: report.disclosure?.name || report.interim?.name || p.short_name?.value || report.name, code: report.disclosure?.code || report.interim?.code || p.code?.value || "", year: String(report.disclosure?.year || report.interim?.year || p.year?.value || "") };
}
function factMap(report) {
  return Object.fromEntries((report.diagnosis?.facts || []).map(f => [f.id, f]));
}
function annualCoordinatesLink(ids, year = "") {
  return `/statistics?focus=${encodeURIComponent(ids.join(","))}${year ? `&year=${encodeURIComponent(year)}` : ""}`;
}
function highlight(text, query) {
  const safe = esc(text);
  const q = String(query || "").trim();
  if (!q) return safe;
  const needle = esc(q).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return safe.replace(new RegExp(needle, "gi"), match => `<mark>${match}</mark>`);
}
function snippet(text, query, radius = 90) {
  const flat = String(text || "").replace(/\s+/g, " ");
  const at = query ? flat.toLowerCase().indexOf(query.toLowerCase()) : -1;
  if (at < 0) return flat.slice(0, radius * 2);
  return `${at > radius ? "…" : ""}${flat.slice(Math.max(0, at - radius), at + query.length + radius)}…`;
}

function kpiTile(report, row) {
  const {key, label} = row;
  const period = report.interim_view;
  const fact = period ? row.sources.find(source => source.report_id === report.id) : factMap(report)[key === 'cash' ? 'cashflow' : key];
  const pair = ['profit', 'cash'].includes(key) ? ' data-pair="pc"' : '';
  const sequential = period && row.previous === null && row.prior != null;
  const value = period ? row.value : factValue(fact);
  const previous = period ? row.previous ?? row.prior : factValue(fact, 'previous');
  const change = period ? row.change : factGrowth(fact);
  if (value === null) return `<article class="kpi missing"${pair}><span class="kpi-label">${esc(label)}</span><strong>未提取</strong><p>未识别到支持的两期数据，未填零。</p></article>`;
  const max = Math.max(Math.abs(value), Math.abs(previous ?? 0)) || 1;
  const bar = (amount, cls) => amount === null ? '' : `<i class="${cls}${amount < 0 ? ' negative' : ''}" style="--w:${Math.max(4, Math.abs(amount) / max * 100).toFixed(1)}%"></i>`;
  const trend = researchSpark(researchPoints(report, row), row);
  const unavailable = !trend && trendGap(report, row);
  const curve = trend ? `<button type="button" class="kpi-trend" data-action="research-metric" data-id="${key}" aria-label="查看${esc(label)}趋势">${trend}</button>` : '';
  return `<article class="kpi"${pair}><span class="kpi-label">${esc(label)}</span><strong>${fixed(value / YI)}<small>亿元</small>${curve}</strong>
    <div class="kpi-delta ${change === null ? '' : change >= 0 ? 'up' : 'down'}">${change === null ? '同比不适用' : `${period ? '同比 ' : ''}${change >= 0 ? '▲' : '▼'} ${fixed(Math.abs(change))}%`}<span>${previous === null ? '' : `${sequential ? '上季' : period ? '上年同期' : '上期'} ${fixed(previous / YI)} 亿元`}</span></div>
    <div class="kpi-bars" aria-hidden="true">${bar(previous, 'prev')}${bar(value, 'curr')}</div>
    ${unavailable ? `<span class="kpi-gap">${esc(unavailable)}</span>` : ''}
    ${fact?.evidence_id ? `<button class="kpi-source" data-action="evidence" data-id="${esc(fact.evidence_id)}">第 ${esc(fact.page)} 页 · 原文</button>` : ''}${period && row.sources.length > 1 ? `<button class="kpi-source" data-action="research-metric" data-id="${key}">全部依据</button>` : ''}</article>`;
}

// Synapse-style stage line. Every count comes from the stored report; a stage without data says so instead of faking progress.
function analysisStages(report) {
  const d = report.diagnosis, a = report.analysis, b = report.bridge, p = report.profile || {};
  const facts = d?.facts || [];
  const located = facts.filter(x => x.evidence_id).length;
  const ind = (d?.indicators || []).filter(i => i.current !== null && i.current !== undefined && i.current !== "");
  const s = a?.semantic;
  const evidence = (a?.topics || []).reduce((n, t) => n + (t.evidence?.length || 0), 0);
  const list = [
    ["read", "解析年报", report.pages ? `${esc(report.pages)} 页` : "未解析", report.pages ? "done" : "none",
      [`全文 ${esc(report.pages || 0)} 页可检索`, `识别章节 ${(p.chapters || []).length} 个`, p.audit ? `审计意见：${esc(p.audit.value)}` : "审计意见未识别"]],
    ["extract", "提取指标", d ? `${esc(d.extracted_count ?? located)} / ${esc(d.fact_count ?? facts.length)}` : "未提取", d ? "done" : "none",
      [`${located} 个数字带原文页码`, "两期数字逐项定位，缺项不填零"]],
    ["recompute", "复算核对", ind.length ? `${ind.length} 项比率` : "暂无", ind.length ? "done" : "none",
      [...ind.slice(0, 4).map(i => `${esc(i.label)}：${esc(i.previous ?? "—")} → ${esc(i.current)}${esc(i.unit || "")}`), b?.status === "balanced" ? "利润→现金：两期勾稽平衡" : "利润→现金：未通过勾稽或未找到"]],
    ["retrieve", "检索依据", s ? `${esc(s.candidate_count)} 段` : evidence ? `${evidence} 条` : "未检索", s || evidence ? "done" : "none",
      s ? [`扫描 ${esc(s.pages_scanned)} 页/段`, `采用 ${(s.disclosures || []).length} 段公司原话`, `判断依据共 ${evidence} 条`] : ["调用 AI 研判后检索正文与附注"]],
    ["judge", "形成研判", a ? esc(a.pattern || "已形成") : d ? `${esc(d.attention_count)} 项关注` : "未形成", a || d ? "done" : "none",
      a ? [a.mode === "model" ? "AI 分析师撰写 · 数字经程序校验" : "本地分析引擎撰写", ...(["watch", "positive", "neutral", "insufficient"].filter(k => a.counts?.[k]).map(k => `${({watch: "需要关注", positive: "表现积极", neutral: "基本平稳", insufficient: "数据不足"})[k]} ${a.counts[k]}`))] : ["规则信号已生成，可调用 AI 深化"]]
  ];
  return stageLine(list);
}

function stageLine(list) {
  return `<ol class="stage-line" aria-label="分析过程">${list.map(([id, name, value, st, lines], i) => `<li class="stage ${st}"><button type="button" data-stage="${id}" aria-expanded="false"><span class="stage-no">${String(i + 1).padStart(2, "0")}</span><span class="stage-name">${name}</span><b>${value}</b></button><div class="stage-facts" hidden>${lines.map(l => `<span>${l}</span>`).join("")}</div></li>`).join("")}</ol>`;
}

function reportCockpit() {
  const report = state.report;
  const period = report.interim_view;
  const p = period ? periodProfile(report) : report.profile || {};
  const t = reportTitle(report);
  const d = report.diagnosis;
  const metrics = researchMetrics(report, period ? state.research?.basis : 'total', annualOverviewKeys);
  const cards = period ? period.diagnosis || [] : d?.cards || d?.signals || [];
  const audit = p.audit;
  const auditClean = audit && audit.value === "标准的无保留意见";
  const margin = d?.indicators?.find(i => i.id === "gross_margin");
  return `<section class="cockpit view-enter">
    <header class="cockpit-head"><div class="cockpit-id"><span class="cockpit-kicker">${t.code ? `证券代码 ${esc(t.code)}` : "证券代码未识别"} · ${period ? esc(periodLabel(period)) : t.year ? `${esc(t.year)} 年度报告` : "年度未识别"}</span><h1>${esc(t.name)}</h1><p>${esc(report.name)} · ${esc(report.pages)} ${locationLabel()}</p></div>
    <div class="cockpit-badges">${period ? `${researchSwitch(report, metrics) || `<span class="audit-chip muted"><small>指标口径</small>${metrics[0].scope}</span>`}<div class="signal-score"><strong>${cards.length}</strong><span>项<br>经营诊断</span></div>` : `${audit ? `<button class="audit-chip ${auditClean ? "clean" : "warn"}" data-action="evidence" data-id="${esc(audit.evidence_id)}"><small>审计意见 · 第 ${esc(audit.page)} 页</small>${esc(audit.value)}</button>` : `<span class="audit-chip muted"><small>审计意见</small>未识别</span>`}${d ? `<div class="signal-score"><strong>${d.attention_count}</strong><span>/ ${cards.length || 6}<br>关注信号</span></div>` : ""}`}</div></header>
    ${period ? periodStages(report, cards) : analysisStages(report)}
    <div class="kpi-grid">${metrics.map(row => kpiTile(report, row)).join('')}</div>
    ${period ? `<button class="report-coordinates" data-action="research-tab" data-id="history"><span><b>看这家公司历年同期的变化</b><small>只比较同期累计收入、利润、经营现金流和毛利率，不混入单季。</small></span>${icon('arrow')}</button>` : !report.synthetic && d && t.code && t.year ? `<a class="report-coordinates" href="${esc(annualCoordinatesLink([report.id], t.year))}"><span><b>看这家公司在同期的位置</b><small>对照营收同比、经营现金流率与毛利率，点选回查年报原文。</small></span>${icon("arrow")}</a>` : ""}
    ${lensStrip(report)}
    <div class="cockpit-lower">
      <section class="signal-board"><div class="mini-head"><h3>信号雷达</h3><span>点击查看依据</span></div><div class="signal-grid">${cards.map(c => `<button class="signal ${esc(c.status || 'period-signal')}" data-action="jump-signal" data-id="${esc(c.id)}" aria-haspopup="dialog"><i></i><strong>${esc(signalNames[c.id] || c.title)}</strong><small>${period ? esc(c.scope) : signalState[c.status] || ""}</small></button>`).join("") || '<p class="subtle">尚未生成经营诊断。</p>'}</div>${margin?.current ? `<p class="signal-foot">毛利率 ${esc(margin.previous ?? "—")}% → <b>${esc(margin.current)}%</b>${margin.change_pp ? ` · ${Number(margin.change_pp) >= 0 ? "+" : ""}${esc(margin.change_pp)}pp` : ""}</p>` : ""}</section>
      <section class="disclosure-board"><div class="mini-head"><h3>经营画像</h3><span>${period ? '累计盈利 · 期末资产负债' : '原文披露比例'}</span></div>${(p.disclosures || []).length ? `<dl>${p.disclosures.map(x => `<div><dt>${esc(x.label)}<button data-action="evidence" data-id="${esc(x.evidence_id)}">p.${esc(x.page)}</button></dt><dd>${esc(Number(x.value).toLocaleString("zh-CN"))}<small>${esc(x.unit)}</small></dd>${x.unit === "%" ? `<span class="meter"><i style="--w:${Math.max(0, Math.min(100, Number(x.value))).toFixed(1)}%"></i></span>` : ""}</div>`).join("")}</dl>` : '<p class="subtle">未识别到支持的披露比例。</p>'}</section>
      <section class="chapter-board"><div class="mini-head"><h3>章节导航</h3><span>跳到 PDF 原页</span></div>${(p.chapters || []).length ? `<ol>${p.chapters.map(c => `<li><button data-action="page" data-page="${esc(c.page)}"><span>${c.prefix ? esc(c.prefix) : `第${esc(c.no)}节`}</span>${esc(c.title)}<b>${esc(c.page)}</b></button></li>`).join("")}</ol>` : '<p class="subtle">未识别到标准章节标题。</p>'}<form class="cockpit-search" data-form="fulltext">${icon("search")}<input id="cockpit-search" name="q" placeholder="全文搜索，如：存货跌价" aria-label="在财报全文中搜索"><button class="btn" type="submit">搜索</button></form></section>
    </div>
    <p class="cockpit-note">数字由本地规则自动提取并保留来源页；未经人工确认，不构成投资建议，不预测股价。</p>
  </section>`;
}

function priorInLibrary(report) {
  const t = reportTitle(report);
  if (!t.code || !t.year) return null;
  return state.reports.find(r => r.id !== report.id && reportTitle(r).code === t.code && Number(reportTitle(r).year) === Number(t.year) - 1) || null;
}

// Three "lenses" that go past the headline numbers. Each opens its own tab.
function lensStrip(report) {
  const b = report.bridge;
  const ratio = b?.status === "balanced" && Number(b.net_profit.current) > 0 ? Number(b.total.current) / Number(b.net_profit.current) : null;
  const prior = priorInLibrary(report);
  const lens = (tab, no, title, value, note, tone = "") => `<button class="lens ${tone}" data-action="open-tab" data-id="${tab}"><span class="lens-no">${no}</span><span class="lens-title">${title}</span><strong>${value}</strong><small>${note}</small><span class="lens-go" aria-hidden="true">→</span></button>`;
  if (report.interim_view) return periodLenses(report, lens);
  return `<div class="lens-strip">${[
    lens("bridge", "01", "利润 → 现金", ratio === null ? "未生成" : `${fixed(ratio)}<em>元 / 每元利润</em>`, ratio === null ? (b?.reason ? "补充资料未通过勾稽" : "未找到补充资料") : "逐项追到存货、应收、应付", ratio !== null && ratio < 0.8 ? "warn" : ""),
    lens("claim", "02", "观点验真", "输入你的观点", "拆成事实与推论，逐条对照年报"),
    lens("changes", "03", "变化账本", prior ? `${esc(reportTitle(prior).year)} → ${esc(reportTitle(report).year)}` : "缺上年年报", prior ? "信号新增 / 消退 · 增速加快 / 放缓" : "上传上一年年报后自动配对", prior ? "" : "muted")
  ].join("")}</div>`;
}

const normalizeReportQuery = value => String(value || "").normalize("NFKC").trim().toLowerCase();

function matchesSavedReport(report, query) {
  const title = reportTitle(report);
  const q = normalizeReportQuery(query);
  const initials = q.replace(/\s+/g, "");
  return !q || normalizeReportQuery(`${report.name} ${title.name} ${title.code} ${title.year}`).includes(q) ||
    (/^[a-z][a-z0-9]*$/.test(initials) && (report.search_initials || []).some(key => key.startsWith(initials)));
}

function visibleReports() {
  const list = state.reports.filter(r => {
    const status = r.interim ? "interim" : (r.diagnosis?.attention_count ?? 0) > 0 ? "attention" : r.diagnosis ? "calm" : "none";
    return matchesSavedReport(r, state.libQuery) && (state.libFilter === "all" || state.libFilter === status);
  });
  const by = {
    attention: (a, b) => (b.diagnosis?.attention_count ?? -1) - (a.diagnosis?.attention_count ?? -1),
    name: (a, b) => reportTitle(a).name.localeCompare(reportTitle(b).name, "zh-CN") || reportTitle(b).year.localeCompare(reportTitle(a).year),
    recent: () => 0
  };
  return [...list].sort(by[state.libSort] || by.recent);
}

function libraryCard(r) {
  const t = reportTitle(r);
  if (r.interim) {
    const h = r.interim.headline || {};
    const number = h.revenue == null ? null : Number(h.revenue);
    const change = value => `<b class="${periodTone(value)}">${esc(periodChange(value, "%"))}</b>`;
    return `<article class="lib-card"><div class="lib-top"><span class="lib-code">${esc(t.code || "财报")}</span><span class="lib-year">${esc(periodLabel(r.interim))}</span></div><h3><a class="report-open" href="/reports/${encodeURIComponent(r.id)}" data-action="open-report" data-id="${esc(r.id)}">${esc(t.name)}</a></h3><p class="lib-file">${esc(r.name)} · ${esc(r.pages)} ${r.source_type === "txt" ? "段" : "页"}</p><div class="lib-figures"><div><small>营业收入</small><b>${number == null ? "—" : `${fixed(number / YI)}<em>亿</em>`}</b></div><div><small>营收同比</small>${change(h.revenue_yoy)}</div><div><small>归母同比</small>${change(h.profit_yoy)}</div></div><div class="lib-signals"><span>${esc(h.basis || "报告期")}口径 · ${number == null && h.profit_yoy == null ? "指标未识别，可核对原文" : "相邻财报可配对补算环比"}</span></div><div class="lib-actions"><span class="card-read">阅读财报 ${icon("arrow")}</span><details class="card-menu"><summary aria-label="报告更多操作">···</summary><div><button type="button" class="report-delete" data-action="delete-report" data-id="${esc(r.id)}">删除报告</button></div></details></div></article>`;
  }
  const f = factMap(r);
  const rev = factValue(f.revenue), g = factGrowth(f.revenue), pg = factGrowth(f.profit);
  const signals = r.diagnosis?.signals || [];
  const picked = state.selected?.has(r.id);
  const pct = v => v === null ? "—" : `${v >= 0 ? "+" : ""}${fixed(v)}%`;
  const tone = v => v === null ? "" : v >= 0 ? "up" : "down";
  return `<article class="lib-card${picked ? " picked" : ""}"><div class="lib-top"><span class="lib-code">${t.code ? esc(t.code) : r.source_type === "txt" ? "TXT" : "PDF"}</span><span class="lib-year">${t.year ? `${esc(t.year)} 年报` : formatDate(r.created_at)}</span><label class="lib-pick" title="加入对比"><input type="checkbox" data-action="toggle-compare" data-id="${esc(r.id)}" ${picked ? "checked" : ""} ${r.diagnosis ? "" : "disabled"}><span>对比</span></label></div><h3><a class="report-open" href="/reports/${encodeURIComponent(r.id)}" data-action="open-report" data-id="${esc(r.id)}">${esc(t.name)}</a></h3><p class="lib-file">${esc(r.name)} · ${esc(r.pages)} ${r.source_type === "txt" ? "段" : "页"}</p><div class="lib-figures"><div><small>营业收入</small><b>${rev === null ? "—" : `${fixed(rev / YI)}<em>亿</em>`}</b></div><div><small>营收同比</small><b class="${tone(g)}">${pct(g)}</b></div><div><small>归母同比</small><b class="${tone(pg)}">${pct(pg)}</b></div></div>${r.bridge?.status === "balanced" && Number(r.bridge.net_profit.current) > 0 ? `<div class="lib-cash"><small>每元利润 → 经营现金</small><b>${fixed(Number(r.bridge.total.current) / Number(r.bridge.net_profit.current))}</b></div>` : ""}<div class="lib-signals" aria-label="六项诊断状态">${signals.length ? signals.map(s => `<i class="${esc(s.status)}" title="${esc(signalNames[s.id] || s.title)}：${signalState[s.status] || ""}"></i>`).join("") : "<span>未生成诊断</span>"}<span>${r.diagnosis ? `${r.diagnosis.attention_count} 项关注` : ""}</span></div><div class="lib-actions"><span class="card-read">阅读报告 ${icon("arrow")}</span><details class="card-menu"><summary aria-label="报告更多操作">···</summary><div><button type="button" class="report-delete" data-action="delete-report" data-id="${esc(r.id)}">删除报告</button></div></details></div></article>`;
}

function libraryGrid() {
  const list = visibleReports();
  return list.length ? `<div class="lib-grid">${list.map(libraryCard).join("")}</div>` : `<div class="empty">${icon("file")}${state.reports.length ? "没有符合条件的报告。" : "还没有报告，上传一份财报开始分析。"}</div>`;
}

function compareTray() {
  const n = state.selected?.size || 0;
  if (!n) return "";
  return `<div class="compare-tray" role="region" aria-label="对比选择"><span><b>${n}</b> / 4 份已选</span><button class="btn" data-action="clear-compare">清空</button><button class="btn btn-orange" data-action="run-compare" ${n < 2 ? "disabled" : ""}>${n < 2 ? "再选一份" : "并排对比"} ${icon("arrow")}</button></div>`;
}

function compareView() {
  const c = state.compare;
  if (!c) return `<section class="compare-empty"><div class="comparison-preview" aria-label="对比布局示意，非真实报告数据"><div class="preview-caption">对比结果预览 · 示意</div><div class="preview-cols"><span>指标 / 年度</span><b>报告 A</b><b>报告 B</b></div>${["营业收入", "归母净利润", "经营现金流"].map((label,i) => `<div class="preview-cols"><span>${label}</span><i style="--bar:${[75,58,36][i]}%"></i><i style="--bar:${[62,78,68][i]}%"></i></div>`).join("")}</div><div class="eyebrow">并排对比</div><h1>让差异，一目了然。</h1><p>${state.compareNotice ? esc(state.compareNotice) : '选择 2–4 份年报，在同一张表里对照收入、利润与现金。'}</p><button class="btn btn-primary" data-view="library" data-library="saved">去资料库选择 ${icon("arrow")}</button><small>支持同公司跨年、不同公司同期对照</small></section>`;
  const cell = (v, row) => {
    if (!v) return `<td class="na">未提取</td>`;
    const n = Number(v.value);
    const max = Math.max(...row.values.filter(Boolean).map(x => Math.abs(Number(x.value)))) || 1;
    const tone = /growth/.test(row.id) ? (n >= 0 ? " up" : " down") : "";
    return `<td class="${tone}"><span class="cmp-num">${esc(row.unit === "人" ? n.toLocaleString("zh-CN") : fixed(n))}</span>${row.unit !== "人" ? `<span class="cmp-bar"><i style="--w:${Math.max(3, Math.abs(n) / max * 100).toFixed(1)}%"></i></span>` : ""}${v.page ? `<small>p.${esc(v.page)}</small>` : ""}</td>`;
  };
  const compareYear = c.reports.every(report => report.year === c.reports[0].year) ? c.reports[0].year : "";
  return `<div class="compare-page view-enter"><div class="subpage-heading"><div class="eyebrow"><i></i>并排对比</div><h1>同一把尺子，看多份年报。</h1><p>${esc(c.notice)}</p></div><div class="compare-actions"><button class="btn" data-view="library" data-library="saved">返回资料库</button><a class="btn" href="${esc(annualCoordinatesLink(c.reports.map(report => report.id), compareYear))}">在经营坐标中定位 ${icon("arrow")}</a><button class="btn" data-action="print">${icon("download")}打印 / 存为 PDF</button></div><div class="table-scroll compare-scroll" role="region" aria-label="财报对比表，可横向滚动" tabindex="0"><table class="compare-table"><thead><tr><th scope="col">指标</th>${c.reports.map(r => `<th scope="col"><button data-action="open-report" data-id="${esc(r.id)}"><b>${esc(r.name)}</b><small>${esc(r.year || "年度未识别")} · ${r.attention_count ?? "—"} 项关注</small></button></th>`).join("")}</tr></thead><tbody>${c.rows.map(row => `<tr><th scope="row">${esc(row.label)}<small>${esc(row.unit)}</small></th>${row.values.map(v => cell(v, row)).join("")}</tr>`).join("")}</tbody></table></div></div>`;
}
