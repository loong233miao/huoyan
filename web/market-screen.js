"use strict";

let screenFilters = {};
let activeMarketReview = null;
const screenSignals = {
  '': '全部信号', turn: '营收同比转正', slow: '营收同比转弱至非正', steady: '连续两季营收增长',
  recovery: '归母扭亏', loss: '归母转亏', diverge: '归母增、扣非降', cash: '近四季盈利但经营现金为负',
  receivables: '应收增长偏快', inventory: '存货增长偏快', ahead: '营收增速高于同行中位数'
};
const screenMetrics = {revenue: '营业总收入', profit: '归母净利', core: '扣非归母', cash: '经营现金净额', capex: '购建长期资产付现'};
const screenPct = value => Number.isFinite(value) ? `${value.toFixed(2)}%` : '—';
const screenGap = value => Number.isFinite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(2)} 个百分点` : '—';
function screenAmount(value) {
  if (!Number.isFinite(value)) return '—';
  if (value === 0) return '0 元';
  const magnitude = Math.abs(value);
  if (magnitude < 10000) return `${value.toLocaleString('zh-CN', {maximumFractionDigits: 2})} 元`;
  return magnitude < 1e8 ? `${(value / 1e4).toFixed(2)} 万` : `${(value / 1e8).toFixed(2)} 亿`;
}

function screenReportLink(report, label = '单季趋势与全市场同行') {
  if (report.synthetic || report.interim_view?.risky || report.interim?.risky) return '';
  const {code, year} = reportTitle(report);
  const interim = report.interim || report.interim_view;
  const quarter = interim ? interim.quarter : 4;
  if (!/^\d{6}$/.test(code) || !/^20\d{2}$/.test(year) || ![1, 2, 3, 4].includes(quarter)) return '';
  return `<button type="button" class="rs-more" data-action="screen-detail" data-id="${code}" data-period="${year}Q${quarter}" aria-haspopup="dialog">${esc(label)} ${icon('arrow')}</button>`;
}

function screenButton(row) {
  return `<button class="btn" data-action="screen-detail" data-id="${esc(row.code)}" data-period="${esc(row.period)}" aria-haspopup="dialog">${esc(row.name)} · ${esc(row.code)} ${icon('arrow')}</button>`;
}

function screenTable(headings, lines) {
  return `<div class="ms-scroll" tabindex="0"><table><thead><tr>${headings.map(label => `<th scope="col">${label}</th>`).join('')}</tr></thead><tbody>${lines.map(cells => `<tr>${cells.map(cell => `<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function screenFlags(row) {
  return row.flags.map(key => `<span class="listing-badge">${esc(screenSignals[key])}</span>`).join(' ') || '—';
}

function screenMethod() {
  return `<details class="ms-method"><summary>数据来源、计算方法与限制</summary>
    <p>巨潮目录提供报告期和原件，金额及行业来自东方财富公开三表，按代码与期间匹配。使用现有更新口径，可能包含后续重述，不能用于历史时点回测。未逐份核验 PDF；合并范围或政策变动时请先核对附注。</p>
    <p>一季度直接取累计；其余季度用本期累计减上季累计，四季度用全年减前三季。近四季（TTM）= 上年全年 + 本年累计 − 上年同期累计，年末直接用全年。缺项不补零；基期非正不算增速。</p>
    <p>增长、扭亏与转亏按单季同比；拐点看相邻两季的同比增速是否跨过零。应收或存货期末余额同比为正且比累计营收增速高至少 15 个百分点才提示。金融及未知行业不作一般企业现金、应收和存货预警。</p>
    <p>同行取同报告期同一东方财富行业、排除本公司的全市场有效样本，至少 3 家才算中位数。筛选条件不会改变同行基准。信号仅供查证，不是投资建议。</p></details>`;
}

function screenResults(data) {
  const select = (name, title, options) => `<select name="${name}" aria-label="${title}">${Object.entries(options).map(([key, text]) => `<option value="${esc(key)}" ${(name === 'period' ? data.period : screenFilters[name]) === key ? 'selected' : ''}>${esc(text)}</option>`).join('')}</select>`;
  const unique = values => Object.fromEntries(values.map(value => [value, value]));
  const last = Math.max(1, Math.ceil(data.total / data.page_size));
  const table = screenTable(['公司 · 点击看依据', '单季营收', '营收同比', '归母同比', '同行营收同比中位数', '研究线索'], data.rows.map(row => [
    `${screenButton(row)}<small>${esc(row.industry || '行业未确认')}</small>`, screenAmount(row.quarter.revenue), screenPct(row.yoy.revenue),
    screenPct(row.yoy.profit), screenPct(row.peers.revenue.median), screenFlags(row)
  ]));
  return `<div class="market-entry"><div><span class="ledger-kicker">巨潮资讯 × 东方财富 · 公开三表</span><h2>全市场筛选</h2>
    <p>${esc(data.period)} · 目录 ${data.catalog} 份，匹配三表 ${data.matched} 份，可算单季营收 ${data.single} 家${data.synced ? ` · 本期同步 ${esc(data.synced.slice(0, 10))}` : ''}。不依赖个人资料库。</p></div></div>
    <form class="market-search catalog-search" data-form="market-screen">
    <input type="search" name="q" aria-label="筛选公司" maxlength="40" value="${esc(screenFilters.q || '')}" placeholder="简称、首字母或代码">
    ${select('period', '报告期', Object.fromEntries(data.periods.map(key => [key, `${key} · ${catalogKinds[['q1','h1','q3','annual'][Number(key.at(-1)) - 1]]}`])))}
    ${select('industry', '行业', {'': '全部行业', ...unique(data.industries), ...(screenFilters.industry ? unique([screenFilters.industry]) : {})})}
    ${select('board', '交易所', {'': '全部交易所', ...boardLabels})}${select('signal', '研究线索', screenSignals)}
    ${select('order', '排序', {code: '按代码', revenue: '营收同比从高到低', profit: '归母同比从高到低', gap: '领先同行幅度从高到低'})}
    <button class="btn btn-primary">筛选</button><button type="button" class="btn" data-action="screen-reset">重置</button></form>
    <div class="catalog-tally"><strong>符合条件 ${data.total} 家</strong><span>单季同比 · 破折号表示不可比或缺数据</span></div>
    ${screenMethod()}${data.total ? table : `<p class="subtle">${data.synced ? '没有匹配结果，可减少筛选条件。' : '本期未同步三表。仍可切回全市场财报查阅原件。'}</p>`}
    <nav class="catalog-pager"><button class="btn" data-action="screen-page" data-id="${data.page - 1}" ${data.page <= 1 ? 'disabled' : ''}>上一页</button>第 ${data.page} / ${last} 页<button class="btn" data-action="screen-page" data-id="${data.page + 1}" ${data.page >= last ? 'disabled' : ''}>下一页</button></nav>`;
}

function loadMarketScreen(page = screenFilters.page || 1) {
  screenFilters.page = page;
  const params = new URLSearchParams(screenFilters);
  return marketInto($('#market-screen'), async () => screenResults(await marketApi(`screen?${params}`)), '正在核对本地公开三表和行业样本…');
}

function businessReview(review) {
  if (!review) return '';
  const {model, conclusion, pro, con, unknown, risks} = review;
  const side = (title, items) => `<section><b>${title}</b><p>${items.map(esc).join('；') || '暂无直接证据'}</p></section>`;
  return `<section class="ms-verdict"><h3>增长经得住核对吗？</h3><p>${esc(conclusion)}</p>
    <p class="subtle">${esc(model.label)} · 按行业提出假设，不是已确认的业务结构</p><p>${esc(model.driver)}。${esc(model.check)}</p>
    <div class="ms-sides">${side('支持增长', pro)}${side('反方证据', con)}</div>
    ${unknown.length ? `<p class="subtle">${unknown.map(esc).join('')}</p>` : ''}
    ${risks.map(item => `<details><summary>${esc(item.title)}</summary><p>${esc(item.detail)}${esc(item.check)}</p></details>`).join('')}
    <small>C 级公开快照 → D 级推演 · 同比按单季，资产按期末。异常是核查线索，不是舞弊结论。</small></section>`;
}

function screenChallenges(row, review) {
  const {quarter, base, ttm, peers, rates} = row;
  const ideas = (review?.perspectives || []).map(view => [`${view.name}｜${view.title}`, view.finding + view.challenge]);
  const gap = peers.revenue.gap;
  if (Number.isFinite(gap)) {
    const benchmark = base.revenue * (1 + peers.revenue.median / 100);
    const extra = quarter.revenue - benchmark;
    ideas.push(['彼得·林奇｜行业顺风能解释多少？', `若跟随同行中位数，本季营收应为 ${screenAmount(benchmark)}，实际${extra >= 0 ? '多' : '少'} ${screenAmount(Math.abs(extra))}。${extra > 0 ? '先查销量与客户覆盖。若差额只来自提价、并表或提前交付，不能据此认定份额提升。' : '先查产品结构和订单交付。若下季收入追平且回款同步，就应撤回持续掉队的判断。'}`]);
  }
  if ([quarter.profit, base.profit, quarter.core, base.core].every(Number.isFinite)) {
    const change = quarter.profit - base.profit;
    const recurring = quarter.core - base.core;
    const residual = change - recurring;
    ideas.push(['格雷厄姆｜剔除非经常损益后呢？', `归母同比变动 ${screenAmount(change)}，扣非归母变动 ${screenAmount(recurring)}，两者增量相差 ${screenAmount(residual)}。${change > 0 && recurring <= 0 ? '扣非没有支持利润改善。核对处置收益和补贴；若下一季扣非也恢复增长，再重评。' : '差额不是某一项收益。对照非经常性损益明细，剔除一次性影响后再判断盈利能否维持。'}`]);
  }
  if (row.industrial && [ttm.cash, ttm.capex].every(Number.isFinite) && ttm.capex >= 0) {
    const balance = ttm.cash - ttm.capex;
    ideas.push(['巴菲特｜经营现金能覆盖投入吗？', `近四季经营现金 ${screenAmount(ttm.cash)}，减购建长期资产付现 ${screenAmount(ttm.capex)}，${balance < 0 ? '缺口' : '剩余'} ${screenAmount(Math.abs(balance))}。${balance < 0 ? '拆开维持性支出和扩产。若新产能投产后现金仍未增加，就要质疑投入回报。' : '若现金靠延长付款或压低必要维护支出积累，这部分不能视作可分配盈余。'} 这不是所有者盈余估算。`]);
  }
  if (row.industrial) {
    const key = row.flags.includes('receivables') ? 'receivables' : row.flags.includes('inventory') ? 'inventory' : null;
    if (key) ideas.push(['霍华德·马克斯｜先看下行风险', `期末${key === 'inventory' ? '存货' : '应收账款'}增长 ${screenPct(rates[key])}，比累计营收增速高 ${screenGap(rates[key] - rates.revenue)}。${key === 'inventory' ? '区分原料备货和滞销成品。若下季库存下降、毛利稳定且收现改善，积压假设减弱。' : '检查账龄、信用政策和期后收款。如果回款恢复且长账龄占比没有上升，放宽信用换增长的解释就减弱。'}`]);
  }
  return `<h3>大师方法交叉检验</h3><p class="subtle">火眼基于公开数据推演，不是本人发言或买卖建议。${row.industrial ? '' : '金融或行业未确认，不套用一般企业的经营现金判断。'}</p>
    ${ideas.map(([title, detail]) => `<details class="ms-idea"><summary>${esc(title)}</summary><p>${esc(detail)}</p></details>`).join('') || '<p>可比数据不足，暂不推演。</p>'}`;
}

function screenDiscrepancies(row, cumulative, report) {
  if (!report || report.synthetic) return '';
  const {code, year} = reportTitle(report);
  const quarter = (report.interim || report.interim_view)?.quarter || 4;
  if (code !== row.code || `${year}Q${quarter}` !== row.period) return '';
  const checks = researchMetrics(report, 'cumulative', annualOverviewKeys).flatMap(metric => {
    const key = metric.key === 'deducted_profit' ? 'core' : metric.key;
    const amount = cumulative[key];
    if (!metric.sources.length || !Number.isFinite(metric.value) || !Number.isFinite(amount) || Math.abs(metric.value - amount) < 1) return [];
    const exact = value => value.toLocaleString('zh-CN', {maximumFractionDigits: 2});
    return [[key === 'revenue' ? '营收 / 营业总收入' : screenMetrics[key], exact(metric.value), exact(amount)]];
  });
  return checks.length ? `<div class="ms-idea"><b>当前报告与公开三表有差异</b><p>以下按累计金额对照（元）。营业收入与营业总收入范围可能不同，也需核查后续重述及原文识别。下方只用公开三表，不覆盖原报告。</p>${screenTable(['项目', '当前报告', '公开三表'], checks)}</div>` : '';
}

function screenRevisions(item) {
  const labels = {...screenMetrics, inventory: '存货', receivables: '应收'};
  return (item.revisions || []).map(prior => `<p>本机旧快照 ${esc(prior.observed.slice(0, 10))} · 公告 ${esc(prior.document)}：${Object.entries(prior.amounts).map(([key, amount]) => `${esc(labels[key])} ${screenAmount(amount)}`).join('，') || '金额相同，版本或日期变化'}。非首发数据。</p>`).join('');
}

function screenDetail({row, history, samples, synced, bridge, review}, report) {
  const figures = Object.entries(screenMetrics).map(([key, label]) => [label, screenAmount(row.quarter[key]), screenPct(row.yoy[key]), screenPct(row.qoq[key]), screenAmount(row.ttm[key])]);
  const peer = (key, label) => `${label}：本公司 ${screenPct(row.yoy[key])}，其余 ${row.peers[key].count} 家中位数 ${screenPct(row.peers[key].median)}，差 ${screenGap(row.peers[key].gap)}`;
  const trend = history.map(item => item.missing ? [esc(item.period), '未匹配', '—', '—', '—'] : [esc(item.period), ...['revenue', 'profit', 'core', 'cash'].map(key => screenAmount(item.quarter[key]))]);
  const sources = history.filter(item => !item.missing).map(item => `<details><summary>${esc(item.period)} · 巨潮 ${esc(item.date)}${item.revisions?.length ? ' · 有历史版本' : ''}</summary>${screenRevisions(item)}
    <p>累计：${Object.entries(screenMetrics).map(([key, label]) => `${label} ${screenAmount(item.cumulative[key])}`).join('，')}。期末应收 ${screenAmount(item.receivables)}，存货 ${screenAmount(item.inventory)}。</p>
    <p>东方财富表中公告日：利润 ${esc(item.notice.INCOME)} / 现金 ${esc(item.notice.CASHFLOW)} / 资产负债 ${esc(item.notice.BALANCE)}。${Object.values(item.notice).some(day => day > item.date) ? '含后续更新，可能不同于首发。' : ''}</p>${marketLink(item.url, '巨潮原文')}</details>`).join('');
  return `<h3>${esc(row.name)} · ${esc(row.code)} · ${esc(row.period)}</h3><p>${screenFlags(row)}</p>
    <p class="subtle">公开三表快照 · ${esc(synced.slice(0, 10))} 同步。${row.kind === 'annual' ? '年报拆出第四季度，近四季为全年。' : ''} 可能含后续重述，不替代原文核对。</p>
    ${screenDiscrepancies(row, history[0].cumulative, report)}
    ${businessReview(review)}
    ${review?.checks?.length ? `<div class="ms-pin"><button type="button" class="btn" data-action="pin-review">保存判断，下一季复盘</button><small>检验${review.checks.map(item => esc(item.label)).join('、')}是否延续本季同比方向。仅保存在当前浏览器。</small></div>` : ''}
    <details><summary>市值倒推 · 回报与利润率压力测试</summary>${row.industrial && row.ttm.core > 0 && row.ttm.revenue > 0
      ? reversePanel({profit:row.ttm.core, revenue:row.ttm.revenue}, '公开三表近四季 · C 级基数')
      : '需要可比的正数近四季营业总收入与扣非归母利润。金融及行业未确认企业不使用这套收入倒推。'}</details>
    ${screenTable(['项目', '本季', '同比', '环比', '近四季'], figures)}
    ${bridge ? `<h3>归母净利为什么变了？</h3><p>单季同比变化 ${screenAmount(bridge.change)}。固定去年同期归母净利率 ${screenPct(bridge.prior)}，收入变化贡献 ${screenAmount(bridge.sales)}；净利率变为 ${screenPct(bridge.current)}，贡献 ${screenAmount(bridge.margin)}。</p><p class="subtle">这是算术拆分，不等于因果。${Math.abs(bridge.sales) > Math.abs(bridge.margin) ? '收入项影响更大，需核对量价和并表范围。' : '利润率项影响不小，需核对成本、费用、税率和非经常损益。'}</p>` : ''}
    <h3>${esc(row.industry || '未确认行业')} · 同行单季同比</h3><p>${peer('revenue', '营收')}<br>${peer('profit', '归母')}</p>
    ${samples.length ? `<details><summary>看营收规模最接近的 ${samples.length} 家（不是全部样本）</summary>${screenTable(['公司', '单季营收', '营收同比', '归母同比'], samples.map(item => [screenButton(item), screenAmount(item.quarter.revenue), screenPct(item.yoy.revenue), screenPct(item.yoy.profit)]))}</details>` : ''}
    ${screenChallenges(row, review)}<h3>单季变化</h3>${screenTable(['报告期', '营业总收入', '归母', '扣非', '经营现金'], trend)}
    <p>上季营收同比 ${screenPct(row.prior_growth)} → 本季 ${screenPct(row.yoy.revenue)}。累计营收同比 ${screenPct(row.rates.revenue)}，期末应收同比 ${screenPct(row.rates.receivables)}，存货同比 ${screenPct(row.rates.inventory)}。</p>
    ${screenMethod()}<details><summary>逐期查看累计数、更新日期和原文</summary>${sources}</details>
    <div class="market-actions">${marketLink(row.url, '本期原文')}${catalogImportButton(row, '导入并深读本期')}</div><p id="market-import-status" role="status"></p>`;
}

function openScreenDetail(code, period) {
  activeMarketReview = null;
  openModal('单季与同行核对', '<div class="modal-body ms-detail" id="screen-detail" aria-live="polite"></div>');
  const report = state.view === 'workspace' ? state.report : null;
  const node = $('#screen-detail');
  return marketInto(node, async () => {
    const data = await marketApi(`screen/${encodeURIComponent(code)}?period=${encodeURIComponent(period)}`);
    if (node.isConnected) activeMarketReview = data;
    return screenDetail(data, report);
  }, '正在比较同报告期、同行业的公司…');
}
