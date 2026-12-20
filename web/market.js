"use strict";

const officialPdf = url => /^https:\/\/static\.cninfo\.com\.cn\/finalpage\/\d{4}-\d{2}-\d{2}\/\d+\.pdf$/i.test(url || "") ? esc(url) : "";
const marketLink = (url, label = "公告原文") => officialPdf(url) ? `<a class="btn" href="${officialPdf(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>` : "";

async function marketApi(path, options) {
  try {
    const response = await fetch(`/api/market/${path}`, options);
    if (response.status === 401 || response.status === 403) throw Object.assign(new Error("访问验证已失效，请重新登录后重试。"), {userSafe: true});
    if (response.status === 428) throw Object.assign(new Error("请刷新页面以启动访客工作台，再试一次。"), {userSafe: true});
    const body = await response.json();
    if (response.ok) return body;
    if (typeof body.detail === "string") throw Object.assign(new Error(body.detail), {userSafe: true});
    throw new Error("Market API response not usable");
  } catch (error) {
    console.error(error);
    if (error.userSafe) throw error;
    throw new Error(options?.method === "POST" ? "暂未取得导入结果。请重新查询，确认是否已保存。" : "查询暂不可用，请稍后重试。");
  }
}

const marketRequests = new WeakMap();
async function marketInto(node, action, loading = '正在向巨潮资讯查询…') {
  if (!node) return;
  const token = {};
  marketRequests.set(node, token);
  const current = () => node.isConnected && marketRequests.get(node) === token;
  node.textContent = loading;
  try { const content = await action(); if (current()) node.innerHTML = content; }
  catch (error) { console.error(error); if (current()) node.textContent = error.message; }
}

const catalogFilters = { q: "", year: "", board: "", kind: "all", page: 1 };
const catalogYears = Array.from({length: Math.max(3, new Date().getFullYear() - 2022)}, (_, i) => 2023 + i).reverse();
const catalogKinds = {all: "全部类型", annual: "年报", quarter: "全部季报", q1: "一季报", h1: "半年报", q3: "三季报"};
const boardLabels = {sh: "上交所", sz: "深交所", bj: "北交所"};

function catalogView() {
  const option = (value, label, current) => `<option value="${esc(value)}" ${String(value) === current ? "selected" : ""}>${esc(label)}</option>`;
  return `<section class="catalog-view" aria-label="全市场财报"><div class="market-entry"><div><span class="ledger-kicker">巨潮资讯 · 官方披露</span><h2>全市场财报</h2><p>沪、深、北交易所 · 年报、一季报、半年报、三季报 · 可阅读官方原件或导入分析。</p></div><button class="btn" data-action="market-search">按公司查年报与风险公告 ${icon("arrow")}</button></div><form class="market-search catalog-search" data-form="catalog"><input type="search" name="q" maxlength="40" value="${esc(catalogFilters.q)}" placeholder="搜索简称、首字母（如 zjxc）或证券代码" aria-label="公司简称、首字母或证券代码"><select name="kind" aria-label="报告类型">${Object.entries(catalogKinds).map(([key, name]) => option(key, name, catalogFilters.kind)).join("")}</select><select name="year" aria-label="报告年度">${option("", "全部年度", catalogFilters.year)}${catalogYears.map(y => option(y, `${y} 年`, catalogFilters.year)).join("")}</select><select name="board" aria-label="交易所">${option("", "全部交易所", catalogFilters.board)}${Object.entries(boardLabels).map(([key, name]) => option(key, name, catalogFilters.board)).join("")}</select><button class="btn btn-primary">筛选</button></form><div id="catalog-results" aria-live="polite"></div></section>`;
}

function catalogImportButton(row, label = "导入并分析", action = "market-import") {
  return `<button class="btn" data-action="${action}" data-id="${esc(row.code)}" data-year="${esc(row.year)}" data-kind="${esc(row.kind || "annual")}" data-disclosure="${esc(row.id)}">${esc(label)}</button>`;
}

function verifyCatalog(data, kind) {
  if (!data || !Array.isArray(data.rows)) throw new Error("查询结果暂不可用，请稍后重试。");
  const allowed = kind === "all" ? ["annual", "q1", "h1", "q3"] : kind === "quarter" ? ["q1", "q3"] : [kind];
  if ((data.kind != null && data.kind !== kind) || data.rows.some(row => !allowed.includes(row.kind))) {
    throw new Error("返回的财报类型与筛选不匹配，请刷新页面或更新服务版本后重试。");
  }
  if (data.kind !== kind) throw new Error("当前服务版本尚不支持此筛选，请更新本地或分享服务后重试。");
  return data;
}

function catalogResults(data) {
  const last = Math.max(1, Math.ceil(data.total / data.page_size));
  const sourceNote = data.complete ? "已扫描本期披露目录" : "披露目录同步未核全，以下为已收录结果";
  const counts = Object.entries(data.counts).reverse().map(([y, count]) => `${y} 年 ${Number(count).toLocaleString("zh-CN")} 份`).join(" · ");
  return `<div class="catalog-tally"><strong>${esc(catalogKinds[data.kind] || "符合筛选")} · ${Number(data.total).toLocaleString("zh-CN")} 份</strong><span>${esc(counts)}</span><small>${sourceNote}${data.updated_at ? ` · 最近同步 ${esc(data.updated_at.slice(0, 10))}` : ""}。目录收录不等于已下载分析。</small></div><p id="market-import-status" role="status"></p>${data.rows.length ? `<div class="catalog-list">${data.rows.map(r => `<article class="market-row catalog-row" data-kind="${esc(r.kind)}"><div><div class="catalog-company"><span class="lib-code">${esc(r.code)}</span><strong>${esc(r.name)}</strong></div><small>${esc(r.year)} 年${esc(catalogKinds[r.kind || "annual"])} · ${esc(boardLabels[r.board])} · ${esc(r.date)} 披露</small></div><div class="market-actions">${marketLink(r.url, "官方原文")}${typeof trackingButton === "function" ? trackingButton(r.code, r.name) : ""}${r.report_id ? `<button class="btn btn-primary" data-action="market-open" data-id="${esc(r.report_id)}">打开分析</button>` : catalogImportButton(r)}</div></article>`).join("")}</div>` : `<p class="subtle">没有找到符合筛选的财报。可换个简称、证券代码或报告类型再试。</p>`}<nav class="catalog-pager" aria-label="财报目录分页"><button class="btn" data-action="catalog-page" data-id="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""}>上一页</button><span>第 ${esc(data.page)} / ${esc(last)} 页</span><button class="btn" data-action="catalog-page" data-id="${data.page + 1}" ${data.page >= last ? "disabled" : ""}>下一页</button></nav>`;
}

function loadCatalog(page = catalogFilters.page) {
  catalogFilters.page = page;
  const filters = {...catalogFilters};
  return marketInto($("#catalog-results"), async () => catalogResults(verifyCatalog(await marketApi(`catalog?${new URLSearchParams(filters)}`), filters.kind)));
}

function applyCatalogForm(form) {
  const {q, year, board, kind} = form.elements;
  Object.assign(catalogFilters, {q: q.value.trim(), year: year.value, board: board.value, kind: kind.value});
  return loadCatalog(1);
}

function marketDialog() {
  openModal("查找 A 股年报", `<div class="modal-body market-body"><p>检索沪、深、北交易所证券在巨潮资讯披露的 2023–2025 年年报全文，也支持公司简称拼音首字母。</p><form class="market-search" data-form="market"><input name="q" type="search" maxlength="40" required placeholder="例如 600519、贵州茅台或 gzmt" aria-label="证券代码、简称或拼音首字母"><button class="btn btn-primary">查找</button></form><div id="market-matches" aria-live="polite"></div><div id="market-detail" aria-live="polite"></div></div>`);
}

function marketSearch(q, page = 1) {
  const matches = $("#market-matches");
  const detail = $("#market-detail");
  marketRequests.delete(detail); detail.replaceChildren();
  return marketInto(matches, async () => {
    const found = await marketApi(`stocks?${new URLSearchParams({q, page})}`);
    const last = Math.ceil(found.matches / found.page_size);
    const step = (label, to, disabled) => `<button class="btn" data-action="market-search-page" data-query="${esc(q)}" data-id="${to}" ${disabled ? 'disabled' : ''}>${label}</button>`;
    return found.entries.length ? `<p class="subtle">匹配 ${esc(found.matches)} 条证券记录（含历史及已退市代码）。</p><div class="market-actions">${found.entries.map(item => `<button class="btn" data-action="market-company" data-id="${esc(item.code)}">${esc(item.name)} · ${esc(item.code)}</button>`).join("")}</div>${last > 1 ? `<nav class="catalog-pager" aria-label="证券搜索分页">${step('上一页', page - 1, page <= 1)}<span>第 ${page} / ${last} 页</span>${step('下一页', page + 1, page >= last)}</nav>` : ''}` : `<p>未找到匹配证券，请检查简称、代码或拼音首字母。</p>`;
  });
}

function marketCompany(code) {
  return marketInto($("#market-detail"), async () => {
    const data = await marketApi(`${encodeURIComponent(code)}/annual`);
    return `<section class="market-results"><header><h3>${esc(data.name)} · ${esc(code)}</h3><button class="btn" data-action="market-risk" data-id="${esc(code)}">查 ST / 退市公告</button></header>${data.years.slice().reverse().map(year => {
      const row = data.reports.find(r => r.year === year);
      const existing = row?.report_id;
      return `<div class="market-row"><div><b>${esc(year)} 年度报告</b><small>${row ? `${esc(row.date)} 披露 · ${esc(row.title)}` : data.complete ? "本次未检索到年报全文" : "公告分页不完整，暂不能确认是否披露"}</small></div><div class="market-actions">${row ? marketLink(row.url, "查看原文") + (existing ? `<button class="btn" data-action="market-open" data-id="${esc(existing)}">打开库中报告</button>` : `<button class="btn btn-orange" data-action="market-import" data-id="${esc(code)}" data-year="${esc(year)}" data-disclosure="${esc(row.id)}">导入并分析</button>`) : ""}</div></div>`;
    }).join("")}<p id="market-import-status" role="status"></p><div id="market-notices" aria-live="polite"></div></section>`;
  });
}

function companyOverview(report, status = "") {
  if (report.synthetic) return '';
  const brief = report.company_brief || {};
  const fields = [['industry', '所属行业'], ['business', '主营业务'], ['competition', '竞争优势 · 公司自述']];
  const lookup = /^\d{6}$/.test(report.listing_risk?.code || '') && fields.some(([key]) => !brief[key]);
  const messages = {loading: '正在查找同公司财报和公开公司资料…', unavailable: '部分来源暂不可用，未补填未经核实的信息。'};
  return `<section class="market-entry company-overview" id="company-overview"><div class="mini-head"><h2>公司简介</h2><span>财报优先 · 公开资料补充</span></div><dl>${fields.map(([key, label]) => {
    const f = brief[key];
    const pdf = f?.url && officialPdf(f.url);
    const publicLink = /^https:\/\/emweb\.securities\.eastmoney\.com\/PC_HSF10\/CompanySurvey\/Index\?type=web&code=(?:SZ|SH|BJ)\d{6}$/.test(f?.url || '');
    const source = pdf ? `<a class="evidence-tag" href="${pdf}#page=${encodeURIComponent(f.page)}" target="_blank" rel="noopener noreferrer">${esc(f.period)} · 原件第 ${esc(f.page)} 页 ↗</a>` : publicLink ? `<a class="evidence-tag" href="${esc(f.url)}" target="_blank" rel="noopener noreferrer">${esc(f.source_label)} ↗</a>` : f?.evidence_id ? periodSources([{...f, report_id: f.report_id || report.id}], f.period || '本期财报') : '';
    const fieldLabel = key === 'competition' && publicLink ? '竞争优势 · 公开资料' : label;
    return `<div><dt>${fieldLabel}</dt><dd>${f ? `${esc(f.value)}<div>${source}</div>` : status === 'loading' ? '补查中…' : '未找到可核实的资料'}</dd></div>`;
  }).join('')}</dl>${(status === 'unavailable' || (lookup && status === 'loading')) ? `<p class="subtle" role="status">${messages[status]}</p>` : ''}</section>`;
}

const companyLookups = new WeakMap();
async function loadCompanyOverview() {
  const report = state.report;
  let node = $('#company-overview');
  if (!node || !/^\d{6}$/.test(report?.listing_risk?.code || '') || Object.keys(report.company_brief || {}).length >= 3) return;
  node.outerHTML = companyOverview(report, 'loading');
  node = $('#company-overview');
  const set = status => { if (node?.isConnected && state.report === report) node.outerHTML = companyOverview(report, status); };
  if (!companyLookups.has(report)) companyLookups.set(report, api(`/api/reports/${encodeURIComponent(report.id)}/company-brief`));
  try {
    const result = await companyLookups.get(report);
    report.company_brief = {...result.fields, ...report.company_brief};
    set(result.status);
  } catch {
    set('unavailable');
  }
}

function listingRiskPanel(report) {
  const risk = report.listing_risk;
  if (!risk || report.synthetic) return "";
  const code = /^\d{6}$/.test(risk.code || '') && risk.code;
  const narrative = {signals_found: '发现以下财务关注信号；它们不是 ST／退市结论。',
    no_signal_in_checked_fields: '已核对项目未发现设定的财务信号，不代表没有上市风险。', insufficient: '可核对的财务取数不足，不能作财务初筛。'};
  const list = items => `<ul class="market-facts">${items.map(s => `<li><div><b>${esc(s.label)}</b><span>${esc(s.unit ? pretty(s.value) : s.value)} ${esc(s.unit || '')}</span></div><button class="evidence-tag" data-action="evidence" data-id="${esc(s.evidence_id)}">第 ${esc(s.page)} ${locationLabel()} · 查看原文</button></li>`).join('')}</ul>`;
  return `<section class="market-risk" id="listing-risk"><header><div><span class="ledger-kicker">交易所条款 · 逐项对照</span><h3>ST / 退市风险核查</h3></div></header><div id="report-listing-rules" aria-busy="${!!code}">${code ? '<p role="status">正在获取官方年报和已收盘行情，逐项对照交易所规则…</p>' : '<p>未识别证券代码，不能匹配上市规则。</p>'}</div><details class="listing-extra"><summary>${esc(risk.period)} · 本期财务信号（不等同于触发条款）</summary><p>${esc(narrative[risk.financial_status] || '')}</p>${risk.signals.length ? list(risk.signals) : ''}${risk.checked.length ? `<details><summary>查看已核对指标与出处</summary>${list(risk.checked)}</details>` : ''}</details>${code ? `<details class="listing-extra"><summary>官方公告时间线（辅助证据）</summary><button class="btn" data-action="market-risk" data-id="${code}">查官方公告 ${icon('arrow')}</button><div id="report-market-notices" aria-live="polite"></div></details>` : ''}</section>`;
}

function listingSource(source) {
  const pdf = officialPdf(source.url);
  const page = Number.isInteger(source.page) && source.page > 0 && source.page;
  const trusted = /^https:\/\/(?:gu\.qq\.com\/sz\d{6}\/gp|data\.eastmoney\.com\/gzfx\/detail\/\d{6}\.html)$/.test(source.url || '');
  const url = pdf || (trusted && esc(source.url));
  return url ? `<a class="evidence-tag" href="${url}${pdf && page ? `#page=${page}` : ''}" target="_blank" rel="noopener noreferrer">${esc(source.label)}${pdf && page ? ` · 原件第 ${page} 页` : ''} ↗</a>` : '';
}

function listingRulesMarkup(result) {
  if (result.status !== 'checked') {
    return `<p role="status">${esc(result.notice)}</p>${result.status === 'unsupported' ? '' : '<button class="btn" data-action="listing-retry">重试核查</button>'}`;
  }
  const labels = {met: '触及', not_met: '未触及', unknown: '证据不足'};
  const tally = items => Object.entries(labels).map(([key, label]) => [key, `${label} ${items.filter(c => c.status === key).length} 项`]);
  const groups = [...new Set(result.checks.map(c => c.group))];
  const rule = result.rule_url === 'https://www.szse.cn/lawrules/rule/stock/t20260424_620193.html' ? `<a class="evidence-tag" href="${result.rule_url}" target="_blank" rel="noopener noreferrer">深交所主板规则（2026 年修订）↗</a>` : '';
  const counts = items => tally(items).map(([key, label]) => `<span class="listing-badge" data-status="${key}">${label}</span>`).join('');
  return `<p class="listing-context">核查日 ${esc(result.as_of)} · 年度原件 ${esc(result.annual?.year || '未核实')} · 行情截至 ${esc(result.quote_as_of || '未核实')}　${rule}</p>${result.annual_note ? `<p>${esc(result.annual_note)}</p>` : ''}
    <div class="listing-tally">${counts(result.checks)}</div><p role="status">${esc(result.notice)}</p>
    <div class="listing-groups">${groups.map(group => {
      const checks = result.checks.filter(c => c.group === group).sort((a, b) => (a.status === 'unknown') - (b.status === 'unknown') || (b.status === 'met') - (a.status === 'met'));
      const open = checks.some(c => c.status === 'met') || group === groups[0];
      return `<details class="listing-group"${open ? ' open' : ''}><summary><strong>${esc(group)}</strong><span class="listing-tally">${counts(checks)}</span></summary><ul>${checks.map(c => {
        const status = Object.hasOwn(labels, c.status) ? c.status : 'unknown';
        const sources = [...new Map(c.sources.map(s => [`${s.url}#${s.page || ''}`, s])).values()];
        return `<li><div class="listing-row-head"><b>${esc(c.title)}</b><span class="listing-badge" data-status="${status}">${labels[status]}</span></div><p class="listing-article">第 ${esc(c.article)} 条</p><dl><div><dt>触发条件</dt><dd>${esc(c.condition)}</dd></div><div><dt>本次核查</dt><dd>${esc(c.detail)}</dd></div></dl>${sources.length ? `<div class="listing-sources">${sources.map(listingSource).join('')}</div>` : ''}</li>`;
      }).join('')}</ul></details>`;
    }).join('')}</div>`;
}

const listingLookups = new WeakMap();
async function loadReportRisk(retry = false) {
  const report = state.report, node = $('#report-listing-rules');
  if (!node || !/^\d{6}$/.test(report?.listing_risk?.code || '')) return;
  if (retry) {
    listingLookups.delete(report);
    node.innerHTML = '<p role="status">正在重新核查…</p>';
    node.setAttribute('aria-busy', 'true');
  }
  if (!listingLookups.has(report)) listingLookups.set(report, api(`/api/reports/${encodeURIComponent(report.id)}/listing-rules`));
  const request = listingLookups.get(report);
  const result = await request.catch(() => ({status: 'unavailable', notice: '规则核查暂不可用，未给出触发结论。'}));
  if (state.report !== report || !node.isConnected || listingLookups.get(report) !== request) return;
  node.innerHTML = listingRulesMarkup(result);
  node.setAttribute('aria-busy', 'false');
}

function marketRisk(code, button) {
  const node = $(button.closest(".market-risk") ? "#report-market-notices" : "#market-notices");
  return marketInto(node, async () => {
    const r = await marketApi(`${encodeURIComponent(code)}/risk`);
    const scopes = {queried: "已查询", partial: "结果不完整", unavailable: "查询失败"};
    const evidence = e => `<small>${esc(e.date)} · ${esc(e.title)}</small>${marketLink(e.url)}`;
    const summaries = [['st', 'ST／*ST 公告'], ['delisting', '终止上市公告']].map(([key, title]) => {
      const c = r.assessment?.[key];
      return `<div><b>${title}</b><span>${esc(c?.label || '公告结论暂不可用')}</span>${c?.event ? evidence(c.event) : ''}${c?.newer_warning ? `<span>另有更新的风险提示</span>${evidence(c.newer_warning)}` : ''}</div>`;
    }).join('');
    return `<div class="market-notices"><p>巨潮资讯 · ${esc(r.from)} 至 ${esc(r.as_of)} · ${r.coverage.map(c => `${esc(c.keyword)}：${esc(scopes[c.status])}`).join('；')}</p><div class="market-risk-grid">${summaries}</div>${r.events.length ? `<details><summary>查看公告时间线（${r.events.length}/${r.total_events}）</summary>${r.events.map(e => `<div class="market-row"><div><b>${esc(e.label)}</b><small>${esc(e.date)} · ${esc(e.title)}</small></div>${marketLink(e.url)}</div>`).join('')}</details>` : ''}<p class="subtle">${esc(r.notice)}</p></div>`;
  });
}

async function openMarketReport(id) {
  const report = await api(`/api/reports/${encodeURIComponent(id)}`);
  state.report = report; resetLens();
  state.search = ""; state.filter = "all";
  if (modal.open) modal.close();
  setView("workspace");
}

function importMarketFiling({code, year, kind, id}) {
  const route = kind && kind !== "annual" ? "interim" : `${encodeURIComponent(code)}/annual/${encodeURIComponent(year)}`;
  return marketApi(route, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id})});
}

async function marketImport(button, returnTo = null) {
  const {id, year, kind, disclosure} = button.dataset;
  const status = $("#market-import-status", modal.open ? modal : document);
  await task("正在下载官方财报并解析原文…", async () => {
    let data;
    try {
      data = await importMarketFiling({code: id, year, kind, id: disclosure});
    } catch (error) {
      console.error(error);
      if (status?.isConnected) status.textContent = error.message;
      toast(error.message, true);
      return;
    }
    await refreshReports(); await openMarketReport(returnTo || data.id);
    toast(returnTo ? "已补齐该期原件，并重新核对可比数据。" : data.created ? "已导入官方财报并生成本地分析。" : "已打开先前导入的报告。");
  });
}
