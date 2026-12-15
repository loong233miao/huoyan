"use strict";

const trackingKey = 'huoyan-watchlist-v1';
const trackingNames = {revenue: '营业收入', profit: '归母净利润', margin: '毛利率', cash: '经营现金流净额'};
const trackingCatalog = new Map();
let trackingQuery = 0;

function getTracking() {
  try {
    const list = JSON.parse(localStorage.getItem(trackingKey) || '[]');
    return Array.isArray(list) ? list.filter(x => /^\d{6}$/.test(x?.code) && Array.isArray(x.metrics)) : [];
  } catch { return []; }
}

function saveTracking(code, name, metrics, question, remove = false) {
  if (!/^\d{6}$/.test(code)) throw new Error('只支持已确认证券代码的公司。');
  const list = getTracking();
  const listWithout = list.filter(x => x.code !== code);
  if (!remove) {
    const selected = [...new Set(metrics.filter(m => Object.hasOwn(trackingNames, m)))];
    if (!selected.length) throw new Error('至少勾选一个要跟踪的指标。');
    if (listWithout.length >= 12) throw new Error('最多关注 12 家公司。');
    listWithout.unshift({code, name: String(name).slice(0, 60), metrics: selected, question: String(question).trim().slice(0, 300)});
  }
  localStorage.setItem(trackingKey, JSON.stringify(listWithout));
}

const trackingOrder = {q1: 1, h1: 2, q3: 3, annual: 4};
const trackingPeriod = row => Number(row.year) * 4 + trackingOrder[row.kind];
function latestTrackingDisclosure(rows) {
  return rows.filter(row => Object.hasOwn(trackingOrder, row.kind) && Number.isInteger(Number(row.year)))
    .sort((a, b) => trackingPeriod(b) - trackingPeriod(a) || String(b.date).localeCompare(String(a.date)))[0];
}

function trackedMetrics(report, preferences) {
  if (!report) return [];
  const item = report.interim;
  const scope = item ? ({1: '一季度', 2: '半年累计', 3: '年初至三季度末'}[item.quarter] || '年初至报告期末') : '全年';
  const n = x => x == null || x === '' || !Number.isFinite(Number(x)) ? null : Number(x);
  const trim = x => Number.isFinite(x) ? Math.round(x * 100) / 100 : null;
  const yoy = (a, b) => a != null && b > 0 ? trim((a / b - 1) * 100) : null;
  const margins = (p, r) => p != null && r > 0 ? (1 - p / r) * 100 : null;
  const annual = !item && Object.fromEntries((report.diagnosis?.facts || []).map(row => [row.id, row]));
  return preferences.filter(key => Object.hasOwn(trackingNames, key)).map(key => {
    let value, change;
    if (item && key === 'margin') {
      const r = item.tracking?.revenue || {}, c = item.tracking?.cost || {};
      const current = margins(n(c.value), n(r.value)), prior = margins(n(c.previous), n(r.previous));
      value = current == null ? null : trim(current);
      change = item.risky || current == null || prior == null ? null : trim(current - prior);
    } else if (item) {
      const fact = item.tracking?.[key === 'cash' ? 'cashflow' : key] || {};
      value = n(fact.value); change = n(fact.yoy) ?? (item.risky || fact.yoy_na ? null : yoy(value, n(fact.previous)));
    } else if (key === 'margin') {
      const row = report.diagnosis?.indicators?.find(x => x.id === 'gross_margin');
      value = n(row?.current); change = n(row?.change_pp);
    } else {
      const row = annual[key === 'cash' ? 'cashflow' : key];
      value = factValue(row); change = trim(factGrowth(row) ?? NaN);
    }
    return {value, change, scope, label: trackingNames[key], unit: key === 'margin' ? '%' : '元'};
  });
}

function trackingReport(item) {
  const candidates = state.reports.filter(r => reportTitle(r).code === item.code).map(r => {
    const kind = r.interim ? ({1: 'q1', 2: 'h1', 3: 'q3'}[r.interim.quarter]) : 'annual';
    return {kind, year: Number(reportTitle(r).year), date: r.disclosure?.date || r.created_at, report: r};
  });
  return latestTrackingDisclosure(candidates);
}

function trackingButton(code, name, text = '关注公司') {
  return /^\d{6}$/.test(code || '') ? `<button type="button" class="btn" data-action="tracking-edit" data-id="${esc(code)}" data-company="${esc(name)}">${esc(getTracking().some(x => x.code === code) ? '编辑关注' : text)}</button>` : '';
}

function trackingEmpty() {
  const recent = new Map();
  for (const report of state.reports) {
    if (report.synthetic) continue;
    const {code, name} = reportTitle(report);
    if (/^\d{6}$/.test(code) && name && !recent.has(code)) recent.set(code, name);
    if (recent.size === 6) break;
  }
  return `<div class="tracking-empty"><h2>还没有关注公司</h2>
    <p>${recent.size ? '从最近入库的公司中选一家，勾选要跟踪的指标，写下想在下一期核查的问题。' : '去全市场财报搜索公司，点击「关注公司」，选择你想跟踪的指标。'}</p>
    ${[...recent].map(([code, name]) => `<div class="track-suggestion"><strong>${esc(name)} <small>${esc(code)}</small></strong>${trackingButton(code, name, '关注')}</div>`).join('')}</div>`;
}

function trackingPanel() {
  const list = getTracking();
  const kinds = {annual: '年报', q1: '一季报', h1: '半年报', q3: '三季报'};
  const period = row => `${row.year} 年${kinds[row.kind]}`;
  return `<section class="tracking-panel" id="tracking-panel"><div class="rs-line"><h1>我的跟踪</h1><button class="btn btn-primary" data-view="library" data-library="market">去全市场找公司</button></div>
    <p class="subtle">${list.length ? `已关注 ${list.length} 家公司 · ` : ''}关注与笔记仅保存在当前浏览器。</p>${list.length ? `<div class="period-drivers">${list.map(x => {
    const latest = trackingCatalog.get(x.code), saved = trackingReport(x);
    const candidate = latest && latest !== 'error' && !latest.report_id;
    const newer = candidate && (!saved || trackingPeriod(latest) > trackingPeriod(saved));
    const revision = candidate && saved && trackingPeriod(latest) === trackingPeriod(saved)
      && saved.report.disclosure?.id && String(latest.id) !== String(saved.report.disclosure.id)
      && latest.date >= saved.report.disclosure.date;
    const facts = trackedMetrics(saved?.report, x.metrics);
    return `<article class="period-driver track-card"><div class="mini-head"><h3>${esc(x.name)} <small>${esc(x.code)}</small></h3>${trackingButton(x.code,x.name)}</div><p class="track-latest">${latest === 'error' ? '公告查询暂不可用' : latest ? `目录最新：${esc(period(latest))} · ${esc(latest.date)}` : latest === null ? '目录暂未找到公告' : '正在检查最新公告…'}${revision ? ' · 新版尚未入库' : newer ? ' · 尚未入库' : ''}</p>${latest && latest !== 'error' && typeof marketLink === 'function' ? marketLink(latest.url, '最新官方原文') : ''}${saved ? `<p><b>已入库：${esc(period(saved))}</b></p>${facts.map(f => `<div class="period-driver-fact"><span>${esc(f.label)} · ${esc(f.scope)}</span><div><strong>${f.value == null ? '未识别' : esc(periodShortValue(f.value, f.unit))}</strong>${f.change == null ? '' : ` · 同比 ${periodDelta(f.change, f.unit === '%' ? ' 个百分点' : '%')}`}</div></div>`).join('')}<p><a class="btn" data-action="open-report" data-id="${esc(saved.report.id)}" href="/reports/${encodeURIComponent(saved.report.id)}">查看报告与依据 ↗</a></p>` : '<p>导入该公司的财报后，这里会列出所选指标及可比变化。</p>'}${x.question ? `<p class="track-question"><b>下期要核查：</b>${esc(x.question)}</p>` : ''}<button class="btn" data-action="tracking-catalog" data-id="${esc(x.code)}">查该公司财报</button></article>`;
  }).join('')}</div>` : trackingEmpty()}</section>`;
}

function editTracking(code, name, suggestion = '') {
  const saved = getTracking().find(x => x.code === code);
  const metrics = saved?.metrics || ['revenue', 'margin', 'cash'];
  const hint = saved?.question && suggestion && saved.question !== suggestion ? `<p class="subtle">火眼建议（未改动原笔记）：${esc(suggestion)}</p>` : '';
  openModal('关注公司 · ' + (saved?.name || name), `<form data-form="tracking" class="modal-body" data-code="${esc(code)}" data-company="${esc(saved?.name || name)}"><fieldset class="tracking-checks"><legend>优先跟踪的指标</legend>${Object.entries(trackingNames).map(([key,label]) => `<label><input type="checkbox" name="metric" value="${key}" ${metrics.includes(key) ? 'checked' : ''}>${esc(label)}</label>`).join('')}</fieldset>
    ${hint}<label class="tracking-note">希望下期核查的问题<textarea name="question" rows="3" maxlength="300" placeholder="例如：现金流改善是因为回款，还是付款延后？">${esc(saved?.question || suggestion)}</textarea></label>
    <p class="subtle">保存在当前浏览器，不上传笔记。</p><div class="market-actions"><button type="submit" class="btn btn-primary">保存关注</button>${saved ? `<button type="button" class="btn" data-action="tracking-remove" data-id="${esc(code)}">取消关注</button>` : ''}</div></form>`);
}

function rerenderTracking() {
  const node = $('#tracking-panel');
  if (node) node.outerHTML = trackingPanel();
}

async function refreshTracking() {
  const list = getTracking();
  if (!list.length) return;
  const request = ++trackingQuery;
  await Promise.all(list.map(async x => {
    try {
      const rows = verifyCatalog(await marketApi(`catalog?q=${encodeURIComponent(x.code)}&kind=all`), 'all').rows;
      if (request === trackingQuery) trackingCatalog.set(x.code, latestTrackingDisclosure(rows.filter(row => row.code === x.code || row.disclosed_code === x.code)) || null);
    } catch { if (request === trackingQuery) trackingCatalog.set(x.code, 'error'); }
  }));
  if (request === trackingQuery) rerenderTracking();
}
