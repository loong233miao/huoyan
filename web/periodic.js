"use strict";

function productMarginPanel(rows, interim = false, attribution = [], referencePeriod = '') {
  if (!rows?.length && !attribution.length) return "";
  const contributors = attribution.length ? `<details class="period-contributions"><summary>哪些产品拖累了整体毛利率？</summary><p>两期分产品收入和成本均与合并总表核对后，才按「产品毛利 ÷ 公司营业收入」的同比百分点变化估算贡献。这里包含产品毛利率和收入权重变化，不等于售价或成本归因。</p><div class="product-rows">${attribution.map(row => `<div><b>${esc(row.name)}</b><span>贡献 ${periodDelta(row.impact, " 个百分点")}</span>${periodSources([row], "分产品表")}${periodSources(row.total_sources, "合并总表")}</div>`).join("")}</div></details>` : "";
  return `<section id="${referencePeriod ? 'period-product-reference' : 'period-products'}" class="period-section"><div class="mini-head"><h3>${referencePeriod ? '产品毛利率 · 半年报参考' : interim ? '收入结构与产品毛利率' : '哪些产品毛利率走低'}</h3><span>${referencePeriod ? esc(referencePeriod) : interim ? '报告披露期间 · 同比，不是单季环比' : '年报分产品表 · 同比'}</span></div><p class="subtle">${referencePeriod ? '这是上半年累计产品数据，不用于解释三季度单季变化。' : '产品自身毛利率变化，不等于对公司整体毛利率的贡献。'}</p><div class="product-rows">${rows.map(row => `<div><b>${esc(row.name)}</b><span>收入 ${esc(periodValue(row.revenue, '元'))}${row.share != null ? ` · 占总收入 ${esc(row.share)}%` : ''}${row.growth != null ? ` · 同比 ${periodDelta(row.growth, '%')}` : ''}</span><span>毛利率 ${esc(row.margin)}%${row.delta != null ? ` · 同比 ${periodDelta(row.delta, ' 个百分点')}` : ''}</span>${periodSources([row], '分产品表')}${periodSources(row.share_sources, '总收入')}</div>`).join('')}</div>${contributors}</section>`;
}

function marginCheckPanel(checks) {
  if (!checks?.length) return '';
  return `<section class="period-section" id="period-margin-check"><div class="mini-head"><h2>毛利率为什么下降？</h2><span>分清成本占比变化和产品归因</span></div><div class="period-drivers">${checks.map(c => `<article class="period-driver"><h3>${esc(c.scope)}</h3><p>毛利率 ${c.baseline != null ? `${esc(c.baseline)}% → ` : ''}<b>${esc(c.margin)}%</b>，变动 ${periodDelta(c.change, ' 个百分点')}。</p><p>每百元营业收入对应的营业成本${c.previous_cost_share != null ? `由 ${esc(c.previous_cost_share)} 元升至` : '为'} ${esc(c.cost_share)} 元。</p>${c.contributors.length ? `<p>${c.contributors.map(r => `${esc(r.name)}贡献 ${periodDelta(r.impact, ' 个百分点')}${periodSources([r], '分产品表')}`).join('；')}。这是分产品毛利和收入权重变化的合计影响。</p>` : `<p>${c.partial_products ? '分产品表未与合并表两期收入、成本对齐，不能点名哪个产品拖累了整体。' : '未取得这组比较所需的同口径分产品收入与成本，不能把跌幅归因到某个产品。'}</p>`}${periodSources(c.sources, '复算依据')}</article>`).join('')}</div></section>`;
}

function periodSources(sources, label) {
  const locations = new Map((sources || []).map(s => [`${s.report_id || s.url}:${s.page}`, s]));
  return [...locations.values()].map(s => s.url && officialPdf(s.url) && Number.isInteger(s.page) && s.page > 0
    ? `<a class="evidence-tag" href="${officialPdf(s.url)}#page=${s.page}" target="_blank" rel="noopener noreferrer">${esc(s.year)} 年同期原文 · 第 ${s.page} 页 ↗</a>`
    : s.report_id === state.report.id
    ? `<button class="evidence-tag" data-action="evidence" data-id="${esc(s.evidence_id)}">${esc(label)} · ${esc(s.page)} ${locationLabel()}</button>`
    : /^[a-f0-9]{32}$/.test(s.report_id || "") ? `<button type="button" class="evidence-tag" data-action="paired-evidence" data-id="${esc(s.evidence_id)}" data-report="${s.report_id}">${esc(label)} · 配对报告原文 ${esc(s.page)} 页</button>` : "").join("");
}

const periodLabel = item => item?.half_year ? `${item.year} 年半年报` : `${item.year} 年第 ${item.quarter} 季度`;
const periodTone = n => Number(n) < 0 ? "down" : Number(n) > 0 ? "up" : "";
const periodChange = (n, unit) => n == null ? "—" : `${Number(n) > 0 ? "+" : ""}${n}${unit}`;
const periodValue = (n, unit) => n == null ? "—" : `${pretty(n)}${unit === "%" ? "" : " "}${unit}`;
const periodDelta = (n, unit) => `<strong class="${periodTone(n)}">${esc(periodChange(n, unit))}</strong>`;
const periodYoy = row => `${periodDelta(row.yoy, row.unit === "%" ? " 个百分点" : "%")}${row.yoy_basis === "calculated" && row.yoy != null ? "<small>复算</small>" : ""}`;
const periodShortValue = (n, unit) => unit === "元" && Math.abs(Number(n)) >= 1e8 ? `${pretty(Number(n) / 1e8)} 亿元` : periodValue(n, unit);

function periodOverview(d) {
  const groups = [{name: "收入与盈利", keys: ["revenue", "profit", "deducted_profit", "gross_margin", "net_margin"]},
    {name: "现金与投入", keys: ["cashflow", "capex", "free_cashflow"]}];
  const make = (key, useCumulative) => {
    const single = !useCumulative && d.rows.find(row => row.key === key);
    const item = single || d.cumulative.find(row => row.key === key);
    return item && {item, single};
  };
  if (!d.rows.length && !d.cumulative.length) return "";
  return `<section class="period-section period-overview" id="period-overview"><div class="mini-head"><h2>期内看板</h2><span>只展示已核对的指标</span></div>${groups.map(g => {
    const entries = g.keys.map(k => make(k, d.half_year && !d.rows.length)).filter(Boolean);
    if (!entries.length) return "";
    return `<div class="period-group"><h3>${g.name}</h3><div class="period-kpis">${entries.map(({item, single}) => {
      const scope = single || d.quarter === 1 ? `第 ${d.quarter} 季度` : d.half_year ? "半年累计" : "年初至期末";
      const changeUnit = item.unit === "%" ? " 个百分点" : "%";
      return `<article class="period-kpi"><div><b>${esc(item.label)}</b><span>${esc(scope)}</span></div><strong class="period-kpi-value">${esc(periodShortValue(single ? item.current : item.value, item.unit))}</strong><p>${item.yoy != null ? `同比 ${periodDelta(item.yoy, changeUnit)}` : ""}${single && item.qoq != null ? ` <span>环比 ${periodDelta(item.qoq, changeUnit)}</span>` : ""}${item.yoy == null && (!single || item.qoq == null) ? "无可比增幅" : ""}</p>${periodSources(item.sources, "依据")}</article>`;
    }).join("")}</div></div>`;
  }).join("")}</section>`;
}

function periodCompanions(d) {
  if (!d.official_companions?.length) return "";
  return `<div class="period-companions"><strong>目录里找到了可补齐的同期财报</strong><div class="market-actions">${d.official_companions.map(row => catalogImportButton({...row, code: d.code, year: d.year}, `导入${catalogKinds[row.kind]}`, "period-companion")).join("")}</div><small>导入后会自动回到这份报告，重新核对单季和环比。</small><p id="market-import-status" role="status"></p></div>`;
}

function filingFinding(f) {
  const change = f.change != null ? ` ${String(f.change).replace(/^-/, '')}${f.unit === '%' ? ' 个百分点' : '%'}`
    : f.amount_change != null && f.direction !== '持平' ? ` ${periodShortValue(Math.abs(Number(f.amount_change)), '元')}` : '';
  if (f.key === 'cashflow' && f.previous != null && Number(f.previous) * Number(f.current) < 0) {
    return `${f.scope}${f.label}${f.comparison}由净${Number(f.previous) < 0 ? '流出转为净流入' : '流入转为净流出'}`;
  }
  return `${f.scope}${f.label}${f.comparison}${f.direction}${change}`;
}

function filingVerification(check) {
  if (!check) return '';
  const {filing, facts, note} = check;
  const headline = facts.slice(0, 2).map(filingFinding).join('，');
  const continuity = (check.continuity || []).map(x => x.label + x.conclusion).join('，');
  const link = filing && officialPdf(filing.url);
  const fact = f => {
    const tone = f.direction === '上升' ? 'up' : f.direction === '下降' ? 'down' : '';
    const companion = f.companion && officialPdf(f.companion.filing.url);
    const value = n => periodShortValue(n, f.unit) + (f.unit === '%' ? '%' : '');
    const pageLink = (url, pages, label) => `<a class="evidence-tag" href="${url}#page=${encodeURIComponent(pages[0])}" target="_blank" rel="noopener noreferrer">${label}第 ${esc(pages.join('、'))} 页 ↗</a>`;
    return `<article class="period-kpi"><div><b>${esc(f.label)}</b><span>${esc(f.scope)}</span></div>
      <strong class="period-kpi-value">${esc(value(f.current))}</strong>
      <p>${f.previous != null ? `<span>${f.comparison === '环比' ? '上一季' : '上年同期'} ${esc(value(f.previous))}</span>` : ''}<strong class="${tone}">${esc(filingFinding({...f, scope: '', label: ''}))}</strong>${f.basis === '披露增幅' ? '<small>公告披露</small>' : ''}</p>
      ${link ? pageLink(link, f.pages || [f.page], '后续原文') : ''}${f.baseline_pages?.length ? `<small>另用原报告第 ${esc(f.baseline_pages.join('、'))} ${locationLabel()}</small>` : ''}${companion ? pageLink(companion, f.companion.pages, '拆算依据：一季报原文') : ''}</article>`;
  };
  return `<section class="period-section filing-verification" aria-label="后续财报复核"><div class="mini-head"><h3>辅助证据 · 后续财报</h3>${filing ? `<span>${esc(filing.label)} · ${esc(filing.date)} 披露</span>` : ''}</div>${headline ? `<p class="filing-headline"><b>${esc(headline)}。</b></p>` : ''}${continuity ? `<p>与原报告的趋势对照：${esc(continuity)}。</p>` : ''}<p class="subtle">${esc(note)}</p>${facts.length ? `<div class="period-kpis">${facts.map(fact).join('')}</div>` : link ? marketLink(filing.url, '查看后续公告原文') : ''}</section>`;
}

function periodAiPanel(d) {
  if (!d.reading?.length || !d.ai) return "";
  const {result, job, model_configured: enabled, can_refresh: refresh} = d.ai;
  const status = job?.status;
  const content = status === "running" ? `<p class="an-running" role="status"><span class="spinner"></span>正在研读财报与相关公开披露…</p>`
    : status === "failed" ? `<div class="model-error" role="alert"><strong>调用模型功能暂时失效</strong><p>本次未生成 AI 研判。已有复算结果不受影响。</p></div>` : "";
  const button = enabled && status !== "running" && (!result || refresh || status === "failed")
    ? `<button class="btn btn-primary" data-action="run-period-analyst">${status === "failed" ? "重新调用" : result ? "更新 AI 研判" : "调用 AI 深度研判"}</button>` : "";
  return `<section class="period-section" id="period-ai"><div class="mini-head"><h2>AI 深度研判</h2>${button || (result && status !== "failed" ? '<span>已有研判</span>' : '')}</div>
    ${content}${!enabled && !result ? '<p class="subtle">模型未配置；下方保留本期规则分析。</p>' : !result && !content ? '<p class="subtle">结合本期可核实的数据与相关公开披露，解读经营处境和关键判断条件。</p>' : ''}
    ${result ? investmentJudgments(result) : ""}
    ${result?.findings?.length ? `<details><summary>公司解释与原文</summary>${result.findings.map(f => `<p>${esc(f.driver)} · ${esc(f.source.quote)} ${srcLink(f.source.evidence_id, f.source.page)}</p>`).join("")}</details>` : ""}
    ${status === "failed" ? filingVerification(job.filing_verification) : ""}</section>`;
}

function periodReadingMetric(row) {
  const unit = row.unit === '%' ? ' 个百分点' : '%';
  const hasPrior = row.prior != null && (row.delta != null || row.qoq != null);
  const qoq = row.qoq != null ? `环比 ${periodDelta(row.qoq, unit)}` : hasPrior && row.delta != null && row.unit === '元'
    ? `环比金额差 <strong class="${periodTone(row.delta)}">${Number(row.delta) > 0 ? '+' : ''}${esc(periodShortValue(row.delta, '元'))}</strong>` : '';
  const changes = [qoq, row.yoy != null ? `同比 ${periodDelta(row.yoy, unit)}` : ''].filter(Boolean);
  return `<div class="period-driver-fact"><div><b>${esc(row.label)}</b><small>${esc(row.scope)}</small></div><span>${hasPrior ? `上季 ${esc(periodShortValue(row.prior, row.unit))} → 本季 ` : ''}<strong>${esc(periodShortValue(row.current, row.unit))}</strong></span><span>${changes.join(' · ') || '暂无可比增幅'}</span></div>`;
}

function periodReading(d) {
  return `<section class="period-section period-observations" id="period-reading"><div class="mini-head"><h2>这一期值得留意</h2><span>先看数字，再看原因</span></div>${d.risky ? '<p class="period-warning">存在追溯调整或合并范围变化，不用未核对口径做归因。</p>' : ''}<div class="period-drivers">${(d.reading || []).map(card => `<article class="period-driver"><h3>${esc(card.title)}</h3>${card.facts.map(periodReadingMetric).join('')}${card.notes.length ? `<ul class="period-insights">${card.notes.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}<details><summary>核对数据依据</summary>${card.facts.map(r => `<div><b>${esc(r.label)}</b> ${periodSources(r.sources, '本期')}${r.delta != null ? periodSources(r.prior_sources, '上季') : ''}${periodSources(r.yoy_sources, '同比')}</div>`).join('')}</details></article>`).join('')}</div></section>`;
}

function periodComparison(d) {
  if (!d.rows.length) return `<p>未取得可核对的单季数字。${d.half_year ? "半年累计不是第二季度；补传一季报后才能拆分。" : "可核对原文，或上传含可选文字的完整报告。"}</p>`;
  const rows = d.rows.map(row => {
    const qoq = row.qoq != null ? periodDelta(row.qoq, row.unit === "%" ? " 个百分点" : "%")
      : row.delta != null && row.unit === "元" ? `<strong class="${periodTone(row.delta)}">${Number(row.delta) > 0 ? "+" : ""}${esc(periodValue(row.delta, "元"))}</strong><small>较上季金额差</small>` : "—";
    return `<tr><th scope="row">${esc(row.label)}</th><td>${esc(periodValue(row.current, row.unit))}${row.derived && row.unit === "元" ? '<small>累计倒算</small>' : ""}</td><td>${esc(periodValue(row.prior, row.unit))}</td><td>${qoq}${row.note ? `<small>${esc(row.note)}</small>` : ""}</td><td>${periodYoy(row)}</td></tr><tr class="period-sources"><td colspan="5"><details><summary>查看依据</summary>${periodSources(row.sources, "本季")}${periodSources(row.prior_sources, "上季")}${periodSources(row.yoy_sources, "同比复算")}</details></td></tr>`;
  }).join("");
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="单季同比和环比对比表"><table class="period-table"><thead><tr><th scope="col">指标</th><th scope="col">第 ${d.quarter} 季度</th><th scope="col">上一季度</th><th scope="col">环比</th><th scope="col">单季同比</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function balancePanel(rows) {
  if (!rows?.length) return "";
  return `<details id="period-balance" class="period-section"><summary>期末资产与负债</summary><p class="subtle">资产负债表是时点数据：本期末对比上年末，不是单季环比。货币资金不一定都能自由支配。</p><div class="table-scroll" tabindex="0" role="region" aria-label="期末资产负债对比表"><table class="period-table period-balance-table"><thead><tr><th scope="col">指标</th><th scope="col">本期末</th><th scope="col">上年末</th><th scope="col">来源</th></tr></thead><tbody>${rows.map(row => `<tr><th scope="row">${esc(row.label)}</th><td>${esc(periodValue(row.value, row.unit))}</td><td>${esc(periodValue(row.previous, row.unit))}</td><td>${periodSources(row.sources, "原文")}</td></tr>`).join("")}</tbody></table></div></details>`;
}

function periodDiagnosisGrid(cards) {
  return `<div class="period-diagnosis-grid">${cards.map((card, index) => `<article class="period-driver"><div class="period-diagnosis-kicker"><span>${String(index + 1).padStart(2, "0")}</span><span>${esc(card.scope)}</span></div><h3>${esc(card.title)}</h3><p class="period-diagnosis-detail">${esc(card.detail)}</p><details><summary>查看说明与原文</summary>${card.note ? `<p class="subtle">${esc(card.note)}</p>` : ""}${periodSources(card.sources, "原文依据")}</details></article>`).join("")}</div>`;
}

function periodSingleDetails(period, companions = '') {
  const missing = period.missing || [];
  const message = period.quarter === 1 ? '一季度暂不自动与上年第四季度配对；可先看单季同比。'
    : !period.code ? '未从原文确认证券代码，暂不自动配对。'
    : missing.length ? `补传同公司 ${period.year} 年${missing.map(quarter => quarter === 1 ? '一季报' : quarter === 2 ? '半年报' : '三季报').join('、')}后，重新打开本页补算可比数据。`
    : period.rows.some(row => row.prior == null) || !period.rows.length ? '部分指标未取得可比数据，缺项不填零。' : '已配对本库同公司、同年相邻财报。';
  return `<p class="subtle">${esc(message)}</p>${companions}${period.risky ? '<p class="period-warning">报告存在追溯调整或合并范围变化，暂停自动环比。</p>' : ''}${periodComparison(period)}
    ${period.note ? `<p class="period-warning">${esc(period.note)}</p>` : ''}<details class="period-method"><summary>怎么算</summary><p>有单季披露优先用披露值，否则用本期累计减上期累计。毛利率和归母净利率按对应单季金额复算，不拿两个累计比率相减。归母净利率＝归母净利润 ÷ 营业收入。自由现金流估算＝经营现金流净额 − 购建固定资产、无形资产和其他长期资产支付的现金。基期不为正时只显示可比金额差，不算环比百分比。</p></details>`;
}

function periodCumulative(period, expanded = false) {
  if (!period.cumulative.length || period.quarter === 1) return '';
  return `<details class="period-section" id="period-cumulative"${expanded ? ' open' : ''}><summary>年初至报告期末累计（非单季）</summary><div class="product-rows">${period.cumulative.map(row => `<div><b>${esc(row.label)}</b><span>${esc(periodValue(row.value, row.unit))}</span>${row.yoy != null ? `<span>同比 ${periodYoy(row)}</span>` : ''}${periodSources(row.sources, '累计')}</div>`).join('')}</div></details>`;
}

function periodProducts(period) {
  const reference = period.product_reference;
  return productMarginPanel(period.products, true, period.product_attribution) +
    (reference ? productMarginPanel(reference.products, true, [], reference.period) : '');
}

function periodProfile(report) {
  const period = report.interim_view;
  const chapters = [...(report.profile?.chapters || [])];
  if (!chapters.length) {
    const heading = /^([一二三四五六七八九十\d]+)、(主要财务数据|股东信息|其他重要事项|季度财务报表|合并资产负债表|合并(?:年初到报告期末)?(?:利润表|现金流量表))$/;
    for (const page of report.evidence || []) {
      for (const line of page.text.split('\n')) {
        const match = line.replace(/\s/g, '').match(heading);
        if (match && !chapters.some(item => item.title === match[2])) chapters.push({prefix: match[1], title: match[2], page: page.page});
      }
    }
  }
  const disclosures = [];
  for (const row of [...period.cumulative, ...(period.balance || [])]) {
    if (!['gross_margin', 'net_margin', 'leverage', 'receivables', 'inventory', 'money'].includes(row.key)) continue;
    const source = row.sources?.find(item => item.report_id === report.id);
    if (!source || row.value == null) continue;
    const amount = row.unit === '元';
    disclosures.push({...source, label: row.label, value: amount ? (Number(row.value) / YI).toFixed(2) : row.value, unit: amount ? '亿元' : row.unit});
  }
  return {chapters, disclosures};
}

function periodStages(report, cards) {
  const period = report.interim_view;
  const rows = [...period.rows, ...period.cumulative, ...(period.balance || [])];
  const comparable = period.risky ? [] : rows.filter(row => row.yoy != null || row.qoq != null);
  const pages = new Set(rows.flatMap(row => (row.sources || []).filter(source => source.report_id === report.id).map(source => source.page)));
  const keys = new Set(rows.map(row => row.key));
  return stageLine([
    ['read', period.half_year ? '解析半年报' : '解析季报', `${Number(report.pages || 0)} 页`, report.pages ? 'done' : 'none', [esc(periodLabel(period))]],
    ['extract', '提取指标', `${keys.size} 项`, keys.size ? 'done' : 'none', [`单季 ${period.rows.length} 项，累计 ${period.cumulative.length} 项`, '同名指标按名称去重，缺项不填零']],
    ['recompute', '复算核对', `${comparable.length} 条可比`, comparable.length ? 'done' : 'none', [period.risky ? '口径变化，暂停自动比较' : '单季和累计分别核对，不混用同比、环比']],
    ['retrieve', '检索依据', `${pages.size} 页`, pages.size ? 'done' : 'none', ['本报告中有指标来源的原文页，不含配对报告']],
    ['judge', '形成研判', `${cards.length} 项诊断`, cards.length ? 'done' : 'none', [period.ai?.result ? '已生成 AI 研判' : '本地规则核查', ...cards.map(card => esc(card.title))]],
  ]);
}

function periodLenses(report, lens) {
  const period = report.interim_view;
  const [profit, cash] = researchMetrics(report, undefined, ['profit', 'cash']);
  const ratio = profit.value > 0 && cash.value != null ? cash.value / profit.value : null;
  return `<div class="lens-strip">${[
    lens('bridge', '01', '利润 → 现金', ratio == null ? '暂不计算' : `${fixed(ratio)}<em>元 / 每元归母净利润</em>`, `${cash.scope} · 经营现金与资本开支`, ratio != null && ratio < .8 ? 'warn' : ''),
    lens('claim', '02', '观点验真', '输入你的观点', '核对财报、反证和后续披露'),
    lens('changes', '03', '变化账本', period.quarter === 1 ? '一季度同比' : '单季与累计', '增速、毛利率、产品和资产负债变化'),
  ].join('')}</div>`;
}

function periodSignalDetail(period, id) {
  const card = period.diagnosis?.find(item => item.id === id);
  return card ? `<h3>${esc(card.title)}</h3><p>${esc(card.scope)} · ${esc(card.detail)}</p><p>${esc(card.note || '')}</p>${periodSources(card.sources, '原文依据')}` : '';
}

function periodCashPanel(report) {
  const period = report.interim_view;
  const metrics = researchMetrics(report, undefined, ['profit', 'cash']);
  const single = metrics[0].scope === '单季';
  const rows = (single ? period.rows : period.cumulative).filter(row => ['profit', 'cashflow', 'capex', 'free_cashflow'].includes(row.key));
  const cards = (period.diagnosis || []).filter(card => ['cash', 'investment'].includes(card.id));
  return `<section class="period-section"><div class="mini-head"><h2>利润 → 现金 · ${metrics[0].scope}</h2>${researchSwitch(report, metrics)}</div>
    <p>先看经营现金流净额能否覆盖归母净利润，再扣除购建长期资产支出的现金，估算自由现金流。归母净利润不含少数股东损益，不能替代合并净利润做现金流量调节。</p>
    <div class="product-rows">${rows.map(row => `<div><b>${esc(row.label)}</b><span>${esc(periodShortValue(single ? row.current : row.value, row.unit))}</span>${periodSources(row.sources, '核对原文')}</div>`).join('') || '这一口径缺少可核对的金额。'}</div>
    <p class="subtle">下列诊断按各自标注期间核算。应收和存货的期末变化只能提示资金占用，不能直接解释全部差额。</p>${periodDiagnosisGrid(cards)}${balancePanel(period.balance)}</section>`;
}

function periodExplanations(report) {
  const period = report.interim_view;
  const excerpts = [];
  for (const page of report.evidence || []) {
    for (const line of page.text.split('\n')) {
      if (line.length > 12 && /主要系|主要是由于|主要原因是|所致/.test(line)) excerpts.push({text: line.trim(), page: page.page, id: page.id});
      if (excerpts.length === 8) break;
    }
    if (excerpts.length === 8) break;
  }
  return `${periodAiPanel(period)}<section class="period-section"><h2>管理层解释与原文</h2>
    <p class="subtle">${excerpts.length ? '以下为公司披露的解释片段，需结合原页上下文核对，不等于已证实的因果关系。' : '未定位到明确的解释段落，可在全文中继续核对。'}</p>
    ${excerpts.map(item => `<p>${esc(item.text)} ${srcLink(item.id, item.page)}</p>`).join('')}<button class="btn" data-action="report-search" data-query="原因">检索变动原因</button></section>
    ${period.reading?.length ? periodReading(period) : (period.insights || []).map(text => `<p>${esc(text)}</p>`).join('')}`;
}

function periodWorkspacePanel(report) {
  const period = report.interim_view;
  const cards = period.diagnosis || [];
  if (state.tab === 'claim') return claimPanel();
  if (state.tab === 'evidence') return evidencePanel();
  if (state.tab === 'bridge') return periodCashPanel(report);
  if (state.tab === 'explain') return periodExplanations(report);
  if (state.tab === 'changes') return `${readingGuide(report)}${periodOverview(period)}
    <section class="period-section" id="period-single"><div class="mini-head"><h2>单季表现</h2><button class="btn" data-action="upload">补传同公司财报</button></div>${periodSingleDetails(period, periodCompanions(period))}</section>
    ${periodCumulative(period, !period.rows.length)}${periodProducts(period)}${balancePanel(period.balance)}`;
  state.tab = 'diagnosis';
  return `<div class="diagnosis-wrap"><section class="diagnosis-intro"><div><span class="ledger-kicker">经营透视</span><h2>增长能否转化为利润和现金？</h2>
    <p>${esc(period.risky ? '本期口径有变，暂停跨期推断。' : cards[0]?.detail || '可比数据不足，回到原文核对。')}</p><span class="diagnosis-mode">单季、累计与期末余额分开核对 · 结论附原文</span></div>
    <div class="diagnosis-count"><strong>${cards.length}</strong><small>已核对的主题<br>不是风险评分</small></div></section>
    <div class="diagnosis-path"><span>01 / 提取事实</span><span>02 / 复算变化</span><span>03 / 交叉印证原文</span><span>04 / 给出研判与跟踪信号</span></div>
    ${periodDiagnosisGrid(cards)}${researchOpinion(report)}${marginCheckPanel(period.margin_check)}
    <button class="btn" data-action="open-tab" data-id="explain">查看管理层解释与 AI 研判</button></div>`;
}
