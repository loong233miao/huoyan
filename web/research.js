"use strict";

const researchTabs = {summary: '综合解读', numbers: '财务数据', history: '历史趋势', sources: '原文与公告'};
const researchKeys = ['revenue', 'profit', 'cash', 'margin'];
const annualOverviewKeys = ['revenue', 'profit', 'deducted_profit', 'cash'];

function researchNumber(value) {
  return value == null || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
}

function researchPeriod(report) {
  const interim = report.interim_view || report.interim;
  const year = reportTitle(report).year;
  return interim ? periodLabel(interim) : year ? `${year} 年报` : '报告期未确认';
}

function researchMetrics(report, basis = state.research?.basis, keys = researchKeys) {
  const interim = report.interim_view;
  const annual = factMap(report);
  const hasQuarter = key => interim.rows.some(row => row.key === key && row.current != null);
  const cumulativeCash = interim?.cumulative.some(row => row.key === 'cashflow' && row.value != null);
  const single = interim && (basis ? basis === 'single' : !interim.half_year && hasQuarter('revenue') &&
    (interim.quarter === 1 || hasQuarter('cashflow') || !cumulativeCash));
  const records = interim && (single ? interim.rows : interim.cumulative);
  const gross = report.diagnosis?.indicators?.find(row => row.id === 'gross_margin');
  return keys.map(key => {
    const field = {cash: 'cashflow', margin: 'gross_margin'}[key] || key;
    const fact = annual[field];
    const base = {key, label: key === 'deducted_profit' ? '扣非归母净利润' : trackingNames[key], unit: key === 'margin' ? '%' : '元'};
    if (interim) {
      const row = records.find(item => item.key === field);
      const comparison = interim.trend_bases;
      const previous = researchNumber(single ? row?.yoy_previous : row?.previous);
      const extra = previous == null && !interim.risky && !row?.yoy_na && !row?.note && row?.yoy != null
        ? comparison?.[single ? 'rows' : 'cumulative']?.[field] : null;
      return {...base, scope: single ? '单季' : interim.half_year ? '半年累计' : '年初至期末',
        comparisonStatus: comparison?.status, comparisonSource: extra?.source, blocked: !!row?.yoy_na || !!row?.note,
        prior: single && !interim.risky && !row?.note ? researchNumber(row?.prior) : null,
        priorSources: single ? row?.prior_sources : [],
        value: researchNumber(single ? row?.current : row?.value),
        previous: interim.risky || row?.yoy_na ? null : previous ?? researchNumber(extra?.value),
        change: interim.risky || row?.yoy_na ? null : researchNumber(row?.yoy),
        sources: [...(row?.sources || []), ...(row?.yoy_sources || []), ...(row?.yoy_previous_sources || []), ...(extra?.source ? [extra.source] : [])]};
    }
    const underlying = key === 'margin' ? [annual.revenue, annual.statement_revenue, annual.cost] : [fact];
    const sources = underlying.filter(item => item?.evidence_id && item.page).map(item => ({
      report_id: report.id, evidence_id: item.evidence_id, page: item.page,
    }));
    const comparable = !fact?.disclosed_not_applicable && !['mismatch', 'not_comparable', 'insufficient'].includes(fact?.status);
    return {...base, scope: '全年', sources,
      value: key === 'margin' ? researchNumber(gross?.current) : factValue(fact),
      previous: key === 'margin' ? researchNumber(gross?.previous) : comparable ? factValue(fact, 'previous') : null,
      change: key === 'margin' ? researchNumber(gross?.change_pp) : comparable ? factGrowth(fact) : null};
  });
}

function researchSwitch(report, rows) {
  const period = report.interim_view;
  if (!period || period.quarter === 1 || !period.rows.length || !period.cumulative.length) return '';
  const single = rows[0].scope === '单季';
  return `<div class="rs-switch" role="group" aria-label="指标口径"><span>指标口径</span>
    <button data-action="research-scope" data-id="single" aria-pressed="${single}">单季</button>
    <button data-action="research-scope" data-id="total" aria-pressed="${!single}">年初至期末</button></div>`;
}

function researchAmount(row, value = row.value) {
  if (value == null) return '—';
  if (row.unit === '%') return `${fixed(value)}%`;
  if (Math.abs(value) >= 1e8) return `${fixed(value / 1e8)} 亿元`;
  if (Math.abs(value) >= 1e4) return `${fixed(value / 1e4)} 万元`;
  return `${fixed(value)} 元`;
}

function researchDelta(row) {
  if (row.change == null) return '<span>暂无可比增幅</span>';
  return `<span>同比 <b class="${row.change < 0 ? 'rs-negative' : 'rs-positive'}">${row.change > 0 ? '+' : ''}${fixed(row.change)}${row.unit === '%' ? ' 个百分点' : '%'}</b></span>`;
}

function researchPeers(report) {
  const {code} = reportTitle(report);
  if (!/^\d{6}$/.test(code) || report.synthetic) return [];
  return state.reports.filter(item => !item.synthetic && item.id !== report.id && reportTitle(item).code === code);
}

function researchHistory(report) {
  const identity = reportTitle(report);
  const interim = report.interim_view;
  const year = Number(identity.year);
  const series = new Map();
  if (!interim?.risky && year) {
    for (const item of researchPeers(report)) {
      const prior = Number(reportTitle(item).year);
      if (!prior || prior >= year || series.has(prior) || !!item.interim !== !!interim || item.interim?.risky) continue;
      if (interim && item.interim.quarter !== interim.quarter) continue;
      series.set(prior, item);
    }
  }
  series.set(year, report);
  return [...series.values()].sort((left, right) => Number(reportTitle(left).year) - Number(reportTitle(right).year));
}

function researchBasis(card) {
  return `${card.scope ? `<p class="rs-scope">${esc(card.scope)}</p>` : ''}<p>${esc(card.detail)}</p>
    ${card.finding ? `<p><b>判断：</b>${esc(card.finding)}</p>` : ''}
    ${card.disclosure ? `<p>公司披露：${esc(card.disclosure)}</p>` : ''}
    ${card.limit ? `<p class="rs-limit">${esc(card.limit)}</p>` : ''}
    <div class="rs-links">${periodSources(card.sources, '原文')}</div>`;
}

function researchThirdYear(report, row) {
  const fact = factMap(report)[row.key === 'cash' ? 'cashflow' : row.key];
  if (!fact || fact.baseline !== '表内比较期' || fact.period !== `${reportTitle(report).year}年度`) return null;
  const cells = fact.quote?.replaceAll(',', '').replaceAll('−', '-').match(/[-+]?\d+(?:\.\d+)?[%％]?/g);
  if (cells?.length !== 4 || !/[%％]$/.test(cells[2]) || cells[3].match(/[%％]/) || Number(cells[0]) !== Number(fact.current) ||
      Number(cells[1]) !== Number(fact.previous) || row.change == null ||
      Math.abs(parseFloat(cells[2]) - row.change) > .06) return null;
  return researchNumber(Number(cells[3]) * UNIT_FACTOR[fact.unit]);
}

function researchPoints(report, row) {
  const interim = report.interim_view;
  if (row.value == null || interim?.risky || report.synthetic) return [];
  const fact = factMap(report)[row.key === 'cash' ? 'cashflow' : row.key];
  if (!interim && (fact?.disclosed_not_applicable || ['mismatch', 'not_comparable', 'insufficient'].includes(fact?.status))) return [];
  const points = [{label: '本期', value: row.value}];
  if (row.previous != null && row.sources.length) points.unshift({label: '上年同期', value: row.previous});
  if (row.scope === '单季' && points.length === 1 && row.prior != null) return [{label: '上季', value: row.prior}, ...points];
  if (row.scope === '单季') return points;
  if (interim && (row.blocked || points.length < 2)) return points;
  const year = Number(reportTitle(report).year);
  if (!year) return points;
  const third = !interim && points.length === 2 ? researchThirdYear(report, row) : null;
  if (third != null) points.unshift({label: `${year - 2} 年`, value: third});
  const history = researchHistory(report).slice(0, -1).reverse();
  const peers = researchPeers(report).filter(item => interim ? item.interim?.quarter === interim.quarter : !item.interim);
  for (const item of history) {
    if (peers.filter(peer => reportTitle(peer).year === reportTitle(item).year).length !== 1) break;
    const distance = year - Number(reportTitle(item).year);
    const value = row.key === 'deducted_profit' ? (interim ? researchNumber(item.interim?.tracking?.deducted_profit?.value) : factValue(factMap(item).deducted_profit)) : researchNumber(trackedMetrics(item, [row.key])[0]?.value);
    if (value == null || distance > points.length || points.length >= 5) break;
    if (distance < points.length) {
      if (Math.abs(value - points.at(-1 - distance).value) > .005) break;
    } else points.unshift({label: `${year - distance} 年同期`, value, report: item.id});
  }
  return points;
}

function trendGap(report, row) {
  if (report.synthetic) return '';
  if (report.interim_view?.risky || row.blocked) return '口径不可比';
  if (row.change == null) return '暂无可比基数';
  const messages = {pending: '核对上年同期中…', conflict: '同期数据未通过核对', unavailable: '同期原文暂不可用'};
  return messages[row.comparisonStatus] || '缺上年同期金额';
}

const pendingTrendReports = new WeakSet();
async function loadTrendBases(report) {
  const period = report?.interim_view;
  if (period?.trend_bases?.status !== 'pending' || pendingTrendReports.has(report)) return;
  pendingTrendReports.add(report);
  try {
    period.trend_bases = await api(`/api/reports/${encodeURIComponent(report.id)}/trend-bases`);
  } catch {
    period.trend_bases = {status: 'unavailable'};
  } finally {
    pendingTrendReports.delete(report);
  }
  if (state.view !== 'workspace' || state.report !== report) return;
  const grid = $('.cockpit .kpi-grid');
  if (grid) {
    const metrics = researchMetrics(report, state.research.basis, annualOverviewKeys);
    grid.innerHTML = metrics.map(row => kpiTile(report, row)).join('');
  } else if (state.research.tab === 'history') {
    const panel = $('.rs-body');
    if (panel) panel.innerHTML = researchTrends(report, state.research.key);
  } else if (state.research.tab === 'numbers') {
    const table = $('.rs-body .rs-scroll');
    if (table) table.outerHTML = researchFigureTable(researchMetrics(report));
  }
}

function researchSpark(points, row) {
  if (points.length < 2) return '';
  const values = points.map(point => point.value);
  const low = Math.min(...values), high = Math.max(...values);
  const tone = values.at(-1) === values.at(-2) ? 'level' : values.at(-1) > values.at(-2) ? 'up' : 'down';
  const coords = values.map((value, index) => [4 + 96 * index / (values.length - 1),
    low === high ? 22 : Math.round(36 - 28 * (value - low) / (high - low))]);
  const path = coords.join(' '), gradient = `rs-wash-${row.key}`;
  const label = points.map(point => `${point.label} ${researchAmount(row, point.value)}`).join(' → ');
  return `<svg class="rs-spark rs-${tone}" viewBox="0 0 104 44" role="img" aria-label="${esc(label)}"><title>${esc(label)}</title>
    <defs><linearGradient id="${gradient}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".24"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <polygon points="4,44 ${path} 100,44" stroke="none" fill="url(#${gradient})"/><polyline points="${path}"/>
    ${coords.map(([left, top], index) => `<circle cx="${left}" cy="${top}" r="${index === coords.length - 1 ? 3.1 : 2}" fill="currentColor" stroke="none"/>`).join('')}</svg>`;
}

function researchCycleCards(report) {
  const cycle = report.cycle_reading;
  return (cycle?.questions || []).map(card => ({...card, scope: cycle.scope}));
}

function researchCycleAnswer(report, query) {
  const cards = researchCycleCards(report);
  if (/股价|成交量|预期差|跑赢|跑输|放量|缩量|超预期/.test(query) && report.cycle_reading?.market_reference) {
    return '<div class="rs-local"><p>利润同比和市场预期是两回事。先比公告前的同口径预期，再看公告后相对行业的走势和成交量。</p></div>';
  }
  const topics = [
    [/转固|折旧|投产/, ['depreciation_test','asset_test']],
    [/上年投入|扩产.*(回报|兑现)|投入.*(兑现|回报)/, ['capital_review','asset_test','research_test','financial_mix']],
    [/在建工程|固定资产|产能利用率/, ['asset_test','depreciation_test']],
    [/研发费用|研发投入|无形资产/, ['research_test','expenses']],
    [/净息差|赔付率|承保|归母利润占比/, ['financial_mix','finance']],
    [/境外|境内|国外|海外|国内|地区|区域/, ['region_test']],
    [/库存量|实物库存|产销差|产量|生产量|销售量|销量.*库存/, ['physical_test','volume']],
    [/单位成本|售价|量价|价差|降价|保住毛利|均价/, ['unit_test','unit_margin','economics']],
    [/销售收现|销售收款|采购付现|采购付款/, ['direct_cash']],
    [/大客户|客户集中|前五.*客户/, ['customer_exposure']],
    [/付款更快|收现比例|收现比/, ['collection_test']],
    [/每百元.*现金|现金.*跟得上|扣非.*现金|现金.*扣非/, ['conversion_test','cash_test']],
    [/现金效率|现金缺口|投入.*(覆盖|缺口)|购建.*(覆盖|缺口)/, ['funding_test','investment']],
    [/营运资金|结算节奏|应收.*应付/, ['cash_bridge_test','settlement']],
    [/扣非.*(规模|利润率)|利润.*(靠什么|靠规模|来自哪里)/, ['earnings_test','profit_bridge']],
    [/毛利率.*(退回|回到|恢复)/, ['margin_test','economics']],
    [/净现比|现金印证|现金验证/, ['cash_test']],
    [/应收.*增速|应收.*偏离/, ['gap_receivables']],
    [/(存货|库存).*(增速|偏离)/, ['gap_inventory']],
    [/利润增量|非经常|扣非.*(变化|贡献|增量)/, ['profit_bridge','recurring']],
    [/上年.*(?:判断|利润)|去年.*(?:判断|利润)|兑现了吗|复盘/, ['profit_review']],
    [/下期利润|明年.*利|下年.*利|利润.*(?:明年|还能|下期|未来)|利润底线|保住利润|压力测试/, ['outlook']],
    [/增收不增利|议价|以价换量|成本转嫁|利润.*(?:不涨|不增|持平|跟不上|没变)|收入.*利润/, ['pricing','unit_margin','economics']],
    [/净资产收益率|股东回报|权益乘数|权益倍数|杜邦|roe/i, ['returns']],
    [/应付|供应商|拖欠货款|延后付款|晚付/, ['settlement']],
    [/四费|费用|获客成本|销售投入|研发投入|降费|省下来的/, ['expenses']],
    [/周转|应收账款|应收款|收得快|收钱|回款速度|卖得慢/, ['turnover']],
    [/资本开支|资本支出|购建|扩产|投入加大|增加投入/, ['investment']],
    [/库存|积压|备货|滞销|产销|去库/, ['physical_test','volume','recheck']],
    [/毛利|成本优势|竞争力/, ['economics']],
    [/扣非|非经常/, ['recurring']],
    [/现金|占款|回款/, ['recheck','settlement','cash_check']],
    [/周期|景气|拐点|见底|见顶|复苏|反转/, ['cycle','finance']],
  ];
  const keys = topics.find(([pattern]) => pattern.test(query))?.[1] || [];
  const card = keys.map(key => cards.find(item => item.id === key)).find(Boolean);
  if (!card) return '';
  return `<div class="rs-local"><strong>相关判断 · ${esc(card.title)}</strong>
    ${card.id === 'cycle' ? `<p>${esc(report.cycle_reading.detail)}</p>` : ''}${researchBasis(card)}</div>`;
}

function researchLead(report) {
  const cards = report.reading_summary?.cards || [];
  const cash = cards.find(card => card.id === 'cash');
  const working = cards.find(card => card.id === 'working_capital');
  const cycle = report.cycle_reading;
  return cycle || report.reading_summary?.overview || working || cash || cards.find(card => card.id === 'growth') || cards[0];
}

function researchBasisList(report, lead = researchLead(report)) {
  if (report.interim_view?.risky) return {cards: [], preview: ''};
  const cards = [...researchCycleCards(report), ...(report.reading_summary?.cards || [])]
    .filter(card => card.title && card.detail?.trim());
  const match = researchBasisPreview(cards, lead);
  if (!match) return {cards, preview: ''};
  return {cards: [match.card, ...cards.filter(card => card !== match.card)], preview: match.sentence};
}

function researchBasisPreview(cards, lead) {
  const topic = [/库存|存货|产量|销量|去库|缩产/, /应付/, /购建|投入/, /毛利|费用|四费/,
    /占款|周转|应收/, /现金|回款/, /利润|净利率|归母|扣非|增利|转亏/, /收入|营收/]
    .find(pattern => pattern.test(lead?.title));
  if (!topic) return null;
  const shown = [lead?.title, lead?.detail, lead?.watch].join(' ').replace(/\s/g, '');
  for (const card of cards) {
    if (card.id === 'outlook') continue;
    const sentences = card.detail.match(/[^。！？]+[。！？]/g) || [];
    for (const part of sentences) {
      const sentence = part.trim().replace(/^其中，/, '');
      if (!sentence.endsWith('。') || !topic.test(sentence) || !/\d/.test(sentence) || sentence.length > 68) continue;
      if (/^(其中|这|该|上年|按此|两项|合计|其余)|若|假设|如果|情景/.test(sentence)) continue;
      if (shown.includes(sentence.replace(/\s/g, ''))) continue;
      return {card, sentence};
    }
  }
  return null;
}

function fundingBalance(scenario, cashChange, spendChange) {
  const cash = researchNumber(scenario?.cashflow), spending = researchNumber(scenario?.capex);
  if (cash == null || spending == null || spending < 0) return '';
  const adjusted = cash + Math.abs(cash) * cashChange / 100;
  const budget = spending * (1 + spendChange / 100);
  const balance = Math.round((adjusted - budget) * 100) / 100;
  const amount = value => researchAmount({unit:'元', value});
  return `经营现金净额 ${amount(adjusted)}，购建 ${amount(budget)}，${balance < 0 ? '缺口' : '余量'} ${amount(Math.abs(balance))}。`;
}

function fundingControls(scenario) {
  if (!scenario) return '';
  const slider = (key, title) => `<label>${title}<output>0%</output><input type="range" min="-50" max="50" step="1" value="0" name="${key}" aria-label="${title}"></label>`;
  return `<div class="rs-scenario"><b>换个假设算一遍</b>
    ${slider('cash', '经营现金改善或恶化')}${slider('spend', '购建额增减')}
    <p role="status">${esc(fundingBalance(scenario, 0, 0))}</p>
    <small>相对本期调整。经营现金为负时，向右缩小净流出。仅作测算，不改报告。</small></div>`;
}

function updateFundingControls(element, scenario) {
  const read = key => Number(element.querySelector(`[name="${key}"]`).value);
  for (const input of element.querySelectorAll('input')) {
    input.previousElementSibling.textContent = `${Number(input.value) > 0 ? '+' : ''}${input.value}%`;
  }
  element.querySelector('[role="status"]').textContent = fundingBalance(scenario, read('cash'), read('spend'));
}

function masterDebate(cycle, views) {
  const tests = (cycle.questions || []).filter(item => item.finding && item.alternative && item.evidence);
  if (!tests.length) return '';
  return `<section class="rs-debate"><h3>哪些假设会改变判断？</h3>${tests.map(item => {
    const names = views.filter(view => view.test === item.id).map(view => view.name).join(' · ');
    return `<details${item.id === cycle.thesis ? ' open' : ''}><summary><span><small>${esc(names || '火眼交叉核对')}</small></span>${esc(item.title)}</summary>
      <p class="rs-synthesis">${esc(item.finding)}</p><p>${esc(item.evidence)}</p>
      <p><b>换个假设</b>${esc(item.alternative)}</p><p class="rs-limit"><b>改判条件</b>${esc(item.limit)}</p>
      <div class="rs-links">${periodSources(item.sources, '原文')}</div>${fundingControls(item.scenario)}</details>`;
  }).join('')}</section>`;
}

function masterPerspectives(report) {
  const cycle = report.cycle_reading;
  const finance = cycle?.questions?.find(item => item.id === 'finance');
  const blocked = report.synthetic || report.interim_view?.risky || finance;
  const views = blocked ? [] : cycle?.perspectives || [];
  const notice = '<p class="rs-limit">火眼按公开投资方法推演，不是本人发言或投资建议。只使用已核对的财报数据，缺少依据的视角不展示。</p>' + (typeof screenReportLink === 'function' ? screenReportLink(report, '用公开三表检验同行差额') : '');
  if (!views.length && (blocked || !cycle?.thesis)) {
    const reason = report.synthetic ? '合成演示不用于投资方法推演。' : report.interim_view?.risky
      ? '本期有追溯调整或合并范围变化，暂不跨期推演。' : finance
        ? '银行和保险业务不套用一般企业的经营现金与存货判断。' : '缺少同口径数据或可定位的原文，暂不推演。';
    return `<div class="modal-body rs-basis">${notice}<h3>${reason}</h3>${finance && !report.synthetic && !report.interim_view?.risky ? researchBasis(finance) : ''}</div>`;
  }
  const debate = masterDebate(cycle, views);
  const drivers = Object.fromEntries((cycle.questions || []).filter(item => cycle.driver_ids?.includes(item.id) || cycle.capital_ids?.includes(item.id)).map(item => [item.id, item]));
  const chain = report.industry_chain;
  const combined = cycle.synthesis;
  const sources = combined ? cycle.questions.filter(item => combined.tests.includes(item.id)).flatMap(item => item.sources) : [];
  const summary = combined ? `<div class="rs-synthesis"><b>综合判断</b>${esc(combined.conclusion)}。<p>${esc(combined.check)}</p>
    <div class="rs-links">${periodSources(sources, '原文')}</div></div>` : '';
  return `<div class="modal-body rs-basis rs-masters">
    <div class="rs-scope">${esc(reportTitle(report).name)} · ${esc(cycle.scope)} · ${views.length} 个视角</div>${notice}
    ${summary || (cycle.contrast || cycle.cross_check ? `<p class="rs-synthesis"><b>放在一起看</b>${esc(cycle.contrast || cycle.cross_check)}</p>` : '')}
    ${chain ? `<p class="rs-challenge"><b>${esc(chain.name)} · 同业对照</b>${esc(chain.lead)}
      <button class="rs-more" data-action="research-chain-show">${chain.ready ? '查看样本和年报原文' : '去核对公开年报'} ${icon('arrow')}</button></p>` : ''}
    ${views.map((view, index) => `<details${index === 0 ? ' open' : ''}>
      <summary><span><strong>${esc(view.name)}</strong><small>${esc(view.focus)}</small></span>${esc(view.title)}</summary>
      <p><b>数据依据</b>${esc(view.detail)}</p>
      ${drivers[view.driver] ? `<p class="rs-challenge"><b>${esc(drivers[view.driver].title)}</b>${esc(drivers[view.driver].detail)}</p>` : ''}
      ${chain?.tests?.[view.name] ? `<p class="rs-synthesis"><b>换成同业表现</b>${esc(chain.tests[view.name])}</p>` : ''}
      ${view.challenge ? `<p class="rs-challenge"><b>反过来看</b>${esc(view.challenge)}</p>` : ''}
      <p class="rs-limit"><b>改判条件</b>${esc(view.check)}</p>
      <div class="rs-links">${periodSources(view.sources, '原文')}</div></details>`).join('')}${debate}</div>`;
}

function reverseScenarios(basis, market, multiple, years, hurdle = 0, shock = 2) {
  const core = Number(basis?.profit) / 1e8, sales = Number(basis?.revenue) / 1e8;
  if (![core, sales, market, multiple, years].every(value => Number.isFinite(value) && value > 0) ||
      !Number.isInteger(years) || years > 10 || market < .01 || market > 1e8 || multiple < .01 || multiple > 1000 ||
      !Number.isFinite(hurdle) || hurdle < 0 || hurdle > 100 || !Number.isFinite(shock) || shock < 0 || shock > 50) return null;
  const target = market * (1 + hurdle / 100) ** years;
  const margin = core / sales * 100;
  const compound = ratio => (Math.pow(ratio, 1 / years) - 1) * 100;
  const cases = [['基准', 1, 0], ['倍数降两成', .8, 0], ['利润率下降', 1, shock], ['两项同时承压', .8, shock]].map(([label, factor, cut]) => {
    const pe = multiple * factor, required = target / pe, rate = margin - cut;
    const implied = rate > 0 ? required * 100 / rate : null;
    return {label, pe, rate, required, annual:compound(required / core), implied, growth:implied == null ? null : compound(implied / sales)};
  });
  if (!cases.every(item => [item.rate, item.required, item.annual, item.implied, item.growth].every(value => value === null || Number.isFinite(value)))) return null;
  return {target, core, sales, margin, cases};
}

function reverseEarnings(basis, market, multiple, years, hurdle = 0, shock = 2) {
  const result = reverseScenarios(basis, market, multiple, years, hurdle, shock);
  if (!result) return '';
  const {required, annual, implied} = result.cases[0];
  return `按年化 ${fixed(hurdle)}% 的假设，第 ${years} 年末市值需达到 ${fixed(result.target)} 亿元、扣非市盈率 ${fixed(multiple)} 倍，届时扣非归母利润需为 ${fixed(required)} 亿元。相对报告期的 ${fixed(result.core)} 亿元，年复合变化率为 ${fixed(annual)}%。若扣非净利率维持 ${fixed(result.margin)}%，对应收入约 ${fixed(implied)} 亿元。`;
}

function closingControls(reference) {
  if (state.status?.workspace !== 'local' || !/^\d{6}$/.test(reference?.code) || !/^20\d{2}Q[1-4]$/.test(reference.period)) return '';
  return `<section class="rs-close" data-code="${esc(reference.code)}" data-period="${esc(reference.period)}" data-document="${esc(reference.id || '')}">
    <div class="market-actions"><button type="button" class="btn" data-action="check-close" data-id="disclosure">查披露日收盘市值</button>
    <button type="button" class="btn" data-action="check-close" data-id="recent">查近期收盘市值</button></div>
    <div aria-live="polite">按需查询东方财富，只发送证券代码和截止日。查询不会覆盖手填值。</div><small></small></section>`;
}

function closingResult(data, reference, basis) {
  const amount = Number(data.yuan) / 1e8;
  if (data.code !== reference.code || data.period !== reference.period || data.basis !== basis ||
      (reference.document && data.document !== reference.document) || !/^\d{6}$/.test(data.code) ||
      !Number.isFinite(amount) || amount < .01 || amount > 1e8 || data.date > data.cutoff) {
    throw new Error('市值、公告或期间未匹配。请重新打开报告，或手动输入。');
  }
  const label = basis === 'disclosure' ? `目录披露日 ${esc(data.disclosure)}，取当日或之前的收盘值` : '近期可得收盘值，不是实时行情';
  return `<p>${label}。${esc(data.date)} 收盘总市值 <b>${fixed(amount)} 亿元</b>。财报可能含后续修订，不代表当时已知信息。</p>
    <div class="market-actions"><button type="button" class="btn" data-action="apply-close" data-value="${amount}" data-date="${esc(data.date)}">代入该市值</button>
    <a class="btn" target="_blank" rel="noopener noreferrer" href="https://data.eastmoney.com/gzfx/detail/${data.code}.html">核对市值来源 ↗</a></div>`;
}

async function checkClosingValue(button) {
  const section = button.closest('.rs-close');
  const {code, period} = section.dataset;
  const basis = button.dataset.id;
  const actions = section.querySelectorAll('[data-action="check-close"]');
  actions.forEach(action => { action.disabled = true; });
  try {
    await marketInto(section.querySelector('[aria-live]'), async () => {
      const data = await marketApi(`closing-value/${code}?period=${period}&basis=${basis}`, {method:'POST'});
      return closingResult(data, section.dataset, basis);
    }, '正在查收盘总市值…');
  } finally { actions.forEach(action => { action.disabled = false; }); }
}

function applyClosingValue(button) {
  const section = button.closest('.rs-close');
  const input = section.nextElementSibling.querySelector('[name="market"]');
  input.value = button.dataset.value;
  updateReverse(input);
  section.querySelector('small').textContent = `已代入 ${button.dataset.date} 的收盘总市值。盈利基数仍取所选报告期。`;
}

function reversePanel(basis, scope = '本年原文', reference = null) {
  return `<p>${esc(scope)} · 扣非归母 ${fixed(Number(basis.profit) / 1e8)} 亿元，收入 ${fixed(Number(basis.revenue) / 1e8)} 亿元。为达到假设回报，企业需要做到什么？</p>
    ${closingControls(reference)}
    <div class="rs-reverse" data-profit="${Number(basis.profit)}" data-revenue="${Number(basis.revenue)}"><label>假设市值（亿元）<input type="number" min="0.01" max="100000000" step="any" name="market" placeholder="输入假设值"></label>
    <label>期末扣非市盈率（倍）<input type="number" min="0.01" max="1000" step="any" name="multiple" placeholder="输入假设值"></label>
    <label>年数<input type="number" min="1" max="10" name="years" value="3"></label>
    <label>要求年化回报（%）<input type="number" min="0" max="100" name="hurdle" step="any" value="10"></label>
    <label>净利率下降（百分点）<input type="number" min="0" max="50" name="shock" step="any" value="2"></label></div>
    <div role="status">输入假设市值和期末倍数，比较四种情景。</div><p class="rs-limit">D 级试算 · 期末市值 = 假设市值 × (1 + 年化回报) 的年数次方。未计分红、稀释和税费，不是实时行情、目标价或预测。所需收入不代表已有订单或产能。</p>
    ${basis.sources?.length ? `<div class="rs-links">${periodSources(basis.sources, '年报基数')}</div>` : ''}`;
}

function detailsToggleLabel() {
  return '<span class="rs-toggle-label" aria-hidden="true" data-closed="查看详情 ↓" data-open="收起详情 ↑"></span>';
}

function filingChecks(report) {
  const cycle = report.cycle_reading;
  if (!cycle || report.synthetic || report.interim_view?.risky || cycle.questions?.some(item => item.id === 'finance')) return '';
  if (!cycle.review_ids?.length && !cycle.reverse_basis) return '';
  const {code, year} = reportTitle(report);
  const rows = [
    ['collection_test', '反方检验', '缺少两期核对一致的销售收现与经营现金。'],
    ['customer_exposure', '大客户压力', report.interim_view ? '只采用年报前五名客户销售占比。' : '未定位前五名客户销售占比。'],
    ['reverse', '市值倒推', report.interim_view ? '不把累计利润直接年化，请打开年报。' : '需要正的年度收入和扣非归母利润。'],
    ['direct_cash', '现金去向', '未获得两期均能对平的合并现金流量表。'],
  ];
  return `<section class="rs-checks" aria-label="投研核查"><div><h2>投研核查</h2><small>${esc(cycle.scope)}</small></div>
    ${rows.map(([key, label, missing]) => {
      const card = cycle.questions.find(item => item.id === key);
      const reverse = key === 'reverse' && cycle.reverse_basis;
      if (!card && !reverse) return `<div class="rs-unavailable"><b>${label}</b><span>${missing}</span></div>`;
      const lead = reverse ? '回报、倍数与利润率变化，要求多高的增长？' : card.finding || card.evidence.split('。')[0] + '。';
      return `<details${key === 'collection_test' ? ' open' : ''}><summary><b>${label}</b><span>${esc(lead)}</span>${detailsToggleLabel()}</summary>
        <div class="rs-check-body">${reverse ? reversePanel(reverse, '本年原文', {code, period:`${year}Q4`, id:report.disclosure?.id}) : `<p>${esc(card.evidence)}</p><p>${esc(card.alternative)}</p><p class="rs-limit">${esc(card.limit)}</p>
        <div class="rs-links">${periodSources(card.sources, '核对原文')}</div>`}</div></details>`;
    }).join('')}</section>`;
}

function updateReverse(input) {
  const panel = input.closest('.rs-reverse');
  if (!panel) return;
  if (input.name === 'market' && panel.previousElementSibling?.matches('.rs-close')) {
    panel.previousElementSibling.querySelector('small').textContent = '当前采用手动假设市值。';
  }
  const values = ['market', 'multiple', 'years', 'hurdle', 'shock'].map(name => panel.querySelector(`[name="${name}"]`).valueAsNumber);
  const result = reverseScenarios(panel.dataset, ...values);
  const output = panel.nextElementSibling;
  if (!result) {
    output.textContent = '请核对市值、倍数和 1–10 个整年，回报填 0–100%，降幅填 0–50 个百分点。';
    return;
  }
  const table = screenTable(['情景', '期末倍数', '扣非净利率', '所需扣非（亿）', '所需收入（亿）', '收入年复合变化'],
    result.cases.map(item => [item.label, fixed(item.pe), screenPct(item.rate), fixed(item.required), item.implied == null ? '无法覆盖' : fixed(item.implied), screenPct(item.growth)]));
  const pressure = result.cases.at(-1);
  const limit = pressure.implied == null ? '压力下净利率不再为正，仅靠放量无法达到正利润目标。' :
    `两项同时承压时，比基准还需多实现 ${fixed(pressure.implied - result.cases[0].implied)} 亿元收入。请核对产能与订单能否支持。`;
  output.innerHTML = `<p>${esc(reverseEarnings(panel.dataset, ...values))}</p>${table}<p>${esc(limit)}</p>`;
}

function grossSensitivity(scenario, price, cost, volume) {
  const sales = researchNumber(scenario?.sales), spend = researchNumber(scenario?.cost);
  if (!(sales > spend && spend > 0) || ![price, cost, volume].every(value => Number.isFinite(value) && Math.abs(value) <= 50)) return '';
  const base = sales - spend;
  const revised = sales * (1 + price / 100) - spend * (1 + cost / 100);
  const gross = revised * (1 + volume / 100);
  const change = (gross / base - 1) * 100;
  const summary = `情景毛利 ${researchAmount({unit:'元', value:gross})}，较本期 ${change > 0 ? '+' : ''}${change.toFixed(2)}%。`;
  if (revised <= sales * Number.EPSILON) return summary + '单位毛利不再为正，靠增加销量无法保住原毛利。';
  const required = (base / revised - 1) * 100;
  const threshold = Math.abs(required) < .005 ? '维持本期销量即可保住毛利。' :
    `要保住本期毛利，销量${required > 0 ? '至少增加' : '最多可下降'} ${Math.abs(required).toFixed(2)}%（相对本期）。`;
  const sold = researchNumber(scenario.sold), made = researchNumber(scenario.made);
  if (!(sold > 0 && made != null && made >= 0 && scenario.unit)) return summary + threshold;
  const target = sold * base / revised;
  const difference = target - made;
  return summary + threshold + `所需销量约 ${fixed(target)} ${scenario.unit}，比本期产量${difference > 0 ? '多' : '少'} ${fixed(Math.abs(difference))} ${scenario.unit}。`;
}

function updateGross(input) {
  const controls = input.closest('.rs-gross');
  const scenario = state.report?.cycle_reading?.questions?.find(card => card.id === 'unit_test')?.scenario;
  const values = [...controls.querySelectorAll('input')].map(slider => {
    slider.previousElementSibling.textContent = `${slider.valueAsNumber > 0 ? '+' : ''}${slider.value}%`;
    return slider.valueAsNumber;
  });
  controls.querySelector('[role="status"]').textContent = grossSensitivity(scenario, ...values);
}

function grossControls(scenario) {
  const result = grossSensitivity(scenario, -5, 0, 0);
  if (!result) return '';
  const controls = [['单位收入变化', -5], ['单位成本变化', 0], ['销量变化', 0]];
  return `<div class="rs-scenario rs-gross"><b>试算：降价后要多卖多少？</b>${controls.map(([label, value]) =>
    `<label>${label}<output>${value}%</output><input type="range" min="-50" max="50" step="1" value="${value}" aria-label="${label}"></label>`).join('')}
    <p role="status">${esc(result)}</p><small>以本期为基准，假设单位收入、单位成本与销量可以独立变化；不代表订单、产能或预测。</small></div>`;
}

function growthDrivers(report) {
  const cycle = report.cycle_reading;
  if (!cycle?.driver_ids?.length || report.synthetic || report.interim_view) return '';
  const labels = {region_test:'地区贡献', physical_test:'产销核对', unit_test:'量价成本'};
  const cards = cycle.driver_ids.map(key => cycle.questions.find(card => card.id === key)).filter(Boolean);
  return `<section class="rs-checks rs-drivers" aria-label="增长从哪里来"><div><h2>增长从哪里来？</h2><small>${esc(cycle.scope)}</small></div>
    ${cards.map((card, index) => `<details${index === 0 || card.conflict ? ' open' : ''}><summary><b>${card.proxy ? '假设试算' : esc(labels[card.id])}</b><span>${esc(card.title)}</span>${detailsToggleLabel()}</summary>
      <div class="rs-check-body">${researchBasis(card)}${card.id === 'unit_test' ? grossControls(card.scenario) : ''}</div></details>`).join('')}</section>`;
}

function depreciationImpact(scenario, share, years, contribution) {
  const base = researchNumber(scenario?.base), revenue = researchNumber(scenario?.revenue);
  if (!(base > 0 && revenue > 0) || ![share, years, contribution].every(Number.isFinite) || share < 0 || share > 100 ||
      !Number.isInteger(years) || years < 1 || years > 40 || contribution < 0 || contribution > 100) return '';
  const annual = base * share / 100 / years;
  const amount = value => researchAmount({unit:'元', value});
  if (!annual) return '假设没有转固，不产生这部分新增折旧。';
  const cost = `全年新增折旧约 ${amount(annual)}。`;
  if (!contribution) return cost + '新增业务不贡献利润，增加销售额也无法覆盖这笔折旧。';
  const required = annual * 100 / contribution;
  return cost + `若只靠新业务覆盖，需新增收入约 ${amount(required)}，相当于本期收入的 ${fixed(required/revenue*100)}%。`;
}

function updateDepreciation(input) {
  const panel = input.closest('.rs-depreciation');
  const scenario = state.report?.cycle_reading?.questions?.find(card => card.id === 'depreciation_test')?.scenario;
  const values = [...panel.querySelectorAll('input')].map(slider => {
    slider.previousElementSibling.textContent = `${slider.value}${slider.dataset.unit}`;
    return slider.valueAsNumber;
  });
  panel.querySelector('[role="status"]').textContent = depreciationImpact(scenario, ...values);
}

function depreciationControls(scenario) {
  const result = depreciationImpact(scenario, 100, 10, 20);
  if (!result) return '';
  const controls = [['下期初转固比例', 0, 100, 100, '%'], ['折旧年限', 1, 40, 10, '年'], ['新增收入贡献率', 0, 100, 20, '%']];
  return `<div class="rs-scenario rs-depreciation"><b>试算：新业务能否覆盖新增折旧？</b>${controls.map(([label, min, max, value, unit]) =>
    `<label>${label}<output>${value}${unit}</output><input type="range" min="${min}" max="${max}" value="${value}" data-unit="${unit}" aria-label="${label}"></label>`).join('')}
    <p role="status">${esc(result)}</p><small>假设零残值、全年直线折旧。贡献率指新增收入扣除变动成本后、扣新增折旧前的比例，默认 20% 仅为示例，不是公司披露值。</small></div>`;
}

function capitalPanel(report) {
  const cycle = report.cycle_reading;
  if (!cycle?.capital_ids?.length || report.synthetic || report.interim_view?.risky) return '';
  const labels = {asset_test:'固定资产', research_test:'研发投入', depreciation_test:'折旧压力', capital_review:'跨年复盘', financial_mix:'盈利拆解', finance:'金融业务'};
  const cards = cycle.capital_ids.map(key => cycle.questions.find(card => card.id === key)).filter(Boolean);
  const title = cycle.capital_ids.some(key => ['financial_mix','finance'].includes(key)) ? '收入与盈利' : '投入与回报';
  return `<section class="rs-checks rs-capital" aria-label="${title}"><div><h2>${title}</h2><small>${esc(cycle.scope)}</small></div>
    ${cards.map((card, index) => `<details${index === 0 ? ' open' : ''}><summary><b>${esc(labels[card.id])}</b><span>${esc(card.title)}</span>${detailsToggleLabel()}</summary>
      <div class="rs-check-body">${researchBasis(card)}${card.id === 'depreciation_test' ? depreciationControls(card.scenario) : ''}</div></details>`).join('')}</section>`;
}

function sampleCandidates(report) {
  const subject = reportTitle(report);
  const quarter = report.interim?.quarter;
  if (!/^[0-9]{6}$/.test(subject.code) || !subject.year || report.synthetic || report.interim_view?.risky || report.interim?.risky) return [];
  return (state.reports || []).filter(item => {
    const title = reportTitle(item);
    return /^[a-f0-9]{32}$/.test(item.id) && item.id !== report.id && !item.synthetic && !item.interim?.risky &&
      title.code !== subject.code && /^[0-9]{6}$/.test(title.code) && title.year === subject.year && item.interim?.quarter === quarter;
  });
}

function sampleResult(result) {
  const value = number => Number.isFinite(number) ? `${number > 0 ? '+' : ''}${number.toFixed(2)}%` : '—';
  return `<h3>${esc(result.lead)}</h3><p>${esc(result.detail)}</p><div class="rs-chain-list">${result.rows.map((row, index) =>
    `<article><header><small>${index ? '自选' : '本公司'} · ${esc(row.code)}</small><strong>${esc(row.name)}</strong></header>
    <dl><div><dt>收入同比</dt><dd>${value(row.growth)}</dd></div><div><dt>归母利润率</dt><dd>${value(row.profit_rate)}</dd></div>
    <div><dt>利润率变动</dt><dd>${Number.isFinite(row.profit_rate_change) ? `${row.profit_rate_change.toFixed(2)} 个百分点` : '—'}</dd></div>
    <div><dt>经营现金/收入</dt><dd>${value(row.cash_rate)}</dd></div></dl><div class="rs-chain-links">${periodSources(row.sources, '核对')}</div></article>`).join('')}</div>
    <p class="rs-limit">${esc(result.scope)}。${esc(result.notice)} “—”表示缺少可比数据或不适用。</p>`;
}

function samplePanel(report) {
  if (report.synthetic || report.interim_view?.risky || report.interim?.risky || !report.id) return '';
  const candidates = sampleCandidates(report);
  const result = report.sampleComparison;
  const selected = new Set(result?.rows.slice(1).map(row => row.report_id));
  const identified = /^[0-9]{6}$/.test(reportTitle(report).code) && reportTitle(report).year;
  return `<section class="rs-checks rs-samples"><details${result ? ' open' : ''}><summary><b>自选对照</b><span>换成其他公司的收入增速，结果会怎样？</span>${detailsToggleLabel()}</summary>
    ${candidates.length ? `<p>选 1 至 4 家不同公司的同期报告，只在当前工作台核对。可跨行业选取，不自动认定为同业。</p>
      <div class="rs-sample-options">${candidates.map(item => {
        const title = reportTitle(item);
        return `<label><input type="checkbox" value="${esc(item.id)}" data-code="${esc(title.code)}" ${selected.has(item.id) ? 'checked' : ''}>${esc(title.name)} · ${esc(title.code)}</label>`;
      }).join('')}</div><button type="button" class="rs-more" data-action="research-samples">核对所选报告 ${icon('arrow')}</button>
      <div role="status">${result ? sampleResult(result) : ''}</div>` : `<p class="rs-limit">${identified ? '资料库中还没有其他公司的同年同报告期样本。请先在公司研究中导入报告。' : '未核实本报告的证券代码或期间，暂不跨公司比较。'}</p>`}
    </details></section>`;
}

async function compareSamples(report) {
  const panel = $('.rs-samples');
  const selected = [...panel.querySelectorAll('input:checked')];
  const status = panel.querySelector('[role="status"]');
  const button = panel.querySelector('button');
  if (button.disabled) return;
  delete report.sampleComparison;
  if (!selected.length || selected.length > 4 || new Set(selected.map(item => item.dataset.code)).size !== selected.length) {
    status.textContent = '请选 1 至 4 家公司，每家公司只选一份报告。';
    return;
  }
  const inputs = panel.querySelectorAll('input,button');
  inputs.forEach(item => item.disabled = true);
  status.textContent = '正在核对同一期间的原文与数据…';
  try {
    const result = await api(`/api/reports/${encodeURIComponent(report.id)}/sample-comparison`,
      {method:'POST', body: JSON.stringify({ids: selected.map(item => item.value)})});
    if (state.report !== report || !panel.isConnected) return;
    report.sampleComparison = result;
    status.innerHTML = sampleResult(result);
  } catch (error) {
    status.textContent = error.status === 409 ? '有样本缺少可比收入或期间、公司身份不一致，请更换样本。' : '对照未完成，请刷新后重试。';
  } finally {
    inputs.forEach(item => item.disabled = false);
  }
}

let chainRequest = null;

function chainSources(row, report) {
  const pages = [row.business_page, ...(row.pages || [])].filter(page => Number.isInteger(page) && page > 0);
  if (!row.url) {
    const sources = pages.map(page => report.evidence?.find(item => item.page === page && item.method !== 'ocr'))
      .filter(Boolean).map(item => ({report_id: report.id, evidence_id: item.id, page: item.page}));
    return periodSources(sources, '本报');
  }
  const pdf = officialPdf(row.url);
  if (!pdf) return '';
  return pages.map((page, index) => `<a href="${pdf}#page=${page}" target="_blank" rel="noopener noreferrer">${index ? '' : '业务 '}第 ${page} 页 ↗</a>`).join('');
}

function industryChainPanel(report) {
  const chain = report.industry_chain;
  if (!chain || report.synthetic || report.interim_view) return '';
  const title = reportTitle(report);
  const loading = chainRequest === report.id;
  const pending = chain.rows.filter(row => ['pending', 'unavailable'].includes(row.status));
  const statuses = {pending: '待核对', missing: '无唯一有效公告', unavailable: '未能核实'};
  const signed = (value, unit = '%') => Number.isFinite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(2)}${unit}` : '—';
  const rows = [{...chain.current, name: title.name, code: title.code, role: '本公司', status: 'ready'}, ...chain.rows];
  return `<section class="rs-checks rs-chain" id="research-chain" tabindex="-1" aria-label="产业链核查" aria-busy="${loading}">
    <div><h2>产业链核查</h2><small>${esc(chain.name)} · ${esc(chain.year)} 年报 · 已核对 ${esc(chain.ready)}/${chain.rows.length} 家</small></div>
    <h3>${esc(chain.lead)}</h3>${chain.detail ? `<p>${esc(chain.detail)}</p>` : ''}
    ${chain.tests?.['彼得·林奇'] ? `<p class="rs-chain-test"><b>换个增长速度</b>${esc(chain.tests['彼得·林奇'])}</p>` : ''}
    ${pending.length ? `<button type="button" class="rs-more rs-basis-button" data-action="research-chain" ${loading ? 'disabled' : ''}>${loading ? '正在核对公开年报…' : chain.ready || pending.some(row => row.status === 'unavailable') ? '重试未核实样本' : '核对同年公开年报'}</button>
      <p class="rs-limit" role="status">按需从巨潮下载 ${pending.length} 份公开年报，首次解析可能需要几分钟，不上传本报告。</p>` : ''}
    <div class="rs-chain-list">${rows.map(row => `<article><header><small>${esc(row.role)} · ${esc(row.code)}</small>
      <strong>${esc(row.name || row.label)}</strong><small>${esc(row.name && row.label)} ${esc(row.date)}</small>
      ${row.adjusted ? '<small>上年采用调整后数</small>' : ''}${row.rounded ? '<small>收入仅舍入后吻合，不跨表算毛利</small>' : ''}</header>
      ${row.status === 'ready' ? `<dl><div><dt>营收同比</dt><dd>${signed(row.growth)}</dd></div>
        <div><dt>毛利率</dt><dd>${Number.isFinite(row.margin) ? row.margin.toFixed(2) + '%' : '—'}</dd></div>
        <div><dt>毛利率变化</dt><dd>${signed(row.margin_delta, ' 个百分点')}</dd></div>
        <div><dt>购建同比</dt><dd>${signed(row.spending)}</dd></div></dl>
        <div class="rs-chain-links">${chainSources(row, report)}</div>` : `<span>${esc(statuses[row.status])}</span>`}</article>`).join('')}</div>
    ${chain.context ? `<p>${esc(chain.context)}</p>` : ''}
    ${chain.ready ? `<p><b>下期验证</b>${esc(chain.watch)}</p>` : ''}
    <p class="rs-limit">${esc(chain.notice)} 购建指购建长期资产支付的现金，缺项用“—”表示。</p>
    ${chain.tests?.['彼得·林奇'] ? `<button type="button" class="rs-more" data-action="research-masters" aria-haspopup="dialog">看大师如何用同业数据反推 ${icon('arrow')}</button>` : ''}</section>`;
}

async function loadIndustryChain(report) {
  if (chainRequest) return toast('已有产业链核查正在进行，请稍后重试。');
  if (!report?.industry_chain) return;
  chainRequest = report.id;
  const refresh = () => {
    if (state.report?.id !== report.id) return;
    const panel = $('#research-chain');
    if (panel) panel.outerHTML = industryChainPanel(state.report);
  };
  refresh();
  try {
    const result = await api(`/api/reports/${encodeURIComponent(report.id)}/industry-chain`, {method: 'POST'});
    if (state.report?.id === report.id) state.report.industry_chain = result;
  } catch (error) {
    if (state.report?.id === report.id) toast(error.status === 429 ? '另一个产业链核查正在进行。' : '产业链核查未完成，请稍后重试。', true);
  } finally {
    chainRequest = null;
    refresh();
  }
}

function evidenceLedger(report) {
  const ledger = report.evidence_ledger;
  if (!ledger?.rows?.length) return '';
  const conflicts = ledger.rows.filter(row => row.conflict).length;
  const value = amount => amount == null ? '—' : Number(amount).toLocaleString('zh-CN', {maximumFractionDigits: 2});
  const lines = ledger.rows.map(row => `<article><b>${esc(row.grade)} · ${esc(row.label)}</b>
    <p>原报告 ${value(row.local)}　/　公开三表 ${value(row.external)}</p>
    <small>${esc(row.reason)}</small> ${periodSources(row.sources, '看原文')}</article>`).join('');
  return `<details class="rs-ledger"${conflicts || ledger.different_version ? ' open' : ''}><summary>证据核对 · ${conflicts ? `${conflicts} 项金额不同，先核口径` : '查看金额与出处'}${ledger.different_version ? ' · 公告版本不同' : ''}</summary>
    <p>${esc(researchPeriod(report))}累计 · 元。A 官方原件勾稽通过，B 原文定位，C 第三方快照，D 计算或假设，? 待核。公开三表收入为营业总收入，未替换原文。</p>
    <div>${lines}</div>${ledger.date ? `<p>巨潮 ${esc(ledger.date)} · 东方财富利润表 ${esc(ledger.notice.INCOME)} / 现金流量表 ${esc(ledger.notice.CASHFLOW)}，可能含后续调整。${marketLink(ledger.url, '目录原件')}</p>` : ''}</details>`;
}

function researchOpinion(report, lead = researchLead(report)) {
  const cycle = report.cycle_reading;
  const thesis = !report.synthetic && !report.interim_view?.risky && cycle?.thesis && cycle.questions?.find(item => item.id === cycle.thesis);
  const {cards, preview} = researchBasisList(report, lead);
  const track = cycle?.watch && /^\d{6}$/.test(reportTitle(report).code);
  const noFacts = report.interim_view?.risky ? '本期口径有变，暂不比较' : '可核对的数据不足，暂不判断';
  const message = report.interim_view?.risky ? '存在追溯调整或合并范围变化，先核对披露口径。' : '未提取的项目不等于零。打开原文查看报表，或在完整核查中检查扫描文字与识别结果。';
  return `<article class="rs-lead" id="report-opinion"><div class="rs-label">${icon('eye')} 火眼观点 <small>${cycle ? '经营周期 · ' : ''}${esc(lead?.scope || researchPeriod(report))}</small></div>
    <h2>${esc(lead?.title || noFacts)}</h2><p>${esc(lead?.detail || message)}</p>
    ${thesis ? `<p class="rs-proof"><b>反过来算</b>${esc(thesis.finding)}。</p>` : preview ? `<p class="rs-proof"><b>关键依据</b>${esc(preview)}</p>` : ''}
    ${cycle?.cross_check && !cycle.synthesis ? `<p class="rs-watch"><b>交叉核对</b>${esc(cycle.cross_check)}</p>` : ''}
    ${cycle?.watch ? `<p class="rs-watch"><b>下期看什么</b>${esc(cycle.watch)}</p>` : ''}
    <div class="rs-lead-actions">${cards.length
      ? `<button type="button" class="rs-more rs-basis-button" data-action="research-basis" aria-haspopup="dialog">${cards.length === 1 ? '查看判断依据' : `查看全部 ${cards.length} 条依据`} ${icon('arrow')}</button>`
      : `<button type="button" class="rs-more" data-action="research-tab" data-id="sources">回到原文 ${icon('arrow')}</button>`}
    <button type="button" class="rs-more rs-masters-button" data-action="research-masters" aria-haspopup="dialog">看看大师怎么说 ${icon('arrow')}</button>
    ${typeof screenReportLink === 'function' ? screenReportLink(report) : ''}
    ${track ? `<button class="rs-more" data-action="research-watch">跟踪这个问题 ${icon('plus')}</button>` : ''}</div></article>${evidenceLedger(report)}${growthDrivers(report)}${capitalPanel(report)}${samplePanel(report)}${industryChainPanel(report)}${filingChecks(report)}`;
}

function annualFigureDetails(report) {
  const cards = report.diagnosis?.cards || [];
  const attention = cards.filter(card => card.status === 'attention').length;
  const signals = cards.map(card => `<button type="button" data-action="jump-signal" data-id="${esc(card.id)}" aria-haspopup="dialog">
    <strong>${esc(signalNames[card.id] || card.title)}</strong><span class="${esc(card.status)}">${esc(signalState[card.status] || '暂不判断')}</span>
    <span>${esc(card.conclusion)}</span>${icon('arrow')}</button>`).join('');
  const bridge = report.bridge;
  return `<div class="rs-financial-details">
    <details><summary>经营诊断<small>${attention ? `${attention} 项值得关注` : cards.length ? '点击各项查看依据' : '暂无诊断'}</small></summary>
      ${signals || '<p class="subtle">这份年报还没有生成经营诊断。</p>'}</details>
    <details><summary>利润现金调节表<small>${bridge?.status === 'balanced' ? '本期与上期对照' : '暂无法核对'}</small></summary>
      ${financialBridgeTable(bridge)}</details></div>`;
}

function interimFigureDetails(period) {
  const cards = period.diagnosis || [];
  const products = periodProducts(period);
  return `${periodCompanions(period)}<div class="rs-financial-details rs-interim-details">
    <details class="period-section" id="period-diagnosis"><summary>经营诊断<small>${cards.length ? `${cards.length} 项 · 查看依据` : '暂无诊断'}</small></summary>
      ${cards.length ? periodDiagnosisGrid(cards) : '<p class="subtle">本期可核对的数据不足，暂不判断。</p>'}</details>
    <details class="period-section" id="period-single"><summary>单季明细<small>${period.rows.length ? `第 ${period.quarter} 季度 · ${period.rows.length} 项指标` : '暂无单季数据'}</small></summary>
      ${periodSingleDetails(period)}</details>
    ${periodCumulative(period)}
    ${products ? `<details><summary>产品结构<small>${period.products?.length ? '收入与毛利率' : '半年报参考'}</small></summary>${products}</details>` : ''}
    ${balancePanel(period.balance)}</div>`;
}

function researchFigureTable(rows) {
  return `<div class="rs-scroll"><table><thead><tr><th>指标</th><th>本期</th><th>上年同期</th><th>变化</th></tr></thead>
    <tbody>${rows.map(row => `<tr><td><button class="rs-more" data-action="research-metric" data-id="${row.key}">${row.label}</button></td>
      <td>${researchAmount(row)}</td><td>${researchAmount(row, row.previous)}</td><td>${researchDelta(row)}</td></tr>`).join('')}</tbody></table></div>`;
}

function researchFigures(report) {
  const rows = researchMetrics(report);
  const interim = report.interim_view;
  return `<section class="rs-panel"><div class="rs-line"><h2>财务数据</h2><small>${rows[0].scope} · 点击指标核对依据</small></div>${researchSwitch(report, rows)}
    ${researchFigureTable(rows)}
    <p>${interim?.risky ? '本期存在口径变化，暂不计算同比。' : '未取得可比金额时保留空缺。毛利率的变动以百分点表示。'}</p>
    ${interim ? interimFigureDetails(interim) : annualFigureDetails(report)}</section>`;
}

function researchTrends(report, selected) {
  const interim = report.interim_view;
  const current = researchMetrics(report, 'total').find(row => row.key === selected);
  const year = Number(reportTitle(report).year);
  const series = researchHistory(report).map(item => {
    const row = item === report ? current : trackedMetrics(item, [selected])[0];
    return {id: item.id, year: Number(reportTitle(item).year), period: researchPeriod(item), value: researchNumber(row?.value), unit: row?.unit};
  });
  const priorInReport = year && !report.synthetic && !interim?.risky && current.previous != null && current.sources.length &&
    !series.some(row => row.year === year - 1);
  if (priorInReport) {
    const period = interim ? periodLabel({...interim, year: year - 1}) : `${year - 1} 年报`;
    series.splice(-1, 0, {period, value: current.previous, unit: current.unit});
  }
  const max = Math.max(1, ...series.map(row => Math.abs(row.value || 0)));
  const missing = series.filter(row => row.value != null).length < 2;
  return `<section class="rs-panel"><h2>${trackingNames[selected]} · ${interim ? '历年同期累计' : '历年全年'}</h2>
    <div class="rs-choice">${researchKeys.map(key => `<button data-action="research-chart" data-id="${key}" aria-pressed="${selected === key}">${trackingNames[key]}</button>`).join('')}</div>
    ${series.map(row => `<button class="rs-bar" data-action="${row.id ? 'open-report' : 'research-prior'}" data-id="${esc(row.id || selected)}" ${row.id === report.id ? 'disabled' : ''}>
      <span>${esc(row.period)}${row.id ? '' : '<small> · 比较列</small>'}</span><span class="rs-track"><i class="${row.value < 0 ? 'rs-loss' : ''}" style="width:${Math.abs(row.value || 0) / max * 100}%"></i></span><strong>${researchAmount(row)}</strong></button>`).join('')}
    <p>${missing ? '同口径数据不足两期，暂不判断趋势。' : '条长表示绝对值，负值单独标色。'}${priorInReport ? '点击比较列核对上年同期金额来源。' : ''}${interim ? '只比较历年同期累计，不混入单季。' : ''}</p>
    <button class="rs-more" data-action="upload">补传同公司财报 ${icon('plus')}</button></section>`;
}

function researchSources(report) {
  const pdf = !report.synthetic && report.source_type === 'pdf';
  return `<section class="rs-panel"><div class="rs-line"><h2>原文与公告</h2>${pdf ? `<a class="rs-more" href="/api/reports/${encodeURIComponent(report.id)}/source" target="_blank" rel="noopener">打开 PDF 原件 ↗</a>` : ''}</div>
    ${scanPanel(report)}${evidencePanel()}${companyOverview(report)}${listingRiskPanel(report)}</section>`;
}

function researchAnswers(desk) {
  if (!desk.results) return '';
  return `<div class="rs-answers" id="research-results">${desk.results}</div>`;
}

function researchQuestionRoute(report, desk) {
  if (!report.question_model_configured) return state.status?.ask === 'agentarts' ? 'AgentArts 未配置 · 仅查原文' : '仅查原文 · 未配置模型';
  if (report.question_model_provider !== 'agentarts') return '模型直连 · 未经 AgentArts';
  const status = desk.asking ? '正在分析' : desk.cloudStatus || (state.status?.agentarts_gateway_verified ? '网关已验证' : '待验证');
  return `华为云 AgentArts · ${status}`;
}

function researchAsk(desk) {
  const model = state.report.question_model_configured;
  const answers = `<div class="rs-answer-host" aria-live="polite">${researchAnswers(desk)}</div>`;
  return `<div class="rs-ask"><form data-form="research">
    <div class="rs-ask-heading"><label for="research-query">${icon('eye')} 问火眼</label>
      <small id="research-route" role="status">${esc(researchQuestionRoute(state.report, desk))}</small></div>
    <input id="research-query" name="query" aria-describedby="research-route" maxlength="300" minlength="2" required autocomplete="off" value="${esc(desk.query)}" placeholder="客户欠的钱拖了多久？">
    <button type="submit" value="local" aria-label="在本报告里查原文">查原文${model ? '' : ' ' + icon('arrow')}</button>
    ${model ? `<button type="submit" value="model" ${desk.asking ? 'disabled' : ''}>AI 分析 ${icon('arrow')}</button>` : ''}</form>${answers}</div>`;
}

function researchMast(page = state.view === 'workspace' && state.report ? 'library' : state.view) {
  const active = name => page === name ? 'aria-current="page"' : '';
  return `<header class="rs-mast"><div class="rs-wrap"><button class="rs-brand" data-intro-replay aria-label="重看火眼开场" title="重看开场"><img src="/static/favicon.svg" alt="">火眼 <small>HUOYAN</small></button>
    <nav aria-label="研究导航"><button data-action="back" ${active('workspace')}>首页</button>
    <button data-view="library" data-library="${state.reports.length ? 'saved' : 'market'}" ${active('library')}>公司研究</button>
    <button data-view="compare" ${active('compare')}>对比研究</button><button data-view="tracking" ${active('tracking')}>我的跟踪<small id="tracking-count" aria-live="polite">${trackingUnread() || ''}</small></button></nav>
    <div class="rs-tools"><button data-palette aria-label="查找报告和功能">${icon('search')}<small>查找</small></button>
    <button data-action="research-tools" aria-label="更多工具">${icon('menu')}</button></div></div></header>`;
}

function researchWorkspace() {
  const report = state.report;
  if (state.research?.id !== (report?.id || '')) {
    const initial = report ? 'deep' : 'summary';
    state.research = {id: report?.id || '', tab: initial, key: 'revenue', query: ''};
  }
  const desk = state.research;
  if (!report) return `<div class="rs-wrap rs-home">${homeView()}</div>`;
  const {name, code} = reportTitle(report);
  const industry = report.company_brief?.industry?.value;
  const panels = {summary: reportView, numbers: researchFigures, history: item => researchTrends(item, desk.key), sources: researchSources, deep: reportView};
  if (!report.interim_view && report.analysis) {
    panels.analyst = () => `<div class="rs-periods"><button data-action="research-tab" data-id="deep">返回完整核查</button></div>${analystDesk()}`;
  } else if (desk.tab === 'analyst') {
    desk.tab = 'deep';
  }
  const fullCheck = desk.tab === 'deep' || desk.tab === 'analyst';
  const overview = desk.tab === 'summary' || desk.tab === 'deep';
  const showAsk = !report.interim_view && !overview && desk.tab !== 'analyst';
  const exportButton = report.interim_view ? `<a download href="/api/reports/${encodeURIComponent(report.id)}/export?format=json">导出</a>` : '<button data-action="export">导出</button>';
  return `<div class="rs-wrap rs-page"><header class="rs-line rs-identity"><div><h1>${esc(name)}</h1><span>${esc(code)}</span>${industry ? `<small>${esc(industry)}</small>` : ''}</div>
    <div class="rs-actions"><button data-action="research-period">${esc(researchPeriod(report))} ▾</button>${trackingButton(code, name, '跟踪')}${exportButton}</div></header>
    <nav class="rs-tabs" aria-label="研究内容">${Object.entries(researchTabs).map(([key, title]) => `<button data-action="research-tab" data-id="${key}" aria-pressed="${desk.tab === key}">${title}</button>`).join('')}
    <button data-action="research-tab" data-id="deep" aria-pressed="${fullCheck}">完整核查</button></nav>
    ${report.synthetic && !overview ? '<p class="rs-warning">合成演示 · 数字、公司和页码均为虚构。</p>' : ''}
    <div class="rs-body">${panels[desk.tab](report)}</div>${showAsk ? researchAsk(desk) : ''}</div>`;
}

function researchAction(action, id) {
  const desk = state.research, report = state.report;
  if (action === 'research-tools') {
    openModal('更多工具', `<div class="modal-body rs-periods"><button data-action="research-upload">上传财报</button>
      <button data-action="research-go" data-id="library">全市场财报</button><button data-action="research-go" data-id="statistics">年报经营坐标</button>
      <button data-action="research-go" data-id="rules">规则与方法</button><button data-action="research-go" data-id="status">运行状态</button>
      <button data-action="research-intro">重看开场</button></div>`);
  } else if (action === 'research-go') {
    modal.close();
    if (id === 'library') state.libraryMode = 'market';
    setView(id);
  } else if (action === 'research-intro') {
    modal.close(); $('.rs-brand')?.click();
  } else if (['research-tab','research-chart','research-scope'].includes(action)) {
    if (action === 'research-chart') desk.key = id;
    else if (action === 'research-scope') desk.basis = id;
    else {
      desk.tab = id;
      if (id === 'summary') state.tab = 'diagnosis';
    }
    desk.query = $('#research-query')?.value ?? desk.query;
    render();
    $(`button[data-action="${action}"][data-id="${id}"]`)?.focus({preventScroll: true});
    if (action === 'research-tab' && id === 'deep') $('#workspace-panel')?.scrollIntoView({block: 'start'});
    else if (action === 'research-tab') window.scrollTo(0, 0);
  } else if (action === 'research-samples') {
    return compareSamples(report);
  } else if (action === 'research-chain') {
    return loadIndustryChain(report);
  } else if (action === 'research-chain-show') {
    modal.close();
    $('#research-chain')?.focus();
    $('#research-chain')?.scrollIntoView({block: 'start'});
  } else if (action === 'research-masters') {
    openModal('大师视角', masterPerspectives(report));
    const scenario = report.cycle_reading?.questions?.find(item => item.id === 'funding_test')?.scenario;
    if (scenario) {
      const controls = $('#modal .rs-scenario');
      controls?.addEventListener('input', () => updateFundingControls(controls, scenario));
    }
  } else if (action === 'research-basis') {
    const {cards} = researchBasisList(report);
    if (!cards.length) return;
    openModal(`判断依据 · ${cards.length} 条`, `<div class="modal-body rs-basis">${cards.map(card => `<article><h3>${esc(card.title)}</h3>${researchBasis(card)}</article>`).join('')}</div>`);
  } else if (action === 'research-watch') {
    const {code, name} = reportTitle(report);
    if (/^\d{6}$/.test(code) && report.cycle_reading?.watch) editTracking(code, name, report.cycle_reading.watch, report);
  } else if (action === 'research-metric' || action === 'research-prior') {
    const [row] = researchMetrics(report, action === 'research-prior' ? 'total' : desk.basis, [id]);
    const points = researchPoints(report, row);
    openModal(row.label, `<div class="modal-body rs-basis"><h3>${row.scope} · ${researchAmount(row)}</h3><p>上年同期 ${researchAmount(row, row.previous)} · ${researchDelta(row)}</p>
      <p>${points.length >= 2 ? '趋势：' + points.map(point => {
        const label = esc(`${point.label} ${researchAmount(row, point.value)}`);
        return point.report ? `<button data-action="market-open" class="btn-text" data-id="${esc(point.report)}">${label} ↗</button>` : label;
      }).join(' → ') : `${trendGap(report, row) || '同口径数值不足两期'}，不绘制趋势。`}</p>
      ${row.comparisonSource ? '<p>上年同期金额取自同公司上年同期财报，已与本期披露同比核对，未按增幅倒推。</p>' : ''}
      ${id === 'margin' ? '<p>毛利率 =（营业收入 − 营业成本）÷ 营业收入。两期毛利率相减得到百分点变化。</p>' : ''}
      ${periodSources([...row.sources, ...(row.priorSources || [])], '核对原文') || '<p>暂无可定位的原文，不能把缺失值当作零。</p>'}</div>`);
  } else if (action === 'research-period') {
    const peers = researchPeers(report);
    openModal('切换报告期', `<div class="modal-body rs-periods"><p>当前 · ${esc(researchPeriod(report))}</p>${peers.map(item => `<button data-action="market-open" data-id="${esc(item.id)}"><strong>${esc(researchPeriod(item))}</strong> ${esc(item.name)}</button>`).join('') || '<p>还没有其他同公司报告。</p>'}
      <button data-action="research-upload">补传财报 ${icon('plus')}</button></div>`);
  } else if (action === 'research-upload') {
    modal.close(); $('#file-input').click();
  } else if (action === 'research-ask') {
    state.claimDraft = desk.searched;
    state.claim = null;
    desk.tab = 'deep'; state.tab = 'claim';
    render();
    $('.claim-form textarea')?.focus();
  }
}

function updateResearchAnswers(desk) {
  if (state.research !== desk || state.view !== 'workspace') return;
  const host = $('.rs-answer-host');
  if (!host) return;
  host.innerHTML = researchAnswers(desk);
  const route = $('#research-route');
  if (route) route.textContent = researchQuestionRoute(state.report, desk);
  const button = $('.rs-ask button[value="model"]');
  if (button) button.disabled = Boolean(desk.asking);
  if (desk.tab !== 'deep') host.scrollIntoView({block: 'nearest'});
}

async function researchSearch(form, model = false) {
  const report = state.report, desk = state.research;
  const query = form.elements.query.value.trim();
  if (query.length < 2) return toast('请至少输入两个字。', true);
  if (desk.asking || activeFilingQuestions.has(report)) return toast('正在分析这份财报，请稍候。');
  if (model && (!report.question_model_configured || !confirmFilingQuestion(report))) return;
  const request = Symbol();
  desk.request = request;
  desk.query = query;
  desk.searched = query;
  if (model) {
    activeFilingQuestions.add(report);
    desk.asking = true;
    desk.results = '<p role="status">正在结合本期财报和原文分析…</p>';
    updateResearchAnswers(desk);
    try {
      const result = await api(`/api/reports/${encodeURIComponent(report.id)}/question`, {method: 'POST', body: JSON.stringify({text: query, consent: true, research: true, provider: report.question_model_provider})});
      if (result.provider === 'agentarts') desk.cloudStatus = result.status === 'answered' ? '上次问答成功' : '已返回 · 证据不足';
      else if (result.status === 'model_failed') desk.cloudStatus = '上次调用失败';
      else if (result.status === 'not_configured') desk.cloudStatus = '待配置';
      desk.results = filingQuestionResult(result);
    } catch (error) {
      desk.cloudStatus = error.status === 409 ? '通道已变更' : '上次调用失败';
      desk.results = filingQuestionResult({status: error.status === 409 ? 'route_changed' : 'model_failed'});
    } finally {
      activeFilingQuestions.delete(report);
      desk.asking = false;
      updateResearchAnswers(desk);
    }
    return;
  }
  const related = researchCycleAnswer(report, query);
  desk.results = '正在本期报告中找原文…';
  updateResearchAnswers(desk);
  try {
    const result = await api(`/api/reports/${encodeURIComponent(report.id)}/passages`, {method: 'POST', body: JSON.stringify({text: query})});
    if (state.report !== report || desk.request !== request) return;
    desk.results = `${related}<div class="rs-line"><strong>${result.ranking === 'trained' ? '本地研读排序' : '本地检索'} · ${esc(query)}</strong>
      <button class="rs-more" data-action="research-ask">带着问题去核查 ${icon('arrow')}</button></div>
      <p>以下是候选原文，不是已核实的结论。仅检索本报告，未调用外部模型。</p>
      ${result.sources.map(row => `<details><summary>${esc(row.page)} ${locationLabel()} · ${esc(row.text.replace(/\s+/g, ' ').slice(0, 54))}…</summary><p>${esc(row.text)}</p>${periodSources([row], '打开原文')}</details>`).join('') || '<p>没有找到匹配文字，不代表报告没有披露。试试换个关键词。</p>'}`;
  } catch {
    if (state.report !== report || desk.request !== request) return;
    desk.results = related + '<p role="alert">暂时无法查询原文，请稍后重试。</p>';
  }
  updateResearchAnswers(desk);
}
