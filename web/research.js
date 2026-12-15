"use strict";

const researchTabs = {summary: '综合解读', numbers: '财务数据', history: '历史趋势', sources: '原文与公告'};
const researchKeys = ['revenue', 'profit', 'cash', 'margin'];
const annualOverviewKeys = ['revenue', 'profit', 'deducted_profit', 'cash'];
const researchQuestions = {
  cash: '账上的利润，有多少变成了经营现金？', working_capital: '备货、回款和付款，哪一项占用了现金？',
  growth: '收入和利润，谁跑得更快？', margin: '每卖出一元钱，能留下多少毛利？',
  receivables: '客户欠的钱变多了吗？', inventory: '仓库里多出来的货，能说明什么？',
  management: '管理层的解释和数字对得上吗？',
};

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
      return {...base, scope: single ? '单季' : interim.half_year ? '半年累计' : '年初至期末',
        prior: single && !interim.risky && !row?.note ? researchNumber(row?.prior) : null,
        priorSources: single ? row?.prior_sources : [],
        value: researchNumber(single ? row?.current : row?.value),
        previous: interim.risky || row?.yoy_na ? null : researchNumber(single ? row?.yoy_previous : row?.previous),
        change: interim.risky || row?.yoy_na ? null : researchNumber(row?.yoy),
        sources: [...(row?.sources || []), ...(row?.yoy_sources || []), ...(row?.yoy_previous_sources || [])]};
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
  const year = Number(reportTitle(report).year);
  if (!year) return points;
  const third = !interim && points.length === 2 ? researchThirdYear(report, row) : null;
  if (third != null) points.unshift({label: `${year - 2} 年`, value: third});
  const history = researchHistory(report).slice(0, -1).reverse();
  const peers = researchPeers(report).filter(item => interim ? item.interim?.quarter === interim.quarter : !item.interim);
  for (const item of history) {
    if (peers.filter(peer => reportTitle(peer).year === reportTitle(item).year).length !== 1) break;
    const distance = year - Number(reportTitle(item).year);
    const value = row.key === 'deducted_profit' ? factValue(factMap(item).deducted_profit) : researchNumber(trackedMetrics(item, [row.key])[0]?.value);
    if (value == null || distance > points.length || points.length >= 5) break;
    if (distance < points.length) {
      if (Math.abs(value - points.at(-1 - distance).value) > .005) break;
    } else points.unshift({label: `${year - distance} 年同期`, value, report: item.id});
  }
  return points;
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

function marketCheckButton(report) {
  return report.cycle_reading?.market_reference ? '<button class="rs-more" data-action="research-market-check">核对市场预期</button>' : '';
}

function marketReaction(report, values) {
  const actual = Number(report.cycle_reading?.market_reference?.profit_yuan);
  const [expected, stock, index, volume] = ['expected','stock','index','volume'].map(key => {
    const raw = String(values[key] ?? '').trim();
    if (!raw) return null;
    return /^[+-]?(?:\d{1,10}(?:\.\d{0,10})?|\.\d{1,10})$/.test(raw) ? Number(raw) : NaN;
  });
  if (!Number.isFinite(actual)) return '请先核对归母净利润。';
  const hasMove = [stock, index, volume].some(value => value !== null);
  if (Number.isNaN(expected) || (!hasMove && expected === null)) return '请填公告前的利润预期或完整的三项量价数据。';
  if (hasMove && (![stock, index, volume].every(Number.isFinite) || stock <= -100 || index <= -100 || volume <= 0)) {
    return '请填完整的量价数据。涨跌幅需大于 -100%，成交量倍数需大于零。';
  }
  const gap = expected === null ? null : Math.round(actual * 100) - Math.round(expected * 1e10);
  const amount = (Math.abs(gap) / 1e6).toFixed(2);
  const result = gap === null ? '没有公告前预期，不能判断业绩是否超预期。' : !gap ? '归母净利润与填入的预期持平。' :
    `归母净利润${gap > 0 ? '高于' : '低于'}预期 ${amount === '0.00' ? '不足 0.01' : amount} 万元。`;
  if (!hasMove) return result + '缺少量价数据，不能判断市场反应。';
  const relative = (stock - index) / (100 + index) * 100;
  const direction = relative > 0 ? '跑赢' : relative < 0 ? '跑输' : '持平于';
  const strength = volume > 1 ? '放量' : volume < 1 ? '缩量' : '成交量与均值持平';
  const move = `相对收益 ${relative.toFixed(2)}%，${direction}基准；${strength}（${volume} 倍）。`;
  if (!relative || !gap) return result + move + '没有明确的双向验证。';
  const aligned = Math.sign(gap) === Math.sign(relative);
  if (!aligned) return result + move + (gap < 0 ? '反应与预期差背离。可能此前已经计价，或市场更看重新指引，不能断言利空出尽。' :
    '反应与预期差背离。看后续指引是否转弱，或此前涨幅是否已透支好消息。');
  const signal = gap < 0 ? '若后续盈利预期继续下修且持续跑输，压力更值得警惕。' : '若后续盈利预期也上修且持续跑赢，改善才更有支撑。';
  return result + move + '相对表现与预期差方向一致。' + (volume > 1 ? signal : '未放量，先看相对表现能否持续。');
}

function marketCheck(report) {
  const cycle = report.cycle_reading;
  if (!cycle?.market_reference) return;
  const profit = Number(cycle.market_reference.profit_yuan) / 1e8;
  const field = (key, label) => `<label>${label}<input type="text" inputmode="text" autocomplete="off" maxlength="22" id="rs-${key}"></label>`;
  openModal('核对市场预期', `<div class="modal-body rs-basis rs-check">
    <p>${esc(cycle.scope)} · 归母净利润 <b>${Number(profit.toFixed(10))} 亿元</b></p>
    ${field('expected', '公告前预期的归母净利润（亿元）')}
    <p class="rs-limit">只填同一报告期的预期，不用事后修订值或扣非利润。可单独核对预期，也可只填下方三项。</p>
    <h3>公告后的第一个完整交易日</h3>
    <p class="rs-limit">与前一交易日收盘比，个股用复权价，基准可选行业指数。停牌、除权或同期有重大公告时，结果可能失真。</p>
    <div class="rs-move">${field('stock','个股涨跌（%）')}${field('index','基准涨跌（%）')}${field('volume','成交量 ÷ 此前 20 日均量')}</div>
    <button class="btn btn-primary" data-action="research-market-result">核对预期与量价</button>
    <p role="status" id="rs-result"></p>
    <p class="rs-limit">只在本页计算，不保存、不联网。单日量价不能预测后续涨跌。</p></div>`);
}

function researchCycleAnswer(report, query) {
  const cards = researchCycleCards(report);
  if (/股价|成交量|预期差|跑赢|跑输|放量|缩量|超预期/.test(query) && marketCheckButton(report)) {
    return `<div class="rs-local"><p>利润同比和市场预期是两回事。先比公告前的同口径预期，再看公告后相对行业的走势和成交量。</p>${marketCheckButton(report)}</div>`;
  }
  const topics = [
    [/上年.*(?:判断|利润)|去年.*(?:判断|利润)|兑现了吗|复盘/, ['profit_review']],
    [/下期利润|明年.*利|下年.*利|利润.*(?:明年|还能|下期|未来)|利润底线|保住利润|压力测试/, ['outlook']],
    [/增收不增利|议价|以价换量|成本转嫁|利润.*(?:不涨|不增|持平|跟不上|没变)|收入.*利润/, ['pricing','unit_margin','economics']],
    [/净资产收益率|股东回报|权益乘数|权益倍数|杜邦|roe/i, ['returns']],
    [/应付|供应商|拖欠货款|延后付款|晚付/, ['settlement']],
    [/四费|费用|获客成本|销售投入|研发投入|降费|省下来的/, ['expenses']],
    [/周转|应收账款|应收款|收得快|收钱|回款速度|卖得慢/, ['turnover']],
    [/资本开支|资本支出|购建|扩产|投入加大|增加投入/, ['investment']],
    [/库存|积压|备货|滞销|产销|去库/, ['volume','recheck']],
    [/单位成本|售价|量价|价差|降价/, ['unit_margin','economics']],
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

function researchMetricButton(report, row) {
  const points = researchPoints(report, row);
  const scope = points[0]?.label === '上季' ? '上季 → 本季' : row.scope;
  return `<button data-action="research-metric" data-id="${row.key}">
    <span>${row.label} ${icon('arrow')}</span><strong>${researchAmount(row)}</strong><small>${scope} · ${researchDelta(row)}</small>
    ${researchSpark(points, row)}</button>`;
}

function researchLead(report) {
  const cards = report.reading_summary?.cards || [];
  const cash = cards.find(card => card.id === 'cash');
  const working = cards.find(card => card.id === 'working_capital');
  const cycle = report.cycle_reading;
  return cycle || report.reading_summary?.overview || working || cash || cards.find(card => card.id === 'growth') || cards[0];
}

function researchOpinion(report, lead = researchLead(report)) {
  const cycle = report.cycle_reading;
  const track = cycle?.watch && /^\d{6}$/.test(reportTitle(report).code);
  const noFacts = report.interim_view?.risky ? '本期口径有变，暂不比较' : '可核对的数据不足，暂不判断';
  const message = report.interim_view?.risky ? '存在追溯调整或合并范围变化，先核对披露口径。' : '未提取的项目不等于零。打开原文查看报表，或在完整核查中检查扫描文字与识别结果。';
  return `<article class="rs-lead" id="report-opinion"><div class="rs-label">${icon('eye')} 火眼观点 <small>${cycle ? '经营周期 · ' : ''}${esc(lead?.scope || researchPeriod(report))}</small></div>
    <h2>${esc(lead?.title || noFacts)}</h2><p>${esc(lead?.detail || message)}</p>
    ${cycle?.watch ? `<p class="rs-watch"><b>下期看什么</b>${esc(cycle.watch)}</p>` : ''}
    <div class="rs-lead-actions"><button class="rs-more" data-action="research-${lead ? 'basis' : 'tab'}" data-id="${lead ? '' : 'sources'}">${lead ? '查看判断依据' : '回到原文'} ${icon('arrow')}</button>
    ${track ? `<button class="rs-more" data-action="research-watch">跟踪这个问题 ${icon('plus')}</button>` : ''}${marketCheckButton(report)}</div></article>`;
}

function researchSummary(report) {
  const cards = report.reading_summary?.cards || [];
  const lead = researchLead(report);
  const metrics = researchMetrics(report);
  const candidates = researchCycleCards(report);
  const primary = candidates.filter(card => card.id !== 'cycle');
  const questions = report.cycle_reading ? [...primary, ...candidates.filter(card => card.id === 'cycle')].slice(0, 3) : cards.filter(card => card !== lead).slice(0, 3);
  if (questions.length < 3 && cards.includes(lead)) questions.push(lead);
  return `${researchOpinion(report, lead)}
    ${researchSwitch(report, metrics)}<div class="rs-metrics">${metrics.map(row => researchMetricButton(report, row)).join('')}</div>
    <section class="rs-questions"><div class="rs-line"><h2>${questions.length === 3 ? '三个关键问题' : '本期关键问题'}</h2></div>
    ${questions.map((card, index) => `<details><summary><em>0${index + 1}</em>${esc(researchQuestions[card.id] || card.title)}</summary>
      <div>${researchBasis(card)}</div></details>`).join('') || '<p>暂无带原文页码的判断，可以在下方查找相关披露。</p>'}</section>`;
}

function researchFigures(report) {
  const rows = researchMetrics(report);
  const interim = report.interim_view;
  return `<section class="rs-panel"><div class="rs-line"><h2>财务数据</h2><small>${rows[0].scope} · 点击指标核对依据</small></div>${researchSwitch(report, rows)}
    <div class="rs-scroll"><table><thead><tr><th>指标</th><th>本期</th><th>上年同期</th><th>变化</th></tr></thead>
    <tbody>${rows.map(row => `<tr><td><button class="rs-more" data-action="research-metric" data-id="${row.key}">${row.label}</button></td>
      <td>${researchAmount(row)}</td><td>${researchAmount(row, row.previous)}</td><td>${researchDelta(row)}</td></tr>`).join('')}</tbody></table></div>
    <p>${interim?.risky ? '本期存在口径变化，暂不计算同比。' : '未取得可比金额时保留空缺。毛利率的变动以百分点表示。'}</p>
    ${interim ? periodCompanions(interim) + balancePanel(interim.balance) : ''}
    <button class="rs-more" data-action="research-tab" data-id="deep">查看${interim ? '单季、累计与产品结构' : '经营诊断与利润现金调节表'} ${icon('arrow')}</button></section>`;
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
    <p>${missing ? '同口径数据不足两期，暂不判断趋势。' : '条长表示绝对值，负值单独标色。'}${priorInReport ? '比较列来自本期报告披露的上年同期数，点击核对原文。' : ''}${interim ? '只比较历年同期累计，不混入单季。' : ''}</p>
    <button class="rs-more" data-action="upload">补传同公司财报 ${icon('plus')}</button></section>`;
}

function researchSources(report) {
  const pdf = !report.synthetic && report.source_type === 'pdf';
  return `<section class="rs-panel"><div class="rs-line"><h2>原文与公告</h2>${pdf ? `<a class="rs-more" href="/api/reports/${encodeURIComponent(report.id)}/source" target="_blank" rel="noopener">打开 PDF 原件 ↗</a>` : ''}</div>
    ${scanPanel(report)}${evidencePanel()}${companyOverview(report)}${listingRiskPanel(report)}</section>`;
}

function researchAsk(desk) {
  return `<div class="rs-ask"><form data-form="research"><label for="research-query">${icon('eye')} 问火眼</label>
    <input id="research-query" name="query" maxlength="300" minlength="2" required autocomplete="off" value="${esc(desk.query)}" placeholder="客户欠的钱拖了多久？">
    <button type="submit" aria-label="在本报告里查原文">查原文 ${icon('arrow')}</button></form>
    <div class="rs-answers" aria-live="polite">${desk.results || ''}</div></div>`;
}

function researchMast() {
  const page = state.view === 'workspace' && state.report ? 'library' : state.view;
  const active = name => page === name ? 'aria-current="page"' : '';
  return `<header class="rs-mast"><div class="rs-wrap"><button class="rs-brand" data-intro-replay aria-label="重看火眼开场" title="重看开场"><img src="/static/favicon.svg" alt="">火眼 <small>HUOYAN</small></button>
    <nav aria-label="研究导航"><button data-action="back" ${active('workspace')}>首页</button>
    <button data-view="library" data-library="${state.reports.length ? 'saved' : 'market'}" ${active('library')}>公司研究</button>
    <button data-view="compare" ${active('compare')}>对比研究</button><button data-view="tracking" ${active('tracking')}>我的跟踪</button></nav>
    <div class="rs-tools"><button data-palette aria-label="查找报告和功能">${icon('search')}<small>查找</small></button>
    <button data-action="research-tools" aria-label="更多工具">${icon('menu')}</button></div></div></header>`;
}

function researchWorkspace() {
  const report = state.report;
  if (state.research?.id !== (report?.id || '')) {
    const initial = report && !report.interim_view ? 'deep' : 'summary';
    state.research = {id: report?.id || '', tab: initial, key: 'revenue', query: ''};
  }
  const desk = state.research;
  if (!report) return `<div class="rs-wrap rs-home">${homeView()}</div>`;
  const {name, code} = reportTitle(report);
  const industry = report.company_brief?.industry?.value;
  const panels = {summary: researchSummary, numbers: researchFigures, history: item => researchTrends(item, desk.key), sources: researchSources, deep: reportView};
  if (!report.interim_view && report.analysis) {
    panels.analyst = () => `<div class="rs-periods"><button data-action="research-tab" data-id="deep">返回完整核查</button></div>${analystDesk()}`;
  } else if (desk.tab === 'analyst') {
    desk.tab = 'deep';
  }
  const fullCheck = desk.tab === 'deep' || desk.tab === 'analyst';
  const exportButton = report.interim_view ? `<a download href="/api/reports/${encodeURIComponent(report.id)}/export?format=json">导出</a>` : '<button data-action="export">导出</button>';
  return `<div class="rs-wrap rs-page"><header class="rs-line rs-identity"><div><h1>${esc(name)}</h1><span>${esc(code)}</span>${industry ? `<small>${esc(industry)}</small>` : ''}</div>
    <div class="rs-actions"><button data-action="research-period">${esc(researchPeriod(report))} ▾</button>${trackingButton(code, name, '跟踪')}${exportButton}</div></header>
    <nav class="rs-tabs" aria-label="研究内容">${Object.entries(researchTabs).map(([key, title]) => `<button data-action="research-tab" data-id="${key}" aria-pressed="${desk.tab === key}">${title}</button>`).join('')}
    <button data-action="research-tab" data-id="deep" aria-pressed="${fullCheck}">完整核查</button></nav>
    ${report.synthetic && desk.tab !== 'deep' ? '<p class="rs-warning">合成演示 · 数字、公司和页码均为虚构。</p>' : ''}
    <div class="rs-body">${panels[desk.tab](report)}</div>${fullCheck ? '' : researchAsk(desk)}</div>`;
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
    else desk.tab = id;
    desk.query = $('#research-query')?.value ?? desk.query;
    render();
    $(`button[data-action="${action}"][data-id="${id}"]`)?.focus({preventScroll: true});
    if (action === 'research-tab') window.scrollTo(0, 0);
  } else if (action === 'research-basis') {
    const cards = [...researchCycleCards(report), ...(report.reading_summary?.cards || [])];
    openModal('判断依据', `<div class="modal-body rs-basis">${cards.map(card => `<article><h3>${esc(card.title)}</h3>${researchBasis(card)}</article>`).join('')}</div>`);
  } else if (action === 'research-market-check') {
    marketCheck(report);
    const panel = $('.rs-check');
    if (panel) panel.oninput = () => { $('#rs-result').textContent = ''; };
  } else if (action === 'research-market-result') {
    const values = Object.fromEntries(['expected','stock','index','volume'].map(key => [key, $(`#rs-${key}`).value]));
    $('#rs-result').textContent = marketReaction(report, values);
    $('#rs-result').scrollIntoView({block:'nearest'});
  } else if (action === 'research-watch') {
    const {code, name} = reportTitle(report);
    if (/^\d{6}$/.test(code) && report.cycle_reading?.watch) editTracking(code, name, report.cycle_reading.watch);
  } else if (action === 'research-metric' || action === 'research-prior') {
    const [row] = researchMetrics(report, action === 'research-prior' ? 'total' : desk.basis, [id]);
    const points = researchPoints(report, row);
    openModal(row.label, `<div class="modal-body rs-basis"><h3>${row.scope} · ${researchAmount(row)}</h3><p>上年同期 ${researchAmount(row, row.previous)} · ${researchDelta(row)}</p>
      <p>${points.length >= 2 ? '趋势：' + points.map(point => {
        const label = esc(`${point.label} ${researchAmount(row, point.value)}`);
        return point.report ? `<button data-action="market-open" class="btn-text" data-id="${esc(point.report)}">${label} ↗</button>` : label;
      }).join(' → ') : '同口径数值不足两期，不绘制趋势。'}</p>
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

async function researchSearch(form) {
  const report = state.report, desk = state.research;
  const query = form.elements.query.value.trim();
  if (query.length < 2) return toast('请至少输入两个字。', true);
  const request = Symbol();
  desk.request = request;
  desk.query = query;
  desk.searched = query;
  const output = $('.rs-answers');
  const related = researchCycleAnswer(report, query);
  desk.results = '正在本期报告中找原文…';
  output.textContent = desk.results;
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
  if (state.research !== desk || state.view !== 'workspace') return;
  const target = $('.rs-answers');
  if (target) { target.innerHTML = desk.results; target.scrollIntoView({block: 'nearest'}); }
}
