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

function productBreakdown(data) {
  const {rows, period, requested, symbol, financial} = data;
  const timing = period === requested ? `${period} 累计` : `${requested} 未列产品，以下仅参考 ${period} 累计，不能作为本季实绩`;
  const driver = rows.find(item => item.name === data.driver);
  const leader = rows.find(item => !item.offset && !/^(?:其他|其它|未分配|未分类|未列明|未披露)/.test(item.name));
  const columns = ['产品 / 业务', '累计收入', '来源占比', '收入同比增量'];
  if (!financial) columns.push('毛利率', '毛利同比增量');
  const table = screenTable(columns, rows.map(item => {
    const cells = [esc(item.name), screenAmount(item.sales), screenPct(item.share), screenAmount(item.change)];
    if (!financial) cells.push(screenPct(item.margin), screenAmount(item.gross_change));
    return cells;
  }));
  const total = data.complete ? `产品净合计 ${screenAmount(data.total)}，三表营业总收入 ${screenAmount(data.revenue)}。` +
    (Math.abs(data.gap) >= 1 ? `两者相差 ${screenAmount(Math.abs(data.gap))}，先查业务范围及后续调整，不据此归因全公司。` : '两个来源在 1 元以内相符。') :
    `分项未核齐${data.skipped ? `，已排除 ${data.skipped} 个异常或重复项目` : ''}，不计算公司合计。`;
  const business = leader ? `<p>已列明的具体业务中，<b>${esc(leader.name)}</b> 收入最大，来源列示占比 ${screenPct(leader.share)}。${leader.change == null ? '没有同名同期对照，不把更名当作新增。' : `较上年同期变动 ${screenAmount(leader.change)}。`}</p>` : '';
  const test = driver ? `<div class="ms-idea"><b>${esc(driver.name)} · 毛利为什么变了？</b>
    <p>在 ${data.comparable} 个可比项目中，毛利变动绝对额最大。收入由 ${screenAmount(driver.previous_sales)} 变为 ${screenAmount(driver.sales)}，毛利率由 ${screenPct(driver.previous_margin)} 变为 ${screenPct(driver.margin)}。</p>
    <p>按上年同期毛利率，收入变化贡献 ${screenAmount(driver.sales_effect)}；按本期收入，毛利率变化贡献 ${screenAmount(driver.margin_effect)}。两项合计 ${screenAmount(driver.gross_change)}。</p>
    <p>${Math.abs(driver.sales_effect) > Math.abs(driver.margin_effect) ? '收入项影响更大。需要用出货量与成交单价分辨放量和提价。' : '毛利率项影响更大。先核对原料成本、产品组合和产能利用率，不能仅凭毛利率认定定价权。'}若毛利率下降 1 个百分点，收入不变时毛利将减少 ${screenAmount(driver.sales / 100)}。</p></div>` :
    `<p>${financial ? '金融或行业未确认，展示分部收入，不套用工业企业毛利率。' : '无可归因的同名毛利变化。未列成本、项目更名或勾稽不符时不推算。'}</p>`;
  const link = /^(SH|SZ|BJ)\d{6}$/.test(symbol) ? `<a class="btn" href="https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/Index?type=web&amp;code=${symbol}" target="_blank" rel="noopener noreferrer">东方财富 F10 ↗</a>` : '';
  return `<h3>${esc(timing)}</h3>${business}${table}<p>${esc(total)}</p>${test}
    <p class="subtle">C 级公开分项 · D 级拆算。只匹配同名同期间，不累加“其中”子项。“其他”和内部抵销不作驱动归因。来源可能有重述；同名不保证范围相同。</p>
    <div class="market-actions">${link}${marketLink(data.url, `${esc(period)} 原文`)}${marketLink(data.prior_url, `${esc(data.prior_period)} 原文`)}</div>`;
}

async function loadPublicEvidence(button, endpoint, renderEvidence, loading) {
  const row = activeMarketReview?.row;
  const node = button.nextElementSibling;
  if (!row || !node) return;
  button.disabled = true;
  try {
    await marketInto(node, async () => {
      const data = await marketApi(`${endpoint}/${row.code}?period=${row.period}`, {method:'POST'});
      if (data.document !== row.id || data.code !== row.code || data.requested !== row.period) throw new Error('公告或期间变化，请重新打开公司。');
      return renderEvidence(data, activeMarketReview);
    }, loading);
  } finally { button.disabled = false; }
}

function capacityReading(data, context) {
  const link = /^https:\/\/www\.stats\.gov\.cn\/sj\/zxfb\/\d{6}\/t\d{8}_\d+\.html$/.test(data.url || '')
    ? `<a class="btn" href="${esc(data.url)}" target="_blank" rel="noopener noreferrer">国家统计局原表 ↗</a>` : '';
  if (data.status !== 'matched') {
    const reason = {unmapped:'没有可靠的统计局行业对应项，不用全国平均数替代。', later:'统计表晚于本版财报披露日，未引入。'};
    return `<p>${reason[data.status] || '未取得可核对的同期行业数据。'}</p>${link}`;
  }
  const {breadth, row} = context;
  const median = row.peers.revenue.median;
  const evidence = [];
  if (Number.isFinite(median)) {
    if (data.delta < 0 && median > 0) evidence.push('同行收入中位数增长，但大类产能利用率下降。要区分价格抬升、供给扩张和子行业分化，不能直接认定供不应求。');
    else if (data.delta > 0 && median > 0) evidence.push('同行收入与大类利用率均上行。再查实物销量和期后库存，排除渠道提前备货。');
    else if (data.delta < 0 && median <= 0) evidence.push('同行收入增速中位数非正，大类利用率下降。优先核实新增供给和订单消化，不能断言行业已见底。');
    else evidence.push('两项数据不足以确认需求回升，还要核对价格、产量和终端订单。');
  }
  if (breadth?.inventory_gap > 0) evidence.push(`同行存货增速相对累计营收偏快 ${screenGap(breadth.inventory_gap)}，关注产成品和跌价准备。`);
  return `<div class="ms-idea"><b>${esc(data.sector)} · ${esc(data.period)} 单季利用率 ${screenPct(data.rate)}，同比 ${screenGap(data.delta)}</b>
    <p>${esc(evidence.join('') || '同业数据不足，暂不判断供需方向。')}</p><small>${esc(data.published)} 发布 · 统计局大类仅作背景，不是公司开工率或细分市场份额。</small> ${link}</div>`;
}

function industryBreadth(breadth) {
  if (!breadth || breadth.count < 3) return '<p>同行可比样本少于 3 家，不判断增长覆盖面。</p>';
  const spread = breadth.inventory_gap == null ? '' : `同一批中有 ${breadth.inventory_count} 家可核对存货，期末存货同比减累计营收同比的中位数为 ${screenGap(breadth.inventory_gap)}。`;
  return `<p>剔除本公司，${breadth.count} 家可比同行中有 ${breadth.growing} 家单季营收增长（${screenPct(100 * breadth.growing / breadth.count)}）。${spread}</p><small>收入含价格和结构变化，存货含原料与在产品，两者不能代替行业销量或终端库存。</small>`;
}

function screenDetail({row, history, samples, synced, bridge, review, breadth}, report) {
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
    ${state.status?.workspace === 'local' ? `<section class="ms-products"><button class="btn" data-action="screen-products">查产品收入与毛利贡献</button><div aria-live="polite"><small>按需查询东方财富 F10，只发送公开证券代码，不上传财报。</small></div></section>` : ''}
    ${review?.checks?.length ? `<div class="ms-pin"><button type="button" class="btn" data-action="pin-review">保存判断，下一季复盘</button><small>检验${review.checks.map(item => esc(item.label)).join('、')}是否延续本季同比方向。仅保存在当前浏览器。</small></div>` : ''}
    <details><summary>市值倒推 · 回报与利润率压力测试</summary>${row.industrial && row.ttm.core > 0 && row.ttm.revenue > 0
      ? reversePanel({profit:row.ttm.core, revenue:row.ttm.revenue}, '公开三表近四季 · C 级基数', row)
      : '需要可比的正数近四季营业总收入与扣非归母利润。金融及行业未确认企业不使用这套收入倒推。'}</details>
    ${screenTable(['项目', '本季', '同比', '环比', '近四季'], figures)}
    ${bridge ? `<h3>归母净利为什么变了？</h3><p>单季同比变化 ${screenAmount(bridge.change)}。固定去年同期归母净利率 ${screenPct(bridge.prior)}，收入变化贡献 ${screenAmount(bridge.sales)}；净利率变为 ${screenPct(bridge.current)}，贡献 ${screenAmount(bridge.margin)}。</p><p class="subtle">这是算术拆分，不等于因果。${Math.abs(bridge.sales) > Math.abs(bridge.margin) ? '收入项影响更大，需核对量价和并表范围。' : '利润率项影响不小，需核对成本、费用、税率和非经常损益。'}</p>` : ''}
    <h3>${esc(row.industry || '未确认行业')} · 同行单季同比</h3><p>${peer('revenue', '营收')}<br>${peer('profit', '归母')}</p>
    ${industryBreadth(breadth)}
    ${state.status?.workspace === 'local' && row.industrial ? '<section class="ms-products"><button class="btn" data-action="screen-capacity">核对行业产能利用率</button><div aria-live="polite"><small>查询国家统计局同期原表，与同行增长和库存交叉检查。</small></div></section>' : ''}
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
