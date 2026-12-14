"use strict";

const guideSearch = (query, label = query) => `<button class="btn guide-link" type="button" data-action="report-search" data-query="${esc(query)}">${esc(label)}</button>`;
const guideJump = (id, label) => `<button class="btn guide-link" type="button" data-action="period-jump" data-id="${id}">${label}</button>`;
const guideEvidence = (entry, label) => entry?.evidence_id && entry.page > 0
  ? `<button class="btn guide-link" type="button" data-action="evidence" data-id="${esc(entry.evidence_id)}">${label} · 第 ${esc(entry.page)} ${locationLabel()}</button>` : "";

const businessReadingModels = [
  ["consumer", "面向消费者（To C）", "需求回暖带动增长。", "把收入变化拆成销量、售价和渠道组合，再对照毛利率、促销费用与库存。", "收入增长主要靠提价或新增门店，销量并未同步改善；或库存和促销开支同时走高。", ["销售量", "销售费用", "存货"]],
  ["enterprise", "面向企业或机构（To B）", "新订单将带动增长。", "顺着订单 → 交付与验收 → 收入确认 → 回款查，再看客户集中度和应收账龄。", "只有签约，尚未交付或验收；或者收入增长但账龄拉长、回款放慢。", ["在手订单", "收入确认", "应收账款"]],
  ["platform", "平台撮合", "交易规模扩大，变现能力增强。", "先弄清向谁、按什么收费，再比较可比期间的交易额、费率和平台收入。交易额不等于平台收入。", "交易额增长但可比费率或平台收入未改善，或者两期总额法与净额法口径不同。", ["交易额", "佣金", "净额法"]],
  ["segments", "多业务经营", "新业务贡献增长，或多业务产生协同。", "按板块看收入、毛利和投入，区分外部销售与内部交易；跨期比较先核对分部口径。", "某板块增收但不增利，或所谓协同缺少可核对的成本节约、销售或现金证据。", ["分产品", "分部信息", "关联交易"]],
];

function businessReadingPath(report) {
  const period = report.interim_view;
  const introduction = period
    ? "沿用年报确认的业务驱动，只追这一期的变化。季报没给关键指标时，先记待核实，再补读半年报、年报或专项公告。"
    : "第一次读这家公司，先弄清它在产业链哪一段、受什么周期影响、靠什么赚钱，再用下面的路径核对经营变化。";
  const companyLink = !report.synthetic && (!period || report.company_brief)
    ? guideJump("company-overview", "公司简介与来源") : "";
  return `<div class="guide-business"><div><h3>${period ? "跟踪时只查关键驱动" : "读报前：先看行业和生意"}</h3><p>${introduction}</p>
    <p>先问：卖什么、谁付钱、怎么收费、钱什么时候到账？同行对比先确认业务、期间和统计口径可比。</p>
    <div class="guide-links">${companyLink}${guideSearch("所处行业")}${guideSearch("主要业务")}${guideSearch("分产品", "分产品披露")}</div></div>
    <details class="guide-models"><summary>按生意选指标：展开核对路径</summary><p>按要分析的业务选，不给整家公司强行分类。以下说法是核对示例，不是本报告的事实。</p>
    <div class="guide-model-grid">${businessReadingModels.map(([key, label, claim, check, challenge, queries]) => `<details data-guide-model="${key}"><summary>${label}</summary><dl>
      <dt>管理层说法（示例）</dt><dd>${claim}</dd><dt>核对什么</dt><dd>${check}</dd><dt>什么会动摇判断</dt><dd>${challenge}</dd>
      </dl><div class="guide-links">${queries.map(query => guideSearch(query)).join("")}</div></details>`).join("")}</div>
    <p>没有找到依据就记为待核实；也别把同方向的数字当成因果证据。</p></details></div>`;
}

function annualReadingSteps(report) {
  const {chapters = [], audit} = report.profile || {};
  const management = chapters.find(chapter => /管理层讨论与分析|战略报告/.test(chapter.title));
  return [
    ["先看经营变化", "看经营回顾和主要财务指标。把管理层给的原因与分产品数据、合并报表和附注对照，区分已证实的变化、公司的解释和待核实的推测。", [
      guideEvidence(management, "经营章节"), guideSearch("主要财务指标"), guideSearch("变动原因"),
    ]],
    ["再看第四季度和下一年计划", "分季度表里的第四季度不是全年；有同口径数据再做单季同比。计划和目标不是已经实现的业绩。", [
      guideSearch("第四季度"), guideSearch("经营计划"),
    ]],
    ["先读审计意见，再看关键事项", "看意见类型，再读关键事项涉及哪些估计、假设或参数；关键审计事项不等于保留意见，审计参数也不是目标价。", [
      guideEvidence(audit, "已定位的审计意见") || guideSearch("审计意见"), guideSearch("关键审计事项"),
    ]],
    ["合并三表一起看", "利润表看收入怎样变成归母利润；资产负债表看应收、存货和债务占了多少钱；现金流量表先看经营现金流，再看投资与筹资。利润增长但现金没跟上，先查回款和营运资金。", [
      guideSearch("合并利润表"), guideSearch("合并资产负债表"), guideSearch("合并现金流量表"), guideSearch("现金流量表补充资料"),
    ]],
    ["有异常才翻附注", "按报表行的附注编号追原因。利润跳变先查减值、投资收益及非经常性损益；其他综合收益单独核对性质，不能直接算成当期亏损。同行对照要统一期间和口径。", [
      guideSearch("信用减值损失"), guideSearch("资产减值损失"), guideSearch("投资收益"), guideSearch("其他综合收益"),
    ]],
  ];
}

function periodicReadingSteps(period) {
  const half = period.half_year || period.quarter === 2;
  const first = period.quarter === 1;
  const hasCumulative = period.quarter > 1 && period.cumulative?.length;
  return [
    ["先看单季的新变化", (half ? "半年累计不是第二季度；没有可比一季报时，不拿半年数据代替二季度。" : "收入、归母和扣非先看单季同比；环比还要考虑季节性。") + "单季数据优先用直接披露，缺少可比数据时不硬算。", [
      guideJump("period-single", "单季明细"), ...(hasCumulative ? [guideJump("period-cumulative", "累计明细")] : []),
    ]],
    ["拿同一期间的现金核对利润", (first ? "一季度累计就是第一季度。" : "现金流常按年初至报告期末披露，不能拿累计现金流直接对照单季利润。") + "利润和现金不同步，追销售回款、应收和存货；但背离本身不是原因。", [
      guideSearch("经营活动产生的现金流量净额", "经营现金流"), guideSearch("销售商品、提供劳务收到的现金", "销售回款"),
    ]],
    ["期末余额对比上年末", "看现金、借款、应收和存货，先排除合并范围或追溯调整的影响。期末余额是时点数，不是单季发生额。", [
      ...(period.balance?.length ? [guideJump("period-balance", "期末资产与负债")] : []), guideSearch("应收账款"), guideSearch("存货"), guideSearch("短期借款"),
    ]],
    ["追变动说明，披露不够就回年报", "优先找本期披露的变动说明和合并报表。季报未详述的事项，可补查半年报、年报附注或专项公告；不要用季报替代年度审计。", [
      guideSearch("变动原因"), guideSearch("非经常性损益"), guideSearch("合并利润表"),
    ]],
  ];
}

function readingResults(report) {
  const result = report.reading_summary;
  if (!result) return "";
  return `<section class="guide-results" aria-label="火眼已核对">
    <h3>火眼已核对</h3><p class="guide-result-note">基于本期财报原文和规则复算，未调用模型。</p>
    ${result.cards.length ? `<div class="guide-result-grid">${result.cards.map(card => `<article class="guide-result">
      <span class="guide-scope">${esc(card.scope)}</span><h4>${esc(card.title)}</h4>
      <p>${esc(card.detail)}</p>
      ${card.disclosure ? `<p><strong>公司披露：</strong>${esc(card.disclosure)}</p>` : ""}
      ${card.limit ? `<p class="guide-limit">${esc(card.limit)}</p>` : ""}
      <div class="guide-links">${periodSources(card.sources, "核对原文")}</div>
    </article>`).join("")}</div>` : `<p>当前未取得足够可靠、可定位的财报数据，不能自动判断；未识别不等于零。</p>`}
  </section>`;
}

function readingGuide(report) {
  const period = report.interim_view;
  const id = period ? "period-guide" : "report-guide";
  const title = period ? (period.half_year || period.quarter === 2 ? "半年报速读" : "季报速读") : "年报速读";
  const pdf = `/api/reports/${encodeURIComponent(report.id)}/source`;
  const official = !report.synthetic && typeof officialPdf === "function" ? officialPdf(report.disclosure?.url) : "";
  const source = report.synthetic ? "当前是合成练习，不能用于判断真实公司。"
    : official ? `先看本期结论，需要复核时再打开依据。<a href="${official}" target="_blank" rel="noopener noreferrer">巨潮资讯原件 ↗</a>`
    : `先确认公司、报告期和更正版本；上传来源请自行核实。${report.source_type === "pdf" ? `<a href="${pdf}" target="_blank" rel="noopener noreferrer">上传 PDF 原件 ↗</a>` : "当前仅有文本。"} <a href="https://www.cninfo.com.cn/" target="_blank" rel="noopener noreferrer">去巨潮找全文 ↗</a>`;
  const steps = period ? periodicReadingSteps(period) : annualReadingSteps(report);
  const business = businessReadingPath(report);
  return `<section class="reading-guide" id="${id}" aria-labelledby="${id}-title">
    <header><div><h2 id="${id}-title">${title}</h2><p>${source}</p></div><button type="button" class="btn" data-action="report-search" data-query="">全文检索</button></header>
    ${readingResults(report)}
    <details class="guide-method"${report.reading_summary ? "" : " open"}><summary>查看速读方法</summary>
      ${period ? "" : business}
      <ol>${steps.map(([name, detail, links]) => `<li><div><h3>${name}</h3><p>${detail}</p><div class="guide-links">${links.filter(Boolean).join("")}</div></div></li>`).join("")}</ol>
      ${period ? business : ""}
      <footer><span>仅作初筛：数据用来排除不成立的判断，不用来确认买卖。</span><span>读法参考：<a href="https://www.zhihu.com/question/381804940/answer/2023672802448778282" target="_blank" rel="noopener noreferrer">MR Dang（知乎）↗</a> · 王家 CFA</span></footer>
    </details>
  </section>`;
}
