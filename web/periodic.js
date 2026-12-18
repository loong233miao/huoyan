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
  const locations = new Map((sources || []).map(s => [`${s.report_id}:${s.page}`, s]));
  return [...locations.values()].map(s => s.report_id === state.report.id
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

function periodDiagnosis(cards) {
  if (!cards?.length) return "";
  return `<section class="period-section period-observations" id="period-diagnosis"><div class="mini-head"><h2>经营诊断</h2><span>按可比口径 · 有依据才下判断</span></div>${periodDiagnosisGrid(cards)}</section>`;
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

function interimReportView() {
  const r = state.report, d = r.interim_view;
  const title = r.disclosure?.name || r.interim?.name || r.name;
  const links = [["period-guide", "速读顺序", true], ["company-overview", "公司简介", !r.synthetic && !!r.company_brief], ["listing-risk", "上市风险", !r.synthetic && !!r.listing_risk], ["period-overview", "概览", d.rows.length || d.cumulative.length], ["period-ai", "AI 研判", d.reading?.length && !!d.ai], ["period-diagnosis", "经营诊断", d.diagnosis?.length], ["period-margin-check", "毛利分析", d.margin_check?.length], ["period-claim", "观点验真", true], ["period-reading", "本期看点", d.reading?.length || d.insights.length],
    ["period-single", "单季明细", true], ["period-cumulative", "累计", d.quarter > 1 && d.cumulative.length],
    ["period-products", "产品结构", d.products?.length], ["period-product-reference", "半年报产品参考", d.product_reference?.products.length], ["period-balance", "期末资产", d.balance?.length], ["period-source", "原文", true]];
  return `<div class="period-report"><header class="subpage-heading"><div class="eyebrow"><i></i>定期财报 · ${esc(d.code || "证券代码未确认")}</div><h1>${esc(title)}</h1><p>${esc(periodLabel(d))} · 财报研读</p><div class="market-actions">${typeof trackingButton === "function" ? trackingButton(d.code, title) : ""}<button class="btn btn-primary" data-action="upload">补传同公司财报</button>${r.source_type === "pdf" ? `<a class="btn" href="/api/reports/${encodeURIComponent(r.id)}/source" target="_blank" rel="noopener">阅读原始 PDF ↗</a>` : ""}<a class="btn" download href="/api/reports/${encodeURIComponent(r.id)}/export?format=json">导出 JSON</a><button class="btn" data-view="library" data-library="saved">返回已入库</button></div></header>
    <nav class="period-nav" aria-label="财报研读目录">${links.filter(l => l[2]).map(([id, title]) => `<button class="btn" data-action="period-jump" data-id="${id}">${title}</button>`).join("")}</nav>
    ${scanPanel(r)}${readingGuide(r)}${periodOverview(d)}${r.company_brief ? companyOverview(r) : ''}${r.listing_risk ? listingRiskPanel(r) : ''}${periodAiPanel(d)}${marginCheckPanel(d.margin_check)}${periodDiagnosis(d.diagnosis)}
    <section id="period-claim" aria-label="观点验真">${claimPanel()}</section>
    ${d.reading?.length ? periodReading(d) : d.insights.length ? `<section class="period-section period-observations" id="period-reading"><h2>这一期值得留意</h2><ul class="period-insights">${d.insights.map(x => `<li>${esc(x)}</li>`).join('')}</ul></section>` : ''}
    <section class="period-section" id="period-single"><div class="mini-head"><h2>单季表现</h2><span>比率差值用百分点</span></div>${periodSingleDetails(d, periodCompanions(d))}</section>
    ${periodCumulative(d, !d.rows.length)}${periodProducts(d)}${balancePanel(d.balance)}<details class="period-section" id="period-source"><summary>在原文中搜索</summary>${evidencePanel()}</details></div>`;
}
