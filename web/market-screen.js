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
    ${data.unmatched_count ? `<details><summary>另有 ${data.unmatched_count} 份公告未匹配三表 · 查看原件</summary><p>仅列前 30 份，可按代码搜索。可能缺表或版本不一致，不计入财务筛选。</p>${data.unmatched.map(item => `<p>${esc(item.code)} · ${esc(item.name)} · ${esc(item.date)} ${marketLink(item.url)}</p>`).join('')}</details>` : ''}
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
  const context = activeMarketReview;
  const row = context?.row;
  const node = button.nextElementSibling;
  if (!row || !node?.isConnected || button.disabled) return;
  button.disabled = true;
  delete context[endpoint];
  context.evidenceStatus ??= {};
  context.evidenceStatus[endpoint] = '查询中';
  refreshEvidenceDebate(context);
  try {
    await marketInto(node, async () => {
      const data = await marketApi(`${endpoint}/${row.code}?period=${row.period}`, {method:'POST'});
      if (context !== activeMarketReview || !node.isConnected) return '';
      if (data.document !== row.id || data.code !== row.code || data.requested !== row.period) throw new Error('公告或期间变化，请重新打开公司。');
      const output = renderEvidence(data, context);
      context[endpoint] = data;
      context.evidenceStatus[endpoint] = evidenceStatus(endpoint, data);
      return output;
    }, loading);
  } finally {
    button.disabled = false;
    if (!context[endpoint]) context.evidenceStatus[endpoint] = '未取得，可重试';
    refreshEvidenceDebate(context);
  }
}

function evidenceStatus(endpoint, data) {
  if (endpoint === 'long-review') return `连续 ${data.performance.count || 0} 年三表，${data.source_review_count || 0} 年报核对，${data.issues.length} 项缺口`;
  if (endpoint === 'annual-evidence') return `核对 ${data.reports.filter(report => report.status === 'read').length}/${data.reports.length} 份`;
  if (endpoint === 'operations') {
    const read = data.sources.filter(item => item.status === 'read').length;
    const incomplete = {unavailable:'，目录未取得', partial:'，分页不全'}[data.coverage] || '';
    return `读到 ${read}/${data.sources.length} 份${incomplete}`;
  }
  if (endpoint === 'products') return `${data.period} ${data.rows.length} 项${data.period !== data.requested ? '（前期参考）' : ''}`;
  if (endpoint === 'forensics') return `${data.tests.length} 项可核对`;
  return {matched:'已匹配', unmapped:'无可靠映射', later:'发布较晚，未用'}[data.status] || '缺表';
}

async function investigateCompany(button) {
  const context = activeMarketReview;
  const panel = button.closest('#screen-detail');
  if (!context || !panel || button.disabled) return;
  button.disabled = true;
  try {
    for (const [endpoint, renderEvidence] of [['products', productBreakdown], ['forensics', forensicReading], ['long-review', longReading], ['operations', operationsReading], ['capacity', capacityReading], ['annual-evidence', annualReading]]) {
      if (context !== activeMarketReview || !panel.isConnected || !modal.open) break;
      const target = panel.querySelector(`[data-action="screen-${endpoint}"]`);
      const partial = endpoint === 'operations' && (context.operations?.coverage !== 'scanned' || context.operations.sources.some(item => item.status !== 'read')) || endpoint === 'long-review' && context[endpoint]?.issues.some(issue => /未完整取得|不可核实|未取得/.test(issue)) || endpoint === 'long-review' && !context[endpoint]?.source_review_count;
      if (target && (!context[endpoint] || partial || context[endpoint].status === 'missing')) await loadPublicEvidence(target, endpoint, renderEvidence, '正在核对公开证据…');
    }
  } finally {
    button.disabled = false;
    button.textContent = '再次核对缺失证据';
  }
}

function operatingPage(url, page, label = '原文') {
  const pdf = officialPdf(url);
  if (!pdf || !Number.isInteger(page) || page <= 0) return '';
  return `<a class="evidence-tag" href="${pdf}#page=${page}" target="_blank" rel="noopener noreferrer">${label} · 第 ${page} 页 ↗</a>`;
}

function costScenario(tables, productIndex, inputIndex, usage) {
  const product = tables.sale[productIndex];
  const material = tables.purchase[inputIndex];
  if (!product || !material || !Number.isFinite(usage) || usage <= 0 || usage > 1e6) return null;
  if (![product, material].every(item => item.unit === '单位见原表' || item.unit.startsWith('元/'))) return null;
  if (![product.current, product.prior, material.current, material.prior].every(value => Number.isFinite(value) && value > 0)) return null;
  const selling = product.current - product.prior;
  const cost = (material.current - material.prior) * usage;
  return {selling, cost, net:selling - cost, threshold:cost > 0 && selling > 0 ? selling / (material.current - material.prior) : null};
}

function costPanel(source) {
  const {sale, purchase} = source.tables;
  if (!sale?.length || !purchase?.length) return '';
  const options = items => items.map((item, index) => `<option value="${index}">${esc(item.name)}（${esc(item.unit)}）</option>`).join('');
  return `<details><summary>售价变动能覆盖原料涨价吗？</summary><p>先查原表，确认产品确实耗用该原料，价格均以人民币计且税基可比。混合单位请按对应行确认。单耗指生产一单位产品消耗多少原料计价单位，例如吨 / 吨。</p>
    <form class="ms-cost" data-form="screen-cost" data-id="${esc(source.id)}">
      <label>产品<select name="product" required><option value="">选择产品</option>${options(sale)}</select></label>
      <label>原料<select name="material" required><option value="">选择原料</option>${options(purchase)}</select></label>
      <label>假设单耗<input name="usage" type="number" step="any" min="0.00000001" max="1000000" required></label>
      <label><input name="confirmed" type="checkbox" required> 已核对用途、单位和计价口径</label><button class="btn" type="submit">试算成本传导</button>
    </form><div aria-live="polite"></div></details>`;
}

function renderCostScenario(form) {
  const source = activeMarketReview?.operations?.sources.find(item => item.id === form.dataset.id);
  if (!source || !form.isConnected) return;
  const {product, material, usage, confirmed} = form.elements;
  const result = confirmed.checked && costScenario(source.tables, product.value, material.value, usage.valueAsNumber);
  const output = form.nextElementSibling;
  if (!result) { output.textContent = '请核对所选项目和单耗。'; return; }
  const amount = value => `${value.toLocaleString('zh-CN', {maximumFractionDigits:4})} 元`;
  const sale = source.tables.sale[product.value], input = source.tables.purchase[material.value];
  const limit = result.threshold == null ? '' : `若采购价变动全部传入，单耗高于约 ${result.threshold.toPrecision(4)} 时，涨价不足以抵消这一项成本增加。`;
  output.innerHTML = `<p>假设每单位${esc(sale.name)}耗用 ${esc(usage.value)} 单位${esc(input.name)}，售价同比变动 ${amount(result.selling)}。${esc(limit)}</p>` +
    screenTable(['采购价变动传入比例','单位成本变化','售价变化扣除该项成本变化'], [0, .5, 1].map(ratio => [screenPct(ratio * 100), amount(result.cost * ratio), amount(result.selling - result.cost * ratio)])) +
    `<small>D 级情景 · 其他因素不变，仅改变当期结转比例，不是实际单耗或已实现毛利。未计产品组合、库存计价和其他成本。</small>${operatingPage(source.url,sale.page,'售价')}${operatingPage(source.url,input.page,'原料')}`;
}

function timelineReading(timeline) {
  if (!timeline) return '';
  if (timeline.status === 'unavailable') return '<p>项目历史查询失败，不代表没有后续公告。</p>';
  const grouped = new Map();
  for (const event of timeline.events) {
    const key = event.group || `未归组 · ${event.id}`;
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(event);
  }
  const groups = [...grouped].sort((left,right) => right[1].length - left[1].length);
  const items = groups.map(([name, events]) => `<div class="ms-idea">${events.length > 1 ? `<b>同名线索 · ${esc(name)}</b>` : ''}${events.map(event => `<p>${esc(event.date)} · ${esc(event.label)} · ${esc(event.title)} ${marketLink(event.url)}</p>`).join('')}</div>`);
  return `<details><summary>两年订单与项目时间线 · ${timeline.events.length} 条${timeline.status === 'partial' ? '（不完整）' : ''}</summary><small>仅根据公告标题归组，最多查 10 页并保留最近 60 条。项目名称相同不保证是同一合同，阶段须回到原文确认。</small>${items.join('')}</details>`;
}

function operationsReading(data) {
  const status = {unavailable:'公告查询失败，仅尝试定期报告。',partial:'分页未核全，仅显示已取得的线索。',scanned:'已扫描查询窗口，按标题择取原件。'};
  const topics = {order:'订单',project:'项目与产能',prices:'价格与成本',demand:'供需',supply:'原料与外部供给',moat:'竞争力与治理'};
  const documents = data.sources.map(source => {
    const {volume = [], purchase = [], sale = []} = source.tables;
    const page = number => operatingPage(source.url, number);
    const prices = (label, items) => items.length ? `<h4>${label}</h4>${screenTable(['项目','单位','上年同期','本期','同比','出处'], items.map(item => [esc(item.name),esc(item.unit),esc(item.prior),esc(item.current),screenPct(item.change),page(item.page)]))}` : '';
    const output = volume.length ? `<h4>产销核对</h4>${screenTable(['产品','单位','产量','销量','上年销量','销量同比','销量 / 产量','出处'], volume.map(item => [esc(item.name),esc(item.unit),esc(item.output),esc(item.sales),esc(item.previous_sales ?? '—'),screenPct(item.sales_change),screenPct(item.sold_rate),page(item.page) + operatingPage(source.prior_url, item.prior_page, '上年')]))}` : '';
    const drivers = volume.filter(item => item.bridge).map(item => [esc(item.name),screenAmount(item.bridge.change),screenAmount(item.bridge.volume),screenAmount(item.bridge.price),screenAmount(item.bridge.residual),page(item.bridge.price_page)]);
    const bridge = volume.length ? `<h4>收入变化来自放量还是提价？</h4><p>可拆 ${drivers.length} / ${volume.length} 项。缺同期、单位不一致或金额核对未通过的项目不拆。</p>
      ${drivers.length ? screenTable(['产品','收入变动','销量贡献','均价贡献','未解释差额','均价来源'],drivers) : ''}
      <small>按上年均价算销量贡献，按本期销量算均价贡献；差额保留不分摊。均价含产品组合影响，不是纯提价。只计算两期量价与收入偏差均不超过 0.5% 的同名项。</small>` : '';
    const quotes = source.excerpts.map(item => `<div class="ms-idea"><b>${esc(topics[item.topic])} · ${esc(item.stage)}</b><p>${esc(item.text)}</p>${page(item.page)}</div>`).join('');
    const note = source.status === 'read' ? `读取前 ${source.pages} / ${source.total} 页文字层` : source.status === 'unverified' ? '证券代码或报告期未确认，未引用' : '未读到可用文字，请看原件';
    const contracts = source.contracts ? `<p>累计新签合同总额 ${screenAmount(source.contracts.amount)}，同比 ${screenPct(source.contracts.growth)}。不等于已确认收入或在手余额。${page(source.contracts.page)}</p>` : '';
    const hasTable = output || purchase.length || sale.length || contracts;
    return `<details${hasTable ? ' open' : ''}><summary>${esc(source.date)} · ${esc(source.title)}</summary><small>${esc(note)}</small>
      ${contracts}${output}${prices('产品售价', sale)}${prices('原料采购价', purchase)}${bridge}${costPanel(source)}${quotes || (!hasTable ? '<p>没有可自动判读的片段，不能据此认定没有订单或扩产。</p>' : '')}
      <div class="market-actions">${marketLink(source.url,'公告原件')}${marketLink(source.prior_url,'同期经营公告')}</div></details>`;
  });
  return `<p>截至 ${esc(data.cutoff)} 回看 183 天，命中 ${Number(data.count)} 条候选，选读最多 4 份及本期财报。${esc(status[data.coverage])}</p>
    <p class="subtle">按各份公告标题和原表口径阅读，累计不是单季。B 级原文摘录经过空白整理和截短，阶段为关键词线索；D 级拆算不代表审计结论。采购价不等于耗用成本，产销差不等于库存变动。</p>${timelineReading(data.timeline)}${documents.join('')}`;
}

function operatingConflict(context, top, signed) {
  const {row, capacity, breadth} = context;
  const findings = [];
  if (top && Math.sign(top.bridge.volume) * Math.sign(top.bridge.price) < 0) {
    const positive = Math.max(top.bridge.volume, top.bridge.price);
    const negative = -Math.min(top.bridge.volume, top.bridge.price);
    const kind = top.bridge.price > 0 ? '均价上涨' : '销量增长';
    const loss = top.bridge.price > 0 ? '缩量' : '均价下降';
    findings.push(`${top.name}：${kind}增加 ${screenAmount(positive)}，${loss}减少 ${screenAmount(negative)}。正贡献相当于负贡献的 ${screenPct(positive / negative * 100)}。计入差额 ${screenAmount(top.bridge.residual)} 后，该项累计收入变动 ${screenAmount(top.bridge.change)}，不是全公司收入变化。`);
  }
  if (signed && Number.isFinite(row.rates?.revenue)) {
    const gap = signed.contracts.growth - row.rates.revenue;
    findings.push(`累计新签增速比营收增速${gap >= 0 ? '高' : '低'} ${Math.abs(gap).toFixed(2)} 个百分点。${gap > 0 ? '若新增订单能转入收入，下期应看到交付及回款跟进；否则查工期和合同变更。' : '核对是否靠前期积压订单支撑收入，不能据此断定新需求走弱。'}`);
  }
  if (capacity?.status === 'matched' && breadth?.count >= 3 && capacity.delta < 0 && breadth.growing > breadth.count / 2) {
    findings.push(`单季有 ${breadth.growing}/${breadth.count} 家同行增收，但行业大类利用率下滑 ${Math.abs(capacity.delta).toFixed(2)} 个百分点。${breadth.inventory_gap > 0 ? '同行存货增速普遍偏快，先排除渠道备货和新增产能。' : '要用同类产品销量验证需求，不能把收入增长等同于产能紧张。'}`);
  }
  return findings.length ? `<section class="ms-verdict"><b>最需要解释的分歧</b>${findings.map(text => `<p>${esc(text)}</p>`).join('')}</section>` : '';
}

function evidenceDebate(context) {
  const {operations, capacity, products, row} = context;
  const sources = operations?.sources || [];
  const operating = sources.find(item => item.tables.volume?.length || item.tables.sale?.length || item.tables.purchase?.length);
  const views = [];
  const references = (topic) => sources.flatMap(source => source.excerpts.filter(item => item.topic === topic).map(item => ({...item, url:source.url})));
  const volume = operating?.tables.volume || [];
  const top = volume.filter(item => item.bridge).sort((left, right) => Math.abs(right.bridge.change) - Math.abs(left.bridge.change))[0];
  if (top) {
    const price = operating.tables.sale.find(item => item.name === top.name);
    const test = price.change > 0 && top.sales_change < 0 ? '涨价与缩量同时发生，不能把涨价理解成需求扩张。下期若销量恢复且售价不回落，再重评。' : '用下一期销量、渠道库存和回款验证，排除低基数及产品组合变化。';
    const required = top.previous_sales * price.prior / price.current;
    views.push(['彼得·林奇 · 增长来源', `${top.name}在已拆分项目中收入变动绝对额最大。销量同比 ${screenPct(top.sales_change)}，均价同比 ${screenPct(price.change)}。按本期均价，要持平上年量价乘积需卖出约 ${required.toFixed(2)} ${top.unit}，实际 ${top.sales} ${top.unit}。${test}`, operatingPage(operating.url,top.page) + operatingPage(operating.url,price.page,'均价') + operatingPage(operating.prior_url,top.prior_page,'同期')]);
  } else if (volume.length) {
    const comparable = volume.filter(item => Number.isFinite(item.sales_change));
    const rising = comparable.filter(item => item.sales_change > 0).length;
    const below = volume.filter(item => item.sales < item.output).length;
    views.push(['彼得·林奇 · 出货与需求', `${volume.length} 个产销项目中有 ${below} 个销量低于产量。${comparable.length ? `有同期销量的 ${comparable.length} 项中 ${rising} 项增长。` : '没有可比同期销量。'}核对内部使用、渠道库存和退货；缺可勾稽的售价与收入，不能把增收归给放量。`, operatingPage(operating.url,volume[0].page)]);
  }
  const costs = operating?.tables.purchase || [];
  const input = [...costs].sort((left, right) => Math.abs(right.change) - Math.abs(left.change))[0];
  if (input) {
    const up = costs.filter(item => item.change > 0).length;
    views.push(['段永平 · 成本能否转嫁', `${costs.length} 项采购价中 ${up} 项上涨，变动幅度最大的是${input.name}（${screenPct(input.change)}）。缺配方单耗、采购权重和库存时滞，不能把原料涨幅直接从售价涨幅中相减。用后续同产品毛利率和销量检验转嫁能力。`, operatingPage(operating.url,input.page)]);
  }
  const orders = references('order');
  const signed = sources.find(item => item.contracts);
  if (orders.length || signed) {
    const test = row.flags?.includes('receivables') && row.rates ? `期末应收同比 ${screenPct(row.rates.receivables)}，高于累计收入同比 ${screenPct(row.rates.revenue)}，先查验收和回款。` : '核对合同负债、交付验收和后续收款，不把意向或中标额计入收入。';
    const basis = signed ? `累计新签 ${screenAmount(signed.contracts.amount)}，同比 ${screenPct(signed.contracts.growth)}。${Number.isFinite(row.rates?.revenue) ? `同期营收同比 ${screenPct(row.rates.revenue)}，两者有交付时差，不能直接估算转化率。` : ''}` : `检索到“${orders[0].stage}”：${orders[0].text.slice(0,90)}。`;
    views.push(['查理·芒格 · 订单如何落空', `${basis}${test} 若合同被取消、延期或收入增长未带动现金改善，应降低对订单兑现的判断。`, signed ? operatingPage(signed.url,signed.contracts.page) : operatingPage(orders[0].url,orders[0].page)]);
  }
  const projects = references('project').filter(item => /扩产|扩建|试生产|达产|投产|产线|生产线|开工建设|设计产能|项目总投资|项目延期|项目终止/.test(item.text));
  if (projects.length && row.industrial && [row.ttm?.cash,row.ttm?.capex].every(Number.isFinite) && row.ttm.capex >= 0) {
    const balance = row.ttm.cash - row.ttm.capex;
    const stress = balance - Math.abs(row.ttm.cash) * .2;
    views.push(['巴菲特 · 扩产要用谁的钱', `公告线索为“${projects[0].stage}”：${projects[0].text}。近四季经营现金减购建付现为 ${screenAmount(balance)}。若经营现金恶化其绝对额的 20%，购建不变，余量为 ${screenAmount(stress)}。${stress < 0 ? '先核对融资来源、利息与偿债节奏。' : '正余量也不代表项目已经产生回报。'} 区分参股、并表及自有项目，后续核实转固、折旧与新增回款。`, operatingPage(projects[0].url,projects[0].page)]);
  }
  if (capacity?.status === 'matched') {
    const gap = row.peers?.revenue?.gap;
    views.push(['霍华德·马克斯 · 周期反证', `${capacity.sector}单季利用率同比 ${screenGap(capacity.delta)}。${Number.isFinite(gap) ? `公司单季营收增速相对同行中位数 ${screenGap(gap)}。` : ''}${capacity.delta < 0 ? '行业利用率下降，压力测试新增产能与降价同时发生时的利润。' : '复核扩产后的竞争格局，利用率并不保证未来售价。'} 大类数据不能证明本公司处于周期顶部或底部。`, '']);
  }
  const driver = products?.rows.find(item => item.name === products.driver && Number.isFinite(item.margin));
  if (driver) views.push(['格雷厄姆 · 盈利缓冲', `${products.period} 累计${driver.name}毛利率为 ${screenPct(driver.margin)}。若再下降 2 个百分点且收入不变，毛利减少 ${screenAmount(driver.sales * .02)}。这是压力情景，不能替代净利润或估值安全边际。`, marketLink(products.url,'报告原件')]);
  const bank = context['annual-evidence']?.reports[0];
  if (bank?.ratios.length) views.push(['银行 · 息差与资产质量',`${bank.year} 年度：${bank.ratios.map(item => `${item.label} ${screenPct(item.current)}（同比 ${screenGap(item.delta)}）`).join('；')}。年度比率不是本季比率。`,marketLink(bank.url,'年报原件')]);
  if (!views.length) return '<p class="subtle">没有可补充的量价、订单、产能或分项推演。其他已取得的证据仍可查看，缺数不推断。</p>';
  return `${operatingConflict(context,top,signed)}<h4>大师方法 · 用新证据复核</h4><small>火眼按公开方法推演，不是本人发言。不同报告期不合并计算。</small>${views.map(([name, text, link]) => `<div class="ms-idea"><b>${esc(name)}</b><p>${esc(text)}</p>${link}</div>`).join('')}`;
}

function refreshEvidenceDebate(context) {
  const node = $('#ms-evidence-debate');
  if (!node || context !== activeMarketReview) return;
  const labels = {operations:'巨潮', capacity:'行业产能', products:'产品分项', forensics:'排雷', 'annual-evidence':'年报','long-review':'长期记录'};
  const status = Object.entries(labels).filter(([key]) => !['capacity','forensics'].includes(key) || context.row.industrial)
    .map(([key, label]) => `${label}：${context.evidenceStatus[key] || '未查'}`).join(' · ');
  node.innerHTML = `<p class="subtle">${esc(status)}</p>${evidenceDebate(context)}`;
  refreshResearchNote(context);
}

function capacityReading(data, context) {
  const source = url => /^https:\/\/www\.stats\.gov\.cn\/sj\/zxfb\/\d{6}\/t\d{8}_\d+\.html$/.test(url || '')
    ? `<a class="btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">国家统计局原表 ↗</a>` : '';
  const link = source(data.url);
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
  const trend = data.history ? `<p>${esc(data.phase)}</p>${screenTable(['报告期','利用率','同比','来源'], data.history.map(item => [esc(item.period),screenPct(item.rate),screenGap(item.delta),source(item.url)]))}` : '';
  return `<div class="ms-idea"><b>${esc(data.sector)} · ${esc(data.period)} 单季利用率 ${screenPct(data.rate)}，同比 ${screenGap(data.delta)}</b>${trend}
    <p>${esc(evidence.join('') || '同业数据不足，暂不判断供需方向。')}</p><small>${esc(data.published)} 发布 · 统计局大类仅作背景，不是公司开工率或细分市场份额。</small> ${link}</div>`;
}

function industryBreadth(breadth) {
  if (!breadth || breadth.count < 3) return '<p>同行可比样本少于 3 家，不判断增长覆盖面。</p>';
  const spread = breadth.inventory_gap == null ? '' : `同一批中有 ${breadth.inventory_count} 家可核对存货，期末存货同比减累计营收同比的中位数为 ${screenGap(breadth.inventory_gap)}。`;
  return `<p>剔除本公司，${breadth.count} 家可比同行中有 ${breadth.growing} 家单季营收增长（${screenPct(100 * breadth.growing / breadth.count)}）。${spread}</p><small>收入含价格和结构变化，存货含原料与在产品，两者不能代替行业销量或终端库存。</small>`;
}

function annualReading(data) {
  if (!data.reports.length) return '<p>截至该报告披露日，没有同主体可用年报。</p>';
  return `<p>截至 ${esc(data.cutoff)} 可用的最近两份年报。目标不等于承诺；只对明确的营业收入金额与次年同名指标作算术比较，不据此判断诚信。摘录不代表已审计结论。</p>` + data.reports.map(report => {
    if (report.status !== 'read') return `<p>${esc(report.year)} 年报：${report.status === 'unverified' ? '代码或年度未确认' : '未读到原文'} ${marketLink(report.url)}</p>`;
    const ratios = report.ratios.length ? screenTable(['银行指标','本年','上年','变化','原文'],report.ratios.map(item => [esc(item.label),screenPct(item.current),screenPct(item.prior),screenGap(item.delta),operatingPage(report.url,item.page)])) : '';
    const plans = report.plans.map(plan => `<div class="ms-idea"><b>${esc(plan.year)} · ${esc(plan.category)}</b><p>${esc(plan.text)}</p>${operatingPage(report.url,plan.page,'计划')}
      ${Number.isFinite(plan.actual) ? `<p>营业收入目标${plan.strict ? '超过' : ''} ${screenAmount(plan.target)}，实际 ${screenAmount(plan.actual)}，差额 ${screenAmount(plan.gap)}，${plan.met ? '达到' : '未达到'}。需复核合并范围变化。</p>${operatingPage(plan.actual_url,plan.actual_page,'实际')}` : '<p>暂无可自动核对的同口径结果。</p>'}</div>`);
    return `<details><summary>${esc(report.year)} 年报 · ${report.leads.length} 类核查线索，${plans.length} 条经营计划</summary>
      <p>扫描 ${report.scanned}/${report.total} 页，${report.readable} 页有至少 30 字符。仅检索文字层，未命中不代表不存在。</p>${ratios}${(report.amounts || []).map(item=>`<p>${esc(noteAmountText(item))} ${operatingPage(report.url,item.page)}</p>`).join('')}${plans.join('')}
      ${report.leads.map(item => `<details><summary>${esc(item.label)} · ${esc(item.key)}</summary><p>…${esc(item.text)}…</p><p>${esc(item.check)}</p>${operatingPage(report.url,item.page)}</details>`).join('')}${marketLink(report.url)}</details>`;
  }).join('');
}

function forensicReading(data) {
  if (data.status !== 'matched') return '<p>行业口径不适用，不执行工业企业测试。</p>';
  const fields = {revenue:'营业总收入',cost:'营业成本',collected:'销售收现',cash:'经营现金',selling:'销售费用',admin:'管理费用',finance:'财务费用',receivables:'应收账款',inventory:'存货',payable:'应付账款',fixed:'固定资产',short:'短期借款',funds:'货币资金',assets:'总资产',debt:'总负债',equity:'权益'};
  const rows = data.rows;
  const table = screenTable(['项目', ...rows.map(item => esc(item.day))], Object.entries(fields).map(([key,label]) => [label, ...rows.map(item => screenAmount(item[key]))]));
  const signals = data.tests.map(test => `<p><b>${test.warning ? '优先查 · ' : ''}${esc(test.label)}：${screenAmount(test.value)}</b>。${esc(test.note)}</p>`);
  return `<p>东方财富公开三表 · 同期累计或期末。缺数不补零；差额按本期金额减上年金额乘收入倍数，方向仅提示核查，不判定舞弊。</p>${signals.join('')}<details><summary>核对原始金额与公告日期</summary>${table}${rows.map(item => `<p>${esc(item.day)} · 利润 / 现金 / 资产负债 ${esc(Object.values(item.notices).join(' / '))} ${marketLink(item.url)}</p>`).join('')}</details>`;
}

function valueChain(row, comparison) {
  if (!comparison) return '';
  const {near, ratios, median, drivers, groups} = comparison;
  const cluster = ratios ? `<p>按近四季购建付现率、经营现金率和扣非净利率选取同业。每项相差不超过 10 个百分点，取差距之和最小的 8 家，至少 3 家才算中位数。财务结构相近不等于产品相同。</p>
    ${screenTable(['企业','购建 / 营收','经营现金 / 营收','扣非 / 营收','单季营收同比'], [[esc(row.name), ...ratios.map(screenPct),screenPct(row.yoy.revenue)],...near.map(peer => [screenButton(peer),...peer.ratios.map(screenPct),screenPct(peer.rate)])])}` : '';
  const chain = groups.length ? screenTable(['位置','行业','单季增收家数','营收增速中位数','接近中位数的样本'],groups.map(group => [esc(group.side),esc(group.industry),`${group.growing}/${group.count}`,screenPct(group.median),screenButton(group.sample)])) : '';
  return `<details><summary>产业链与可比公司${Number.isFinite(median) ? ` · 相似组营收同比中位数 ${screenPct(median)}` : ''}</summary>${drivers ? `<p>优先查：${esc(drivers)}。上、下游为候选行业，不是已确认供销关系；样本可能含后续重述，不能以营收代替商品价格。</p>` : '<p>没有可靠的上下游行业映射，不强行指定供应商或客户。</p>'}${chain}${cluster}</details>`;
}

function researchNote(context) {
  const {row, review, products, operations, forensics, comparison, capacity, history} = context;
  const product = mainBusiness(products);
  const intro = product ? `${products.period} 累计分项中，${product.name}收入 ${screenAmount(product.sales)}，列示占比 ${screenPct(product.share)}。${products.period !== row.period ? '这是前期参考，不代表本季构成。' : ''}${!products.complete || Math.abs(products.gap) >= 1 ? '分项未与总收入核齐。' : ''}` : `尚未确认主营产品，先按${review.model.label}提出假设。`;
  const rows = history.slice(0,4).map(item => item.quarter || {});
  const tests = [];
  const add = (name, title, direction, evidence, challenge) => tests.push({name,title,direction,evidence,challenge});
  const current = row.quarter;
  const base = row.base;
  const industrial = row.industrial;
  const rates = row.rates;
  const comparable = comparison?.median;
  const clues = (operations?.sources || []).flatMap(source => source.excerpts.map(item => ({...item,url:source.url})));
  const external = clues.find(item => item.topic === 'supply');
  const moat = clues.find(item => item.topic === 'moat');
  const sales = rows.map((item,index) => [item.revenue,history[index+4]?.quarter?.revenue]).filter(pair => pair.every(Number.isFinite));
  const growing = sales.filter(([now,old]) => now > old).length;
  const stronger = Number.isFinite(comparable) && Number.isFinite(row.yoy.revenue) ? row.yoy.revenue - comparable : null;
  if (sales.length) {
    const type = sales.length < 4 ? '样本不足，暂不分类' : growing === 4 ? '连续增收' : growing === 0 ? '持续承压' : row.flags.includes('turn') ? '单季转正' : '增长不连续';
    add('彼得·林奇','增长属于哪一类',sales.length < 4 ? 0 : growing === 4 ? 1 : -1,
      `${type}：最近四季有 ${sales.length} 季可比，其中 ${growing} 季同比增收。${stronger == null ? '' : `本季相对财务结构相似组 ${screenGap(stronger)}。`}`,
      growing === 4 ? '先查行业顺风、并表或低基数，不能把增收当份额提升。' : '区分需求走弱、主动降价和交付跨季。若后续销量与回款同步恢复，重新评估增长中断的判断。');
  }
  if (industrial && rows.length === 4 && rows.every(item => Number.isFinite(item.cash) && Number.isFinite(item.capex) && item.capex >= 0)) {
    const free = rows.map(item => item.cash - item.capex);
    const total = free.reduce((sum,value) => sum + value,0);
    const rest = total - Math.max(...free);
    add('巴菲特','长期竞争力需要怎样的现金证据',total > 0 && rest >= 0 ? 1 : -1,
      `经营现金扣购建后，四季中有 ${free.filter(value => value > 0).length} 季为正，合计 ${screenAmount(total)}。去掉最好一季余 ${screenAmount(rest)}。`,
      '若现金只靠延付或少投入，优势不可持续。四季不能证明十年护城河；核对续约、替换成本及维持性支出。');
  }
  if (industrial && [current.core,base.core,current.revenue,base.revenue].every(Number.isFinite) && Math.min(current.revenue,base.revenue) > 0) {
    const margin = 100 * (current.core/current.revenue - base.core/base.revenue);
    add('段永平','生意本身是否改善',Math.sign(margin),`扣非净利率同比 ${screenGap(margin)}。${product && Number.isFinite(product.margin) ? `${products.period} 的${product.name}毛利率 ${screenPct(product.margin)}。` : ''}`,
      '若利润率来自原料回落、少投研发或一次性费用减少，不能归为提价权。管理层兑现记录和关联交易须另核，不能由毛利率推断企业文化。');
  }
  const problems = forensics?.tests.filter(item => item.warning) || [];
  const risks = review.risks.map(item => item.title);
  const adverse = [...risks,...problems.map(item => `${item.label} ${screenAmount(item.value)}`)];
  add('查理·芒格','什么最可能推翻判断',adverse.length ? -1 : 0,adverse.length ? adverse.slice(0,3).join('；') : `暂无已触发的反向线索。${!forensics && industrial ? '明细排雷尚未完成。' : ''}`,
    problems.length ? problems[0].note : review.risks[0]?.check || review.model.check);
  const pressure = industrial && [rates.revenue,rates.inventory].every(Number.isFinite) ? rates.inventory - rates.revenue : null;
  if (capacity?.status === 'matched' || pressure != null) {
    add('霍华德·马克斯','需求能否消化供给',capacity?.delta < 0 && pressure > 0 ? -1 : capacity?.delta > 0 && pressure != null && pressure <= 0 ? 1 : 0,
      `${capacity?.phase || '行业利用率趋势未确认'}。${pressure != null ? `期末存货增速减累计收入增速为 ${screenGap(pressure)}。` : ''}`,
      '若利用率回升但存货仍快于收入，复核渠道积压和降价，不能只凭行业数据判断周期底部。');
  }
  if ([current.core,current.profit].every(Number.isFinite)) {
    const recurring = current.core;
    const assets = forensics?.rows?.[0];
    const exposure = assets && [assets.inventory,assets.receivables].every(value => Number.isFinite(value) && value >= 0) ? assets.inventory + assets.receivables : null;
    const stress = exposure == null ? null : recurring - exposure * .05;
    add('格雷厄姆','利润有多少缓冲',recurring <= 0 || stress != null && stress <= 0 ? -1 : 0,
      `本季归母减扣非 ${screenAmount(current.profit-recurring)}。${stress == null ? `扣非 ${screenAmount(recurring)}。` : `若期末应收和存货额外损失 5%，按一比一冲减本季扣非，余 ${screenAmount(stress)}。`}`,
      stress == null ? '核对非经常性项目、减值和资本约束，不能仅凭当季利润推断安全边际。' : '查账龄、跌价准备和抵押限制。5% 只是压力假设，未调整税和少数股东，不是损失预测；还要核对估值要求。');
  }
  const operating = operations?.sources.find(item => item.tables.volume?.some(entry => entry.bridge));
  const top = operating?.tables.volume.filter(entry => entry.bridge).sort((left,right) => Math.abs(right.bridge.change)-Math.abs(left.bridge.change))[0];
  const signed = operations?.sources.find(item => item.contracts);
  const anchors = [external,moat].filter(Boolean);
  if (top) {
    anchors.push({text:`${top.name}累计收入变化 ${screenAmount(top.bridge.change)}，销量贡献 ${screenAmount(top.bridge.volume)}，均价贡献 ${screenAmount(top.bridge.price)}，残差 ${screenAmount(top.bridge.residual)}。`,url:operating.url,page:top.page});
    anchors.push({text:`上年同期销量 ${top.previous_sales} ${top.unit}，本期 ${top.sales} ${top.unit}。`,url:operating.prior_url,page:top.prior_page});
  }
  if (signed) anchors.push({text:`累计新签合同 ${screenAmount(signed.contracts.amount)}，同比 ${screenPct(signed.contracts.growth)}，不代表已实现收入。`,url:signed.url,page:signed.contracts.page});
  const path = businessPath(context);
  const questions = matchedQuestions(context,top,signed);
  const hearing = researchHearing(context,tests,questions);
  anchors.push(...hearing.sources);
  const conflict = questions[0]?.action || '尚无同一问题的双向检验依据，不把不同指标的判断当成冲突。';
  const annual = context['annual-evidence']?.reports || [];
  const promises = annual.flatMap(report => report.plans.map(plan => ({...plan,url:report.url})));
  const previous = promises.find(plan => Number.isFinite(plan.actual));
  if (previous) {
    anchors.push({text:`${previous.year} 年营业收入目标${previous.strict ? '超过' : ''} ${screenAmount(previous.target)}。`,url:previous.url,page:previous.page});
    anchors.push({text:`实际 ${screenAmount(previous.actual)}，${previous.met ? '达到' : '未达到'}该经营目标，并非诚信评级。`,url:previous.actual_url,page:previous.actual_page});
  }
  const risksToCheck = annual[0]?.leads || [];
  const coverage = researchCoverage(context);
  const replay = context['annual-evidence']?.replay;
  const exception = replay && !replay.reason && replay.joint !== replay.actual ?
    ` ${replay.year} 年${replay.joint ? '三项同增，次年扣非却没有增加' : '三项未能同增，次年扣非却增加了'}。不能直接外推。` : '';
  const growth = `单季同比：${review.conclusion}${exception}`;
  const moatCheck = moat ? '存在竞争力或治理披露，需用留存、提价后销量与再投资回报验证。' : '缺少直接证据。四季财务表现不能证明长期护城河。';
  const valuation = context.plan?.valuation;
  const cross = context.crossValue?.cases.map(item => `${item.name} ${screenAmount(item.value*1e8)}，${item.fragile ? '终值占比过高，不判安全边际' : `安全边际 ${screenPct(item.gap)}`}`).join('；');
  const price = [valuation ? `倒推首年需扣非 ${screenAmount(valuation.required)}，对应年复合要求 ${screenPct(valuation.annual)}。` : '',cross,operatingExpectations(context)].filter(Boolean).join(' ') || '尚无有效市值假设，不能判断当前价格是否透支。';
  const summary = [['靠什么赚钱',intro],['增长质量',growth],['利润变量',`${path.name} · ${path.driver}（${path.basis}）`],['优势能持续吗',moatCheck],['价格与预期差',price],['最值得反查',hearing.negative[0] || path.check],['下一季如何改判',hearing.next]];
  return {intro,model:path.driver,conflict,tests,clues:anchors,productUrl:products?.url,questions,coverage,summary,scenarios:caseScenarios(context),crossValue:context.crossValue,
    notes:risksToCheck.map(item => ({...item,url:annual[0].url})),promises,replay,hearing};
}

function researchReading(note) {
  const direction = value => value > 0 ? '支持' : value < 0 ? '质疑' : '待核';
  const clues = note.clues.map(item => `<p>${esc(item.text)} ${operatingPage(item.url,item.page)}</p>`).join('');
  const summary = note.summary ? note.summary.map(([label,text])=>`<p><b>${esc(label)}</b>　${esc(text)}</p>`).join('') : `<p>${esc(note.intro)}</p><p>${esc(note.model)}</p>`;
  const questions = (note.questions || []).map(item => `<div class="ms-idea"><b>${esc(item.title)}</b><p>${esc(item.first)}</p><p>${esc(item.second)}</p><p>${esc(item.action)}</p></div>`).join('');
  const notes = (note.notes || []).map(item => `<p>${esc(item.label)} · ${esc(item.key)} ${operatingPage(item.url,item.page)}</p>`).join('');
  const promises = (note.promises || []).map(item => `<p>${esc(item.year)} · ${esc(item.text)} ${operatingPage(item.url,item.page,'经营计划')}</p>`).join('');
  const inputs = note.crossValue?.values;
  const parameters = inputs ? `<p>估值假设：折现率 ${screenPct(inputs.discount)}，永续增速 ${screenPct(inputs.terminal)}，比较市值 ${screenAmount(Number.isFinite(inputs.marketValue) ? inputs.marketValue*1e8 : null)}。${Number.isFinite(inputs.cash) ? `基准股权自由现金流 ${screenAmount(inputs.cash*1e8)}，前五年增速 ${screenPct(inputs.growth)}。` : ''}${Number.isFinite(inputs.book) ? `普通股净资产 ${screenAmount(inputs.book*1e8)}，ROE ${screenPct(inputs.roe)}。` : ''}${Number.isFinite(inputs.multiple) ? `中枢倍数 ${esc(inputs.multiple)}。` : ''}</p>` : '';
  return `<section class="ms-verdict"><h3>一页研究判断</h3>${summary}
    ${note.coverage ? `<details><summary>研究覆盖与缺口</summary><dl>${note.coverage.map(([label,status,limit])=>`<dt>${esc(label)} · ${esc(status)}</dt><dd>${esc(limit)}</dd>`).join('')}</dl>${parameters}${marketLink(note.productUrl,'分项所属报告')}${clues}${notes}${promises}</details>` : clues}
    ${hearingReading(note.hearing)}${growthReplay(note.replay)}${caseScenarioTable(note.scenarios)}<details><summary>同一问题的交叉检验 · ${note.questions?.length || 0} 项</summary>${questions || `<p>${esc(note.conflict)}</p>`}</details>
    <details><summary>看大师怎么说 · ${note.tests.length} 个可用视角</summary>
    <small>用公开方法检验经营改善假设，视角共享财报数据，不是独立信源或本人发言，不按票数决策。</small>
    ${note.tests.map(item => `<div class="ms-idea"><b>${esc(item.name)} · ${esc(item.title)} · ${direction(item.direction)}</b><p>${esc(item.evidence)}</p><p>${esc(item.challenge)}</p>${item.source ? `<small>${esc(item.source)}</small>` : ''}</div>`).join('')}</details></section>`;
}

function refreshResearchNote(context) {
  const node = $('#ms-research-note');
  if (context === activeMarketReview && node && context.review) node.innerHTML = researchReading(researchNote(context));
}

function quarterScenario(row, basis, growth, margin) {
  if (!Array.isArray(basis) || basis.length !== 4 || !Number.isFinite(growth) || growth <= -100 || growth > 500 || !Number.isFinite(margin) || Math.abs(margin) > 50) return null;
  const targets = basis.map(item => {
    const base = item.base;
    const valid = item.comparable !== false && item.industry === row.industry && Number.isFinite(base.revenue) && base.revenue > 0;
    const revenue = valid ? base.revenue * (1 + growth / 100) : null;
    const core = valid && row.industrial && Number.isFinite(base.core) ? revenue * (base.core / base.revenue + margin / 100) : null;
    return {period:item.period,basePeriod:item.base_period,revenue,core,cash:valid && row.industrial ? base.cash : null};
  });
  return {growth,margin,targets,industrial:row.industrial};
}

function scenarioReading(plan, row, reverse) {
  if (!plan) return '营收同比须大于 -100% 且不超过 500%，利润率变化限 ±50 个百分点。';
  const columns = ['目标季','基期','营收门槛'];
  if (row.industrial) columns.push('扣非门槛','经营现金底线');
  const table = screenTable(columns, plan.targets.map(item => [esc(item.period),esc(item.basePeriod),screenAmount(item.revenue),...(row.industrial ? [screenAmount(item.core),screenAmount(item.cash)] : [])]));
  const total = key => plan.targets.every(item => Number.isFinite(item[key])) ? plan.targets.reduce((sum,item) => sum + item[key],0) : null;
  const core = total('core');
  let summary = `四季合计营收 ${screenAmount(total('revenue'))}${row.industrial ? `，扣非 ${screenAmount(core)}` : ''}。`;
  if (reverse && Number.isFinite(core)) {
    const annual = reverse.cases[0].annual;
    const required = row.ttm.core * (1 + annual / 100);
    summary += `按倒推基准的年复合要求 ${screenPct(annual)} 匀速推进，第一年需扣非 ${screenAmount(required)}，本情景与门槛相差 ${screenAmount(core-required)}。匀速是假设，不是唯一实现路径。`;
  }
  return `${table}<p>${esc(summary)}</p>${operatingReading(plan)}`;
}

function updateQuarterPlan() {
  const context = activeMarketReview;
  const panel = $('#ms-quarter-plan');
  if (!context?.basis || !panel) return;
  const growth = panel.querySelector('[name="growth"]').valueAsNumber;
  const margin = panel.querySelector('[name="margin"]')?.valueAsNumber ?? 0;
  const inputs = $('#screen-detail .rs-reverse');
  const assumptions = inputs && ['market','multiple','years','hurdle','shock'].map(name => inputs.querySelector(`[name="${name}"]`).valueAsNumber);
  const reverse = inputs && reverseScenarios(inputs.dataset,...assumptions);
  const linked = panel.querySelector('[name="linked"]')?.checked;
  const drivers = Object.fromEntries([...panel.querySelectorAll('details input[type=number]')].map(input=>[input.name,input.valueAsNumber]));
  context.plan = linked ? operatingPlan(context.row,context.basis,drivers) : quarterScenario(context.row,context.basis,growth,margin);
  if (context.plan?.linked && context.adopted) context.plan.linked.source = context.adopted;
  panel.querySelectorAll('[name="growth"],[name="margin"]').forEach(input=>{input.disabled=Boolean(linked);});
  if (context.plan && reverse) context.plan.valuation = {assumptions, annual:reverse.cases[0].annual, required:context.row.ttm.core * (1 + reverse.cases[0].annual / 100)};
  panel.querySelector('[role=status]').innerHTML = linked && !context.plan ? '请核对四季可比数据和输入：占比、传导、营运资金比例不超过 100%，毛利率 ±100%，量价成本变化大于 -100% 且不超过 300%，公司增速不超过 500%，购建非负，倍数须在 0–200 之间。' : scenarioReading(context.plan,context.row,reverse);
  refreshResearchNote(context);
}

function quarterPanel(row, basis) {
  if (!basis) return '';
  return `<section id="ms-quarter-plan"><h3>未来四季要做到什么？</h3><p>以去年同季为基准，默认持平，可改成自己的经营假设。${row.industrial ? '扣非按情景营收 × 调整后的同期扣非净利率；现金底线取上年同季。' : '金融或行业未确认，只对营收设门槛。'}缺基期不设目标。</p>
    <div class="ms-cost"><label>营收同比（%）<input type="number" name="growth" value="0" step="any" min="-99.99" max="500"></label>${row.industrial ? '<label>扣非净利率变化（百分点）<input type="number" name="margin" step="any" min="-50" max="50" value="0"></label>' : ''}</div>
    ${row.industrial ? operatingInputs() : ''}<div role="status">${scenarioReading(quarterScenario(row,basis,0,0),row)}</div><small>${row.industrial && row.ttm.core > 0 && row.ttm.revenue > 0 ? '输入下方市值倒推假设后可与第一年扣非门槛比较。' : ''}仅为压力情景，非盈利预测。历史期间可能已有后续披露。</small></section>`;
}

function screenDetail(context, report) {
  const {row, history, samples, synced, bridge, review, breadth, comparison, basis} = context;
  const figures = Object.entries(screenMetrics).map(([key, label]) => [label, screenAmount(row.quarter[key]), screenPct(row.yoy[key]), screenPct(row.qoq[key]), screenAmount(row.ttm[key])]);
  const peer = (key, label) => `${label}：本公司 ${screenPct(row.yoy[key])}，其余 ${row.peers[key].count} 家中位数 ${screenPct(row.peers[key].median)}，差 ${screenGap(row.peers[key].gap)}`;
  const trend = history.map(item => item.missing ? [esc(item.period), '未匹配', '—', '—', '—'] : [esc(item.period), ...['revenue', 'profit', 'core', 'cash'].map(key => screenAmount(item.quarter[key]))]);
  const sources = history.filter(item => !item.missing).map(item => `<details><summary>${esc(item.period)} · 巨潮 ${esc(item.date)}${item.revisions?.length ? ' · 有历史版本' : ''}</summary>${screenRevisions(item)}
    <p>累计：${Object.entries(screenMetrics).map(([key, label]) => `${label} ${screenAmount(item.cumulative[key])}`).join('，')}。期末应收 ${screenAmount(item.receivables)}，存货 ${screenAmount(item.inventory)}。</p>
    <p>东方财富表中公告日：利润 ${esc(item.notice.INCOME)} / 现金 ${esc(item.notice.CASHFLOW)} / 资产负债 ${esc(item.notice.BALANCE)}。${Object.values(item.notice).some(day => day > item.date) ? '含后续更新，可能不同于首发。' : ''}</p>${marketLink(item.url, '巨潮原文')}</details>`).join('');
  return `<h3>${esc(row.name)} · ${esc(row.code)} · ${esc(row.period)}</h3><p>${screenFlags(row)}</p>
    <p class="subtle">公开三表快照 · ${esc(synced.slice(0, 10))} 同步。${row.kind === 'annual' ? '年报拆出第四季度，近四季为全年。' : ''} 可能含后续重述，不替代原文核对。</p>
    ${screenDiscrepancies(row, history[0].cumulative, report)}
    <div id="ms-research-note">${review ? researchReading(researchNote(context)) : ''}</div>
    <details><summary>增长依据与财务疑点</summary>${businessReview(review)}</details>
    ${valueChain(row,comparison)}
    ${state.status?.workspace === 'local' ? `<section class="ms-investigate"><button class="btn btn-primary" data-action="screen-investigate">交叉核对经营证据</button><p class="subtle">依次查询东方财富产品与三表明细、巨潮公告和适用的统计局行业原表。只查询公开资料，不上传个人报告。</p><div id="ms-evidence-debate" aria-live="polite"></div>
      ${row.industrial ? '<button class="btn" data-action="screen-forensics">核对收现、费用与资金占用</button><div aria-live="polite"></div>' : ''}
      <button class="btn" data-action="screen-annual-evidence">查两年附注与经营目标</button><div aria-live="polite"></div>
      <button class="btn" data-action="screen-long-review">查十年三表、资本配置与最新机构预期</button><div aria-live="polite"></div>
      <button class="btn" data-action="screen-operations">查产销、购销价格、订单与扩产</button><div aria-live="polite"></div></section>` : ''}
    ${state.status?.workspace === 'local' ? `<section class="ms-products"><button class="btn" data-action="screen-products">查产品收入与毛利贡献</button><div aria-live="polite"><small>按需查询东方财富 F10，只发送公开证券代码，不上传财报。</small></div></section>` : ''}
    ${quarterPanel(row,basis)}
    ${valuationPanel(context)}
    ${review?.checks?.length ? `<div class="ms-pin"><button type="button" class="btn" data-action="pin-review">保存判断，跟踪四季</button><small>冻结当前证据和门槛，在「我的跟踪」逐季核对。仅保存在当前浏览器。</small></div>` : ''}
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
