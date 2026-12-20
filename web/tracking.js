"use strict";

const trackingKey = 'huoyan-watchlist-v1';
const trackingNames = {revenue: '营业收入', profit: '归母净利润', margin: '毛利率', cash: '经营现金流净额', inventory: '存货', receivables: '应收账款'};
const trackingOrder = {q1: 1, h1: 2, q3: 3, annual: 4};
const trackingKinds = {annual: '年报', q1: '一季报', h1: '半年报', q3: '三季报'};
const trackingPeriod = row => Number(row.year) * 4 + trackingOrder[row.kind];
const trackingLabel = row => `${row.year} 年${trackingKinds[row.kind]}`;
const trackingCatalog = new Map();
const trackingRules = {
  inventory: ['库存消化', '存货增速不高于营收', '存货增速更快（对比营收）', '对照实物销量、库存量和减值，区分备货与积压。'],
  receivables: ['回款压力', '应收增速不高于营收', '应收增速超过营收', '看账龄、票据和期后收款，排除结算时点影响。'],
  profit: ['盈利持续性', '归母利润增速不低于营收', '归母利润增速落后于营收', '拆开毛利率、费用和非经常损益，不能仅凭增速判断议价权。'],
  margin: ['毛利空间', '毛利率同比持平或上升', '毛利率下降', '分产品核对售价、单位成本和销售结构。'],
  cash: ['现金跟进', '经营现金流增速不低于营收', '经营现金流增速落后于营收', '拆开客户回款和供应商账期，现金增加不一定是回款加快。'],
};

function getTracking() {
  try {
    const list = JSON.parse(localStorage.getItem(trackingKey) || '[]');
    return Array.isArray(list) ? list.filter(item => /^\d{6}$/.test(item?.code) && Array.isArray(item.metrics)) : [];
  } catch { return []; }
}

function latestTrackingDisclosure(rows) {
  return rows.filter(row => Object.hasOwn(trackingOrder, row.kind) && /^20\d\d$/.test(row.year))
    .sort((left, right) => trackingPeriod(right) - trackingPeriod(left) || String(right.date).localeCompare(String(left.date)))[0];
}

function trackingSource(report) {
  const kind = report.interim ? [null, 'q1', 'h1', 'q3'][report.interim.quarter] : 'annual';
  return {id: report.id, kind, year: Number(reportTitle(report).year), date: report.disclosure?.date || '', disclosure: report.disclosure?.id};
}

function trackingReports(code) {
  return state.reports.filter(report => !report.synthetic && reportTitle(report).code === code)
    .map(report => ({...trackingSource(report), report})).filter(row => trackingOrder[row.kind] && /^20\d\d$/.test(row.year))
    .sort((left, right) => trackingPeriod(left) - trackingPeriod(right) || left.date.localeCompare(right.date)
      || String(left.disclosure || '').localeCompare(String(right.disclosure || ''), 'en', {numeric: true}));
}

async function prepareTrackingReports(codes) {
  if (state.status?.tracking_sync != null) return;
  for (const report of state.reports) {
    if (!report.interim || report.synthetic || !codes.includes(reportTitle(report).code) || report.interim.trackingReady) continue;
    const detail = await api(`/api/reports/${encodeURIComponent(report.id)}`);
    const tracking = {...report.interim.tracking};
    for (const key of ['revenue','profit','cost','cashflow','inventory','receivables']) {
      const row = detail.interim.cumulative?.[key] || detail.interim.balance?.[key];
      if (!row) continue;
      const ref = row.sources?.find(source => source.report_id === report.id);
      tracking[key] = {...tracking[key], value: row.value, page: ref?.page, evidence_id: ref?.evidence_id};
    }
    Object.assign(report.interim, {tracking, trackingReady: true});
  }
}

function trackedMetrics(report, preferences, peer) {
  if (!report) return [];
  const item = report.interim;
  const scope = item ? [null, '一季度', '半年累计', '年初至三季度末'][item.quarter] : '全年';
  const number = value => value == null || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
  const round = value => Number.isFinite(value) ? Math.round(value * 100) / 100 : null;
  const annual = Object.fromEntries((report.diagnosis?.facts || []).map(row => [row.id, row]));
  const year = Number(reportTitle(report).year);
  const reference = (source, row) => row?.evidence_id && Number.isInteger(row.page)
    ? [{id: source.id, evidence: row.evidence_id, page: row.page}] : [];
  function read(key) {
    const balance = ['inventory', 'receivables'].includes(key);
    const field = key === 'cash' ? 'cashflow' : key;
    const row = item ? item.tracking?.[field] : annual[field];
    const refs = reference(report, row);
    const invalid = !row || (!item && ((row.status && !['consistent', 'extracted', 'calculated'].includes(row.status))
      || (row.period && row.period !== `${year}年度`) || (row.previous_period && row.previous_period !== `${year - 1}年度`)));
    if (invalid) return {value: null, previous: null, change: null, refs: []};
    const value = item ? number(row.value) : factValue(row);
    let previous = item ? number(row.previous) : factValue(row, 'previous');
    if (balance && item) {
      const comparable = peer?.interim && !peer.interim.risky && reportTitle(peer).code === reportTitle(report).code
        && peer.interim.quarter === item.quarter && Number(peer.interim.year) === year - 1
        && (!peer.disclosure?.date || !report.disclosure?.date || peer.disclosure.date <= report.disclosure.date);
      const prior = comparable ? peer.interim.tracking?.[field] : null;
      previous = number(prior?.value);
      if (prior) refs.push(...reference(peer, prior));
    }
    if (item?.risky || row.yoy_na || row.disclosed_not_applicable) return {value, previous: null, change: null, refs};
    const disclosed = item && !balance ? number(row.yoy) : null;
    const change = value == null || (previous != null && previous <= 0) ? null
      : disclosed ?? (previous > 0 ? round((value / previous - 1) * 100) : null);
    return {value, previous, change, refs};
  }
  function margin() {
    const cost = read('cost'), revenue = read('revenue');
    const ratio = side => cost[side] != null && revenue[side] > 0 ? (1 - cost[side] / revenue[side]) * 100 : null;
    const value = ratio('value'), previous = ratio('previous');
    return {value: round(value), previous: round(previous), change: value == null || previous == null ? null : round(value - previous),
      refs: [...cost.refs, ...revenue.refs]};
  }
  return preferences.filter(key => Object.hasOwn(trackingNames, key)).map(key => ({key, label: trackingNames[key],
    scope: ['inventory','receivables'].includes(key) ? '期末' : scope, unit: key === 'margin' ? '%' : '元',
    ...(key === 'margin' ? margin() : read(key))}));
}

function trackingCheck(key, facts, inverse) {
  const [title, positive, negative, next] = trackingRules[key];
  const change = facts[key].change, base = key === 'margin' ? 0 : facts.revenue.change;
  const known = change != null && base != null;
  const good = ['inventory','receivables'].includes(key) ? change <= base : change >= base;
  const delta = value => `${value > 0 ? '+' : ''}${value}%`;
  const reason = !known ? '缺少可比同期数或有效基数' : key === 'margin' ? `毛利率同比变动 ${change} 个百分点`
    : `${facts[key].label}同比 ${delta(change)}，营收同比 ${delta(base)}`;
  return {key, title, next, reason, condition: inverse ? negative : positive, counter: inverse ? positive : negative,
    result: !known ? '缺证' : good !== inverse ? '支持' : '反证', risk: known && !good};
}

function trackingVerdict(checks, risky) {
  if (risky) return '口径不可比';
  if (!checks.length) return '手动复核';
  const against = checks.filter(check => check.result === '反证').length;
  if (against) return against === checks.length ? '出现反证' : '部分承压';
  return checks.some(check => check.result === '缺证') ? '证据不足' : '得到支持';
}

function trackingPlan(item, source, settings = {}) {
  const rules = (settings.rules || []).filter(key => Object.hasOwn(trackingRules, key));
  const inverse = rules.filter(key => settings.inverse?.includes(key));
  return {rules, inverse, question: item.question, metrics: item.metrics, source: source ? trackingSource(source) : null,
    title: source?.cycle_reading?.title || '', saved: new Date().toISOString()};
}

function missingTrackingPeer(entry) {
  return entry && entry.kind !== 'annual' && entry.verdict !== '口径不可比' && entry.checks.some(check =>
    ['inventory', 'receivables'].includes(check.key) && entry.facts[check.key].value != null && entry.facts[check.key].previous == null);
}

function supplementTracking(item, entry, report, peer) {
  if (!peer || !missingTrackingPeer(entry) || item.supplements?.some(row => row.id === entry.id)) return;
  const facts = {...entry.facts};
  const balances = trackedMetrics(report, ['inventory', 'receivables'], peer);
  if (!balances.some(fact => fact.previous != null && facts[fact.key].previous == null)) return;
  for (const fact of balances) {
    if (fact.value === facts[fact.key].value && fact.previous != null) facts[fact.key] = fact;
  }
  const plan = item.plans[entry.plan];
  const checks = entry.checks.map(check => ['inventory', 'receivables'].includes(check.key)
    ? trackingCheck(check.key, facts, plan.inverse.includes(check.key)) : check);
  const verdict = entry.verdict === '跟踪起点' ? entry.verdict : trackingVerdict(checks, false);
  item.supplements ||= [];
  item.supplements.push({...entry, facts, checks, verdict, before: entry.verdict, recorded: new Date().toISOString()});
  item.unread = true;
}

function appendTracking(item, replay = false) {
  const rows = trackingReports(item.code);
  if (!item.plans) {
    item.plans = [trackingPlan(item, rows.at(-1)?.report)];
    item.history = [];
    replay = true;
  }
  const plan = item.plans.at(-1);
  const known = new Map(item.history.map(row => [row.id, row]));
  const previousLatest = latestTrackingEntry(item);
  const anchor = plan.source || item.history[0] || rows[0];
  for (const row of rows) {
    const peer = rows.filter(candidate => trackingPeriod(candidate) === trackingPeriod(row) - 4
      && (!candidate.date || !row.date || candidate.date <= row.date)).at(-1)?.report;
    if (known.has(row.id)) {
      supplementTracking(item, known.get(row.id), row.report, peer);
      continue;
    }
    const facts = Object.fromEntries(trackedMetrics(row.report, Object.keys(trackingNames), peer).map(fact => [fact.key, fact]));
    const checks = plan.rules.map(key => trackingCheck(key, facts, plan.inverse.includes(key)));
    const same = item.history.find(entry => trackingPeriod(entry) === trackingPeriod(row));
    const baseline = row.id === anchor.id;
    const historical = replay || trackingPeriod(row) < trackingPeriod(previousLatest || anchor) || (anchor.date && row.date && row.date < anchor.date);
    const verdict = baseline ? '跟踪起点' : trackingVerdict(checks, row.report.interim?.risky);
    item.history.push({...trackingSource(row.report), facts, checks, verdict, same: same ? (same.disclosure && row.disclosure ? '新版' : '其他来源') : '', plan: item.plans.length - 1,
      replay: Boolean(historical), recorded: new Date().toISOString()});
    if (!historical || trackingPeriod(row) > trackingPeriod(anchor)) item.unread = true;
  }
}

function recordTracking() {
  const list = getTracking();
  const before = JSON.stringify(list);
  for (const item of list) appendTracking(item);
  const after = JSON.stringify(list);
  if (before !== after) localStorage.setItem(trackingKey, after);
}

function saveTracking(code, name, metrics, question, remove = false, settings = {}) {
  if (!/^\d{6}$/.test(code)) throw new Error('只支持已确认证券代码的公司。');
  const list = getTracking();
  const prior = list.find(item => item.code === code);
  const others = list.filter(item => item.code !== code);
  if (!remove) {
    const selected = [...new Set(metrics.filter(key => Object.hasOwn(trackingNames, key)))];
    if (!selected.length) throw new Error('至少勾选一个要跟踪的指标。');
    if (others.length >= 12) throw new Error('最多关注 12 家公司。');
    if (prior) appendTracking(prior);
    const item = {...prior, code, name: String(name).slice(0, 60), metrics: selected, question: String(question).trim().slice(0, 300),
      auto: Boolean(settings.auto), plans: prior?.plans || [], history: prior?.history || []};
    const source = settings.source || trackingReports(code).at(-1)?.report;
    const plan = trackingPlan(item, source, settings);
    const last = item.plans.at(-1);
    if (!last || ['rules','inverse','metrics','question'].some(key => JSON.stringify(last[key]) !== JSON.stringify(plan[key]))) item.plans.push(plan);
    appendTracking(item, !prior);
    others.unshift(item);
  }
  localStorage.setItem(trackingKey, JSON.stringify(others));
  trackingCatalog.delete(code);
}

function markTrackingRead(code) {
  const list = getTracking();
  const item = list.find(entry => entry.code === code);
  if (!item) return;
  item.unread = false;
  item.seen = trackingCatalog.get(code)?.pending?.map(row => row.id) || [];
  localStorage.setItem(trackingKey, JSON.stringify(list));
}

function trackingChanged(item) {
  return item.unread || trackingCatalog.get(item.code)?.pending?.some(row => !item.seen?.includes(row.id));
}

function trackingUnread() {
  return getTracking().filter(trackingChanged).length;
}

function trackingPrompt(item) {
  const plan = item.plans.at(-1);
  const conditions = plan.rules.map(key => trackingRules[key][plan.inverse.includes(key) ? 2 : 1]);
  return `请按本报告${latestTrackingEntry(item)?.kind === 'annual' ? '全年' : '年初至报告期末累计'}与上年同期复盘：${conditions.join('；') || item.metrics.map(key => trackingNames[key]).join('、')}。请列出支持和反对的数字、原文页码、另一种可能的解释和下期最值得核查的信号。缺少同期数就说明缺口，不要用年初余额替代，也不要把相关性当成原因。`;
}

function latestTrackingEntry(item) {
  const latest = latestTrackingDisclosure([...(item.history || [])].reverse());
  return item.supplements?.find(row => row.id === latest?.id) || latest;
}

function trackingButton(code, name, text = '关注公司') {
  return /^\d{6}$/.test(code || '') ? `<button type="button" class="btn" data-action="tracking-edit" data-id="${esc(code)}" data-company="${esc(name)}">${esc(getTracking().some(item => item.code === code) ? '编辑关注' : text)}</button>` : '';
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
    <p>读财报时，在「火眼观点」点「跟踪这个问题」。下一份财报入库后，回来看看哪些数字支持当时的想法，哪些变了。</p>
    ${[...recent].map(([code, name]) => `<div class="track-suggestion"><strong>${esc(name)} <small>${esc(code)}</small></strong>${trackingButton(code, name, '关注')}</div>`).join('')}</div>`;
}

function trackingSuggestions(text) {
  const patterns = {inventory: /存货|库存|备货|产销|积压/, receivables: /应收|回款|账龄|赊销/, profit: /利润|盈利|增收|净利/,
    margin: /毛利|成本|议价|售价|提价/, cash: /现金|应付|回款|投入|扩产/};
  const keys = Object.keys(patterns).filter(key => patterns[key].test(text));
  return keys.length ? keys : ['profit', 'cash'];
}

function editTracking(code, name, suggestion = '', source = null) {
  const saved = getTracking().find(item => item.code === code);
  const plan = saved?.plans?.at(-1);
  const rules = plan?.rules || trackingSuggestions(`${source?.cycle_reading?.title || ''}${suggestion}`);
  const metrics = saved?.metrics || ['revenue', ...rules];
  const hint = saved?.question && suggestion && saved.question !== suggestion ? `<p class="subtle">火眼建议（未改动原笔记）：${esc(suggestion)}</p>` : '';
  const choices = Object.entries(trackingRules).map(([key, [title, positive, negative]]) => {
    const picked = rules.includes(key), inverse = plan?.inverse.includes(key);
    return `<label>${title}<select name="rule" data-key="${key}"><option value="">不判断</option>
      <option value="yes" ${picked && !inverse ? 'selected' : ''}>${positive}</option><option value="no" ${picked && inverse ? 'selected' : ''}>${negative}</option></select></label>`;
  });
  openModal('跟踪 · ' + (saved?.name || name), `<form data-form="tracking" class="modal-body" data-code="${esc(code)}" data-company="${esc(saved?.name || name)}" data-source="${esc(source?.id || '')}">
    ${hint}<label class="tracking-note">下期想弄清什么？<textarea name="question" rows="2" maxlength="300" placeholder="例如：现金流改善是因为回款，还是付款延后？">${esc(saved?.question || suggestion)}</textarea></label>
    <fieldset class="track-rules"><legend>你预计哪些变化？</legend>${choices.join('')}</fieldset>
    <p class="subtle">按所选条件核对同比，反向变化算反证。笔记留给你自己判断。${saved ? '修改从下份报告起生效，旧记录保留。' : ''}</p>
    <fieldset class="tracking-checks"><legend>优先看的指标</legend>${Object.entries(trackingNames).map(([key,label]) => `<label><input type="checkbox" name="metric" value="${key}" ${metrics.includes(key) ? 'checked' : ''}>${label}</label>`).join('')}</fieldset>
    ${state.status?.tracking_sync ? `<label><input type="checkbox" name="auto" ${saved?.auto ? 'checked' : ''}> 自动下载并导入后续官方财报</label>` : ''}
    <p class="subtle">跟踪记录只存当前浏览器。查公告只用证券代码，不会自动调用 AI。</p><div class="market-actions"><button type="submit" class="btn btn-primary">保存跟踪</button>${saved ? `<button type="button" class="btn" data-action="tracking-remove" data-id="${esc(code)}">取消关注</button>` : ''}</div></form>`);
}

function trackingTrend(item, entry, fact) {
  if (typeof researchSpark !== 'function' || fact.value == null) return '';
  const points = [{value: fact.value, label: trackingLabel(entry)}];
  let current = entry;
  while (points.length < 6 && current.facts[fact.key].previous != null) {
    const year = current.year - 1, value = current.facts[fact.key].previous;
    points.unshift({value, label: trackingLabel({year, kind: entry.kind})});
    current = item.history.findLast(row => row.year === year && row.kind === entry.kind && row.facts[fact.key].value === value);
    if (!current) break;
  }
  return researchSpark(points, {key: `track-${item.code}-${fact.key}`, unit: fact.unit});
}

function trackingFacts(item, entry, chart) {
  const keys = new Set([...(chart ? item.metrics : item.plans[entry.plan].metrics), ...entry.checks.map(check => check.key)]);
  if (entry.checks.some(check => check.key !== 'margin')) keys.add('revenue');
  return `<div class="track-figures">${[...keys].map(key => entry.facts[key]).filter(Boolean).map(fact => {
    const refs = fact.refs.filter((ref, index, list) => list.findIndex(other => other.id === ref.id && other.page === ref.page) === index);
    return `<div class="track-fact"><span>${esc(fact.label)} · ${esc(fact.scope)}</span><strong>${fact.value == null ? '未识别' : esc(periodShortValue(fact.value, fact.unit))}</strong>
      <span>${fact.change == null ? '暂无可比增幅' : `同比 ${periodDelta(fact.change, fact.unit === '%' ? ' 个百分点' : '%')}`}</span>
      ${chart ? trackingTrend(item, entry, fact) : ''}<span>${refs.map(ref => `<button class="btn-text" data-action="paired-evidence" data-report="${esc(ref.id)}" data-id="${esc(ref.evidence)}">${entry.id === ref.id ? '' : '上年'}第 ${esc(ref.page)} 页</button>`).join(' ')}</span></div>`;
  }).join('')}</div>`;
}

function trackingDetails(item, entry, latest) {
  const plan = item.plans[entry.plan];
  const baseline = entry.verdict === '跟踪起点';
  const checks = entry.checks.map(check => `<p><b>${esc(check.title)} · ${baseline ? '当期' : esc(check.result)}</b>　${esc(check.reason)}<br>
    <small>预期：${esc(check.condition)}；反证：${esc(check.counter)}。${esc(check.next)}</small></p>`).join('');
  const available = state.reports.some(report => report.id === entry.id);
  const missing = missingTrackingPeer(entry) && !trackingReports(item.code).some(row => trackingPeriod(row) === trackingPeriod(entry) - 4);
  const supplement = latest && trackingCatalog.get(item.code)?.peer;
  const original = entry.before && item.history.find(row => row.id === entry.id);
  return `<div class="track-review">${plan.question ? `<p><b>跟踪问题：</b>${esc(plan.question)}</p>` : ''}${checks}
    ${missing ? `<p>还缺 ${esc(trackingLabel({...entry, year: entry.year - 1}))}，不能用年初余额代替去年同期。${supplement ? `<button class="btn" data-action="tracking-peer" data-id="${item.code}">补上年同期</button>` : ''}</p>` : ''}
    ${original ? `<details data-track="before-${esc(entry.id)}"><summary>补证前 · ${esc(entry.before)}</summary>${original.checks.map(check => `<p>${esc(check.title)} · ${esc(check.reason)}</p>`).join('')}</details>` : ''}
    ${trackingFacts(item, entry, latest)}
    <div class="market-actions">${available ? `<button class="btn" data-action="open-report" data-id="${esc(entry.id)}">查看报告</button>${latest ? `<button class="btn" data-action="tracking-ask" data-id="${item.code}">带着问题问火眼 ↗</button>` : ''}` : '原报告已不在资料库，仅保留当时记录。'}</div></div>`;
}

function trackingPriority(item) {
  const latest = latestTrackingEntry(item);
  const risk = latest?.checks.some(check => check.risk || check.result === '反证');
  return (trackingChanged(item) ? 4 : 0) + (risk ? 2 : 0) + (trackingCatalog.get(item.code)?.pending?.length ? 1 : 0);
}

function trackingSummary(entry) {
  if (entry.verdict === '跟踪起点') return '等下一份财报验证';
  if (entry.verdict === '口径不可比') return '本期存在口径风险，不判断同比方向';
  const parts = [];
  for (const [result, label, field] of [['反证', '反证', 'counter'], ['支持', '符合', 'condition'], ['缺证', '待核实', 'title']]) {
    const reasons = entry.checks.filter(check => check.result === result).map(check => check[field]);
    if (reasons.length) parts.push(`${label}：${reasons.join('、')}`);
  }
  return parts.join('；') || '请展开核对指标和原文';
}

function trackingCard(item) {
  const latest = latestTrackingEntry(item), catalog = trackingCatalog.get(item.code), pending = catalog?.pending?.at(-1);
  const plan = item.plans?.at(-1);
  const updated = latest && latest.plan !== item.plans.length - 1;
  const changed = trackingChanged(item);
  const lead = latest?.checks.find(check => check.result === '反证') || latest?.checks.find(check => check.risk) || latest?.checks.find(check => check.result === '支持');
  const history = (item.history || []).map(entry => item.supplements?.find(row => row.id === entry.id) || entry)
    .reverse().sort((left, right) => trackingPeriod(right) - trackingPeriod(left) || right.date.localeCompare(left.date));
  const previous = history.find(entry => trackingPeriod(entry) < trackingPeriod(latest));
  const gap = previous ? trackingPeriod(latest) - trackingPeriod(previous) - 1 : 0;
  const label = entry => `${trackingLabel(entry)}${entry.same ? ' · 同一期' + entry.same : ''}${entry.replay && entry.verdict !== '跟踪起点' ? ' · 历史回放' : ''}`;
  const plans = (item.plans || []).slice().reverse().map((version, index) => `<p><b>${index ? '原判断' : '当前判断'} · ${esc(version.saved.slice(0, 10))}${version.source ? ' · ' + esc(trackingLabel(version.source)) : ''}</b>
    ${esc(version.title)} ${esc(version.question)}<br>${version.rules.map(key => trackingRules[key][version.inverse.includes(key) ? 2 : 1]).join('；') || '仅记录指标，手动复核'}</p>`);
  return `<article class="track-card"><div class="track-head"><h2>${esc(item.name)} <small>${item.code}</small></h2>
    ${changed ? `<button class="btn-text" data-action="tracking-read" data-id="${item.code}">有更新 · 标为已读</button>` : ''}${trackingButton(item.code, item.name)}</div>
    ${pending ? `<div class="track-new">${catalog.pending.length} 份待导入 · ${esc(trackingLabel(pending))} ${marketLink(pending.url, '官方原文')}<button class="btn" data-action="tracking-import" data-id="${item.code}">导入并复盘</button></div>` : ''}
    ${latest ? `<p class="track-outcome"><b class="${lead?.risk || lead?.result === '反证' ? 'track-risk' : ''}">${esc(latest.verdict)}</b> · ${esc(label(latest))}　${esc(trackingSummary(latest))}</p>` : '<p>导入第一份财报，作为跟踪起点。</p>'}
    ${gap ? `<p class="subtle">与${esc(trackingLabel(previous))}之间缺 ${gap} 期，不推断连续趋势。</p>` : ''}
    ${updated ? '<p class="subtle">以上是上次判断。新条件从下一份财报开始核对。</p>' : ''}
    <div class="track-foot"><details data-track="${item.code}"><summary>查看依据与跟踪记录${history.length ? ` · ${history.length} 份` : ''}</summary>
      ${latest ? trackingDetails(item, latest, true) : ''}
      ${plan ? `<details data-track="plans-${item.code}"><summary>我的判断 · ${plans.length} 版</summary>${plans.join('')}</details>` : ''}
      ${history.slice(1).map(entry => `<details data-track="row-${esc(entry.id)}"><summary>${esc(label(entry))} · ${esc(entry.verdict)}</summary>${trackingDetails(item, entry, false)}</details>`).join('')}
      <p class="subtle">曲线只连历年同期。历史回放用当时的数字检验条件，不代表当时做过预测。存货金额不能替代实物库存。</p>
      <button class="btn" data-action="tracking-catalog" data-id="${item.code}">查该公司财报</button></details>
      <small>${esc(catalog?.message || '等待检查公告')}${item.auto ? ' · 自动导入已开' : ''}</small></div></article>`;
}

const pinnedKey = 'huoyan-quarter-hypotheses-v1';
let reviewingPins = false;
const pinStatus = new Map();
const lastOnlineReview = new Map();

function pinnedReviews() {
  try {
    const entries = JSON.parse(localStorage.getItem(pinnedKey) || '[]');
    return Array.isArray(entries) ? entries.filter(item => /^\d{6}$/.test(item?.code) && /^20\d{2}Q[1-4]$/.test(item.period) &&
      Array.isArray(item.checks) && Array.isArray(item.history)).slice(0, 30) : [];
  } catch { return []; }
}

function savePinnedReviews(entries) {
  localStorage.setItem(pinnedKey, JSON.stringify(entries));
}

function pinMarketReview(context) {
  const {row, review, synced, plan, basis} = context;
  const pins = pinnedReviews();
  const root = `${row.code}-${row.period}-${row.id}`;
  if (basis && !plan) throw new Error('请先修正四季假设。');
  if (plan && !plan.targets.some(item => Number.isFinite(item.revenue))) throw new Error('四季缺少可比的营收基数。');
  if (Object.values(context.evidenceStatus || {}).includes('查询中')) throw new Error('请等当前资料查询完成再保存。');
  const note = plan ? researchNote(context) : null;
  const existing = pins.find(item => item.code === row.code && item.period === row.period && item.anchor === row.id);
  if (existing && JSON.stringify([existing.plan,existing.note,existing.basis,existing.checks]) === JSON.stringify([plan,note,basis,review.checks])) return;
  const id = existing ? `${root}-${Date.now()}` : root;
  if (!review.checks.length || pins.length >= 30) throw new Error('没有可检验的判断，或已达 30 条上限。');
  const saved = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
  savePinnedReviews([{id, saved, synced, code:row.code, name:row.name, period:row.period, anchor:row.id, url:row.url,
    conclusion:review.conclusion, checks:review.checks, basis, plan, note, history:[]}, ...pins]);
}

function evaluatePin(item, result) {
  if (item.code !== result.code || result.anchor !== item.anchor || !result.original ||
      JSON.stringify(result.original) !== JSON.stringify(item.checks)) return '起点数据已变化或未同步，保留原判断，暂停复盘';
  if (result.status === 'scope') return '行业适用口径变化，暂停复盘';
  if (result.status !== 'ready') return `${result.period} 尚未匹配公开三表`;
  const checks = item.checks.map(original => {
    const next = result.checks.find(check => check.key === original.key);
    const verdict = !next ? '缺证' : Math.sign(next.change) === Math.sign(original.change) ? '延续' : '未延续';
    return {label:original.label, old:original.change, change:next?.change ?? null, verdict};
  });
  const title = checks.some(check => check.verdict === '未延续') ? '出现反证' : checks.some(check => check.verdict === '缺证') ? '证据不足' : '各项方向延续';
  return {period:result.period, date:result.date, document:result.document, url:result.url, checks, title, replay:result.date <= item.saved};
}

function fourQuarterResults(item, result) {
  if (item.code !== result.code || result.anchor !== item.anchor || JSON.stringify(result.original) !== JSON.stringify(item.checks) ||
      JSON.stringify(result.basis) !== JSON.stringify(item.basis)) return '起点数据已变化或未同步，保留原判断，暂停复盘';
  if (result.periods?.length !== 4 || item.plan.targets.length !== 4) return '未取得完整的四季核对范围';
  const results = [];
  const pending = result.partial ? ['部分三表查询失败，未用缺数替代实际业绩'] : [];
  for (const [index,target] of item.plan.targets.entries()) {
    const actual = result.periods[index];
    if (actual.period !== target.period || target.period !== item.basis[index].period) return '复盘期间不匹配，暂停复盘';
    if (actual.status !== 'ready') {
      pending.push(`${target.period} ${actual.status === 'scope' ? '行业口径变化' : '未匹配'}`);
      continue;
    }
    const checks = [];
    for (const [key,label] of [['revenue','营收'],['core','扣非'],['cash','经营现金']]) {
      const expected = target[key];
      if (!Number.isFinite(expected)) continue;
      const value = actual.quarter?.[key];
      const gap = Number.isFinite(value) ? Math.round((value-expected)*100)/100 : null;
      checks.push({key,label,old:expected,change:value ?? null,gap,verdict:gap == null ? '缺证' : gap >= 0 ? '达到' : '未达到'});
    }
    const missed = checks.filter(check => check.verdict === '未达到');
    const title = missed.length ? `${missed.map(check => check.label).join('、')}低于门槛` : !checks.length || checks.some(check => check.gap == null) ? '证据不足' : '已设门槛均达到';
    const sales = checks.find(check => check.key === 'revenue');
    const profit = checks.find(check => check.key === 'core');
    const cash = checks.find(check => check.key === 'cash');
    const reasons = [];
    if (sales?.gap < 0) reasons.push('收入低于情景，先分辨销量、价格和交付时点。');
    if (profit?.gap < 0 && sales?.old > 0 && Number.isFinite(sales.gap) && sales.change > 0) {
      const scale = sales.gap * profit.old / sales.old;
      reasons.push(`按情景扣非净利率，收入偏差贡献 ${screenAmount(scale)}，利润率偏差贡献 ${screenAmount(profit.gap-scale)}。${Math.abs(scale) < Math.abs(profit.gap-scale) ? '先复核成本与费用。' : '先复核销量和售价。'}`);
    }
    if (cash?.gap < 0) reasons.push('现金未达到同期底线，核查收款、备货和供应商付款。');
    const replay = actual.date <= item.saved || target.period <= `${item.saved.slice(0,4)}Q${Math.floor((Number(item.saved.slice(5,7))-1)/3)}`;
    results.push({period:target.period,date:actual.date,document:actual.document,url:actual.url,checks,title,replay,
      revised:Object.values(actual.notice || {}).some(day => day > actual.date),reason:reasons.join(''),scenario:true});
  }
  return {results,pending};
}

async function refreshPinnedReviews(force=false) {
  if (reviewingPins || !pinnedReviews().length) return;
  reviewingPins = true;
  try {
    for (const item of pinnedReviews()) {
      try {
        const online = item.online === true && state.status?.tracking_sync && !document.hidden;
        if (online && !force && Date.now() - (lastOnlineReview.get(item.id) || 0) < trackingInterval) continue;
        if (online && !pinnedReviews().some(entry => entry.id === item.id && entry.online)) continue;
        const result = await marketApi(`follow-up/${item.code}?period=${item.period}`, online ? {method:'POST'} : undefined);
        if (online) lastOnlineReview.set(item.id,Date.now());
        const updated = item.plan ? fourQuarterResults(item,result) : evaluatePin(item, result);
        if (typeof updated === 'string') { pinStatus.set(item.id, updated); continue; }
        const entries = pinnedReviews();
        const current = entries.find(entry => entry.id === item.id && entry.saved === item.saved);
        if (!current || Boolean(current.online) !== Boolean(item.online)) continue;
        const changes = item.plan ? updated.results : [updated];
        let changed = false;
        for (const entry of changes) {
          const previous = current.history.findLast(value => value.period === entry.period);
          if (JSON.stringify(previous) !== JSON.stringify(entry)) {
            current.history.push(entry);
            changed = true;
          }
        }
        if (changed) savePinnedReviews(entries);
        if (updated.pending?.length) pinStatus.set(item.id,updated.pending.join(' · '));
        else pinStatus.delete(item.id);
      } catch { pinStatus.set(item.id, '本次核对或保存失败，保留旧记录'); }
    }
  } finally {
    reviewingPins = false;
    rerenderTracking();
  }
}

function pinnedPanel() {
  const entries = pinnedReviews();
  if (!entries.length) return '';
  const direction = value => value == null ? '—' : `${value > 0 ? '+' : ''}${screenAmount(value)}`;
  const resultCard = result => `<div class="ms-idea"><b>${esc(result.period)} · ${esc(result.title)}${result.replay ? ' · 历史回放' : ''}</b>
    ${result.checks.map(check => result.scenario ? `<p>${esc(check.label)}：门槛 ${screenAmount(check.old)}，实际 ${screenAmount(check.change)}，差 ${direction(check.gap)} · ${esc(check.verdict)}</p>` : `<p>${esc(check.label)}同比增量：${direction(check.old)} → ${direction(check.change)} · ${esc(check.verdict)}</p>`).join('')}
    <p>${esc(result.reason || '')}${result.revised ? '三表含后续更新，可能不同于首发。' : ''}</p>${marketLink(result.url, '复盘原文')}</div>`;
  const versions = item => {
    const latest = new Map(item.history.map(result => [result.period,result]));
    const prior = item.history.filter(result => latest.get(result.period) !== result);
    const results = [...latest.values()].sort((left,right) => left.period.localeCompare(right.period));
    const record = item.plan ? `<details data-track="basis-${esc(item.id)}"><summary>保存时的生意判断与四季假设</summary>${researchReading(item.note)}
      <p>假设营收同比 ${screenPct(item.plan.growth)}${item.plan.linked ? '，采用量价成本联动' : item.plan.targets.some(target => target.core != null) ? `，扣非净利率变化 ${screenGap(item.plan.margin)}` : ''}。</p>
      ${item.plan.valuation ? `<p>市值 ${esc(item.plan.valuation.assumptions[0])} 亿，期末 ${esc(item.plan.valuation.assumptions[1])} 倍，${esc(item.plan.valuation.assumptions[2])} 年，要求年化 ${screenPct(item.plan.valuation.assumptions[3])}，匀速首年需扣非 ${screenAmount(item.plan.valuation.required)}。</p>` : ''}
      ${scenarioReading(item.plan,item.plan)}</details>` : '';
    const actual = results.map(result => result.checks.find(check => check.key === 'core')?.change);
    const annual = item.plan?.valuation && actual.length === 4 && actual.every(Number.isFinite) && !pinStatus.has(item.id)
      ? `<p>四季实际扣非 ${screenAmount(actual.reduce((sum,value) => sum + value,0))}，与保存时的首年估值门槛相差 ${direction(actual.reduce((sum,value) => sum + value,0)-item.plan.valuation.required)}。${results.some(entry => entry.replay) ? '含历史回放。' : ''}</p>` : '';
    return `${record}${annual}${results.map(resultCard).join('') || '<small>尚无复盘结果</small>'}${prior.length ? `<details data-track="${esc(item.id)}"><summary>此前复盘版本</summary>${prior.map(resultCard).join('')}</details>` : ''}`;
  };
  return `<section class="ms-pins"><div class="rs-line"><h2>单季判断复盘</h2><button class="btn" data-action="review-refresh">重新核对</button></div>
    <p>新判断按未来四季逐季核对，旧判断仅检验下一季方向。历史回放不算预测，公开快照可能含重述。缺季不连推，暂停时保留上次结果。</p>
    ${entries.map(item => `<article class="track-card"><b>${esc(item.name)} · ${esc(item.period)} · ${esc(item.saved)} 保存</b><p>${esc(item.conclusion)}</p>
      <p>原检验：${item.checks.map(check => `${esc(check.label)}同比 ${direction(check.change)}`).join('，')}</p>
      ${pinStatus.has(item.id) ? `<p>${esc(pinStatus.get(item.id))}</p>` : ''}
      ${versions(item)}
      <div class="market-actions">${marketLink(item.url, '起点原文')}${screenButton(item)}${item.plan && state.status?.tracking_sync ? `<button class="btn" data-action="review-online" data-id="${esc(item.id)}">${item.online ? '关闭自动联网查新' : '开启自动联网查新'}</button>` : ''}<button class="btn" data-action="review-remove" data-id="${esc(item.id)}">删除判断</button></div></article>`).join('')}</section>`;
}

function trackingPanel() {
  const list = getTracking().sort((left, right) => trackingPriority(right) - trackingPriority(left));
  return `<section class="tracking-panel" id="tracking-panel"><div class="rs-line"><h1>我的跟踪</h1>${list.length ? '<button class="btn" data-action="tracking-refresh">检查新报</button>' : ''}<button class="btn btn-primary" data-view="library" data-library="market">去全市场找公司</button></div>
    <p class="subtle">${list.length ? `已关注 ${list.length} 家 · ${state.status?.tracking_sync ? '页面可见时每 30 分钟查一次公告' : state.status?.workspace === 'local' ? '重启本地服务可启用官方查新' : '当前只查本地目录'} · ` : ''}跟踪记录只保存在当前浏览器。</p>
    ${pinnedPanel()}${list.length ? `<div class="track-list">${list.map(trackingCard).join('')}</div>` : trackingEmpty()}</section>`;
}

function rerenderTracking() {
  const badge = $('#tracking-count');
  if (badge) badge.textContent = trackingUnread() || '';
  const panel = $('#tracking-panel');
  if (!panel) return;
  const opened = new Set([...panel.querySelectorAll('details[open]')].map(node => node.dataset.track));
  panel.outerHTML = trackingPanel();
  for (const node of $('#tracking-panel').querySelectorAll('details')) node.open = opened.has(node.dataset.track);
}

function pendingTracking(item, rows) {
  const saved = trackingReports(item.code);
  const anchor = item.plans?.[0].source || saved.at(-1);
  const candidates = rows.filter(row => row.code === item.code && !row.report_id && !saved.some(entry => entry.disclosure === row.id));
  if (!anchor) return [latestTrackingDisclosure(candidates)].filter(Boolean);
  return candidates.filter(row => {
    if (trackingPeriod(row) < trackingPeriod(anchor)) return false;
    const current = saved.findLast(entry => trackingPeriod(entry) === trackingPeriod(row));
    if (!current) return !item.history.some(entry => entry.disclosure === row.id);
    return current.disclosure && (row.date > current.date || (row.date === current.date && Number(row.id) > Number(current.disclosure)));
  }).sort((left, right) => trackingPeriod(left) - trackingPeriod(right));
}

const trackingInterval = 30 * 60 * 1000;
let trackingJob = null;

function trackingPeerRow(item, rows) {
  const latest = latestTrackingEntry(item);
  if (!missingTrackingPeer(latest)) return null;
  return rows.find(row => row.code === item.code && !row.report_id && row.kind === latest.kind && row.year === latest.year - 1 && (!latest.date || row.date <= latest.date));
}

async function checkTracking(item, manual) {
  const code = item.code;
  const result = {message: '正在检查公告…', pending: []};
  trackingCatalog.set(code, result);
  rerenderTracking();
  let verified = false;
  if (state.status?.tracking_sync) {
    try {
      const sync = await marketApi(`${code}/sync`, {method: 'POST'});
      verified = sync.complete === true && sync.code === code;
    } catch { verified = false; }
  }
  let rows;
  try {
    rows = verifyCatalog(await marketApi(`catalog?q=${code}&kind=all`), 'all').rows;
  } catch {
    result.message = '公告查询失败，请稍后重试';
    return;
  }
  const active = () => trackingCatalog.get(code) === result && getTracking().find(entry => entry.code === code);
  if (!active()) return;
  result.pending = pendingTracking(item, rows);
  result.peer = trackingPeerRow(item, rows);
  result.checked = Date.now();
  const time = new Date().toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit'});
  result.message = verified ? `${time} 已查官方公告` : state.status?.tracking_sync ? '官方查询未完成，仅显示本地目录' : '仅本地目录';
  if (!manual && !(verified && item.auto)) return;
  const done = result.message;
  const queue = manual === 'peer' ? [result.peer].filter(Boolean) : [...result.pending];
  for (const next of queue) {
    const current = active();
    if (!current || (!manual && (!current.auto || document.hidden))) break;
    result.message = `正在导入 ${trackingLabel(next)}…`;
    rerenderTracking();
    try {
      await importMarketFiling(next);
      await refreshReports();
      result.pending = result.pending.filter(row => row.id !== next.id);
      const refreshed = active();
      if (refreshed) result.peer = trackingPeerRow(refreshed, rows);
      result.message = `${done} · 已复盘`;
    } catch {
      result.message = '导入未完成，可重新检查或去资料库核对版本';
      return;
    }
  }
}

async function refreshTracking(force = false, manualCode = '', mode = 'new') {
  if (trackingJob) {
    await trackingJob;
    if (manualCode) return refreshTracking(true, manualCode, mode);
    return;
  }
  const list = getTracking().filter(item => manualCode ? item.code === manualCode : force ||
    !(Date.now() - trackingCatalog.get(item.code)?.checked < trackingInterval));
  if (!list.length || document.hidden) return;
  trackingJob = (async () => {
    for (const item of list) {
      if (document.hidden || !getTracking().some(entry => entry.code === item.code)) continue;
      await checkTracking(item, manualCode ? mode : '');
    }
  })();
  try { await trackingJob; }
  finally { trackingJob = null; rerenderTracking(); }
}

function startTracking() {
  const check = () => { if (!document.hidden) { refreshTracking(); refreshPinnedReviews(); } };
  document.addEventListener('visibilitychange', check);
  setInterval(check, trackingInterval);
  check();
}
