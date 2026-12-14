"use strict";

function diagnosisFact(f) {
  if (!f) return "";
  const present = value => value !== null && value !== undefined && value !== "";
  const factor = { "元": 1, "万元": 10000, "亿元": 100000000 }[f.unit];
  const meaning = {
    receivables: ["客户尚未支付、扣除坏账准备后的账面金额。", "金额增加不等于逾期或收不回来，还要看账龄和收入增长。"],
    inventory: ["期末原材料、在产品和库存商品等的账面价值，已扣除存货跌价准备。", "库存增加可能是备货，也可能是积压，仅凭余额不能判断滞销。"],
    revenue: ["这一年确认的营业收入，不代表已经收到等额现金。", "结合利润和经营现金流，才能看增长有没有转化为收益和回款。"],
    statement_revenue: ["合并利润表确认的营业收入，不是现金收款额。", "用于与成本、费用计算同口径比率。"],
    profit: ["扣除成本费用、税费等后，归属于上市公司股东的净利润。", "这是会计利润，不等于现金流，也不是全部合并净利润。"],
    total_profit: ["合并报表的净利润，包含归属于少数股东的部分。", "与归母净利润不是同一口径。"],
    deducted_profit: ["从归母净利润中剔除非经常性损益后的金额。", "可辅助观察持续盈利，但不等于全部主营利润。"],
    cashflow: ["经营活动收到的现金，减去经营活动支付的现金后的净额。", "不包含投资和筹资现金流，不等于公司全部现金余额。"],
    cost: ["取得本期营业收入对应的营业成本。", "不包含单独列示的销售、管理、研发和财务费用。"],
    selling: ["合并利润表列示的销售费用。", "费用增加可能伴随业务扩张，应结合收入规模观察。"],
    administrative: ["合并利润表列示的管理费用。", "金额变化本身不能判断管理效率。"],
    research: ["本期计入损益的研发费用。", "不等于全部研发投入，资本化部分可能不在这里。"],
    financial: ["合并利润表列示的财务费用，可能含利息及汇兑损益。", "可以为负数，不能直接理解为借款利息。"]
  }[f.id];
  const amount = value => {
    if (!present(value)) return '<strong class="missing">未提取</strong>';
    const n = Number(value);
    if (factor && Number.isFinite(n) && Math.abs(n * factor) >= 100000000) {
      return `<strong>${esc((n * factor / 100000000).toLocaleString("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2}))}<small>亿元</small></strong>`;
    }
    return `<strong>${esc(pretty(value))}</strong><small>${esc(f.unit || "")}</small>`;
  };
  const c = Number(f.current), p = Number(f.previous);
  let change = "";
  if (present(f.current) && present(f.previous) && Number.isFinite(c) && Number.isFinite(p)) {
    const diff = c - p;
    const size = factor && Math.abs(diff * factor) >= 100000000
      ? `${(Math.abs(diff * factor) / 100000000).toLocaleString("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2})} 亿元`
      : `${pretty(Math.abs(diff))} ${f.unit || ""}`;
    change = `<p class="diagnosis-fact-change">${diff === 0 ? "本期与上期持平。" : `本期比上期${diff > 0 ? "增加" : "减少"} <b>${esc(size)}</b>。`}</p>`;
  }
  const pdf = state.report?.source_type === "pdf";
  return `<div class="diagnosis-fact"><header><strong>${esc(f.label)}</strong><span>整理后的数据，不是 PDF 原表</span></header>
    ${meaning ? `<p class="diagnosis-fact-meaning">${esc(meaning[0])}</p>` : ""}
    <div class="diagnosis-fact-values"><div><span>上期 · ${esc(f.previous_period || "期间未识别")}</span>${amount(f.previous)}</div><div><span>本期 · ${esc(f.period || "期间未识别")}</span>${amount(f.current)}</div></div>
    ${change}${meaning ? `<p class="diagnosis-fact-caution">${esc(meaning[1])}</p>` : ""}
    <div class="diagnosis-fact-meta">${f.table ? `<span>来源：${esc(f.table)}</span>` : ""}
    ${f.evidence_id ? `<button class="evidence-tag" data-action="evidence" data-id="${esc(f.evidence_id)}">${icon("file")}第 ${esc(f.page)} ${locationLabel()} · ${pdf ? "查看 PDF 原页" : "查看原文"} ${icon("arrow")}</button>` : ""}</div>
    ${!present(f.current) ? `<p>${esc(f.reason || "未识别到可用数据，不填零。")}</p>` : ""}
    </div>`;
}

function diagnosisFollowup(c) {
  // The system's own reading replaces the old verification to-do list; nothing is handed back to the reader.
  const note = typeof analystNote === "function" ? analystNote(c.id) : "";
  if (note) return note;
  if (c.status !== "attention" || !c.alternatives.length) return "";
  return `<details class="diagnosis-followup"><summary>同类形态的常见成因</summary><ul>${c.alternatives.map(t => `<li>${esc(t)}</li>`).join("")}</ul></details>`;
}

function diagnosisSummary() {
  const d = state.report.diagnosis;
  return `<div class="summary-grid">${[
    ["自动提取事实", d.extracted_count, `项 / 共${d.fact_count}项`, "主要指标表与支持的合并报表"],
    ["已完成初筛", d.decided_count, "项 / 共6项", "仅表示数据满足本项计算条件"],
    ["关注信号", d.attention_count, "项", "不是企业评级，不预测股价"],
    ["暂不判断", 6 - d.decided_count, "项", "缺项或期间、单位、口径不支持"]
  ].map(([label, value, unit, note]) => `<div class="stat-card"><div class="stat-label">${label}</div><div class="stat-number">${value}<small>${unit}</small></div><div class="stat-foot">${note}</div></div>`).join("")}</div>`;
}

function diagnosisLeads(leads) {
  const guides = {
    "毛利率": {id: "gross_margin", title: "每卖一笔，赚得更多了吗？", meaning: "毛利率反映收入扣除营业成本后留下的比例。", check: "对照产品售价、原材料成本和产品结构，查看哪些变化可能影响毛利。"},
    "研发费用": {id: "research", title: "研发支出花在了哪里？", meaning: "研发费用是当期计入损益的研发支出，不等于全部研发投入。", check: "核实薪酬、股份支付和项目投入的变化，再对照研发进展；支出增加不等于成果增加。"},
    "应收账款": {id: "receivables", title: "卖出去了，钱收回来了吗？", meaning: "应收账款是客户尚未支付的款项，账面价值已扣除坏账准备。", check: "继续查看账龄、坏账准备和期后回款；余额增加不等于已经逾期。"},
    "存货": {id: "inventory", title: "是在备货，还是需要减值？", meaning: "存货是尚未结转成本的原材料、在产品和库存商品等。", check: "区分备货、库龄与跌价准备。提到存货减值，不能据此判断库存积压。"},
    "现金流": {id: "cashflow", title: "现金变化，来自哪类活动？", meaning: "现金流分为经营、投资和筹资。投资现金流不是经营现金流，不能混在一起判断回款。", check: "先确认是哪类现金流，再回查收付款明细；不能用投资现金流直接解释利润的现金含量。"},
    "非经常性损益": {id: "deducted_profit", title: "利润里，有多少是一次性的？", meaning: "非经常性损益可能包含补助、资产处置等，不等于持续经营贡献。", check: "对照扣非净利润与非经常性损益明细，核实这些收益是否可持续。"}
  };
  const groups = new Map();
  for (const lead of leads) {
    for (const term of lead.terms || []) {
      if (!groups.has(term)) groups.set(term, []);
      groups.get(term).push(lead);
    }
  }
  const cards = [...groups].map(([term, entries], index) => {
    const guide = guides[term] || {title: `如何读懂${term}？`, meaning: "这里只定位到了关键词，尚未确认上下文。", check: "请回到 PDF 原页，核对期间、单位和业务范围。"};
    // Only reuse explanations already extracted from this exact evidence page.
    const explanation = (state.report.narrative?.explanations || []).find(e => e.id === guide.id && entries.some(l => l.evidence_id === e.evidence_id && l.page === e.page));
    const pages = [...new Map(entries.map(l => [l.evidence_id, l])).values()];
    return `<article class="lead-card"><header><span class="lead-number">${String(index + 1).padStart(2, "0")}</span><span class="lead-topic">${esc(term)}</span><span class="lead-status">待核实</span></header>
      <h4>${esc(guide.title)}</h4><p class="lead-meaning">${esc(guide.meaning)}</p>
      ${explanation ? `<div class="lead-reading"><span>年报中的相关解释 · 第 ${esc(explanation.page)} 页</span><p>“主要系${esc(explanation.reason)}”</p><small>只摘录年报说法，不代表原因已经证实。</small></div>` : `<div class="lead-reading lead-unparsed"><span>已定位相关页面</span><p>尚未整理出可直接阅读的解释。</p><small>片段可能混有表格或断行，暂不自动概括。</small></div>`}
      <div class="lead-next"><strong>接下来核实什么</strong><p>${esc(guide.check)}</p></div>
      <footer>${pages.map(l => `<button class="evidence-tag" data-action="evidence" data-id="${esc(l.evidence_id)}">${icon("file")}第 ${esc(l.page)} ${locationLabel()} · ${state.report.source_type === "pdf" ? "查看 PDF 原页" : "查看原文"} ${icon("arrow")}</button>`).join("")}</footer>
      <details class="lead-raw"><summary>提取文字（备用，可能断行）</summary><p>以下是未经整理的提取片段，不是 PDF 原表，也不是已证实的原因。</p>${entries.map(l => `<div><span>第 ${esc(l.page)} 页</span><pre>${esc(l.quote)}</pre></div>`).join("")}</details></article>`;
  }).join("");
  return `<section class="diagnosis-leads"><div class="diagnosis-section-head"><div><span class="ledger-kicker">继续核实</span><h3>带着问题，回到年报。</h3></div><span>关键词命中 ≠ 原因已证实</span></div><p class="lead-intro">先了解这条线索在看什么，再决定要查什么。原始表格与提取文字不再默认铺开。</p>${cards ? `<div class="diagnosis-lead-grid">${cards}</div>` : '<p class="subtle">未检索到支持的调查线索，不补造解释。</p>'}</section>`;
}

// Plain-language ratio tiles: "每 100 元收入留下 X 元毛利" instead of "X% / 变化 Ypp".
const METRIC_WORDS = {
  gross_margin: { name: "毛利空间", base: "收入", what: "元毛利", verb: "留下", higherBad: false },
  attributable_margin: { name: "赚钱能力", base: "收入", what: "元归母净利润", verb: "留下", higherBad: false },
  expense_ratio: { name: "费用负担", base: "收入", what: "元期间费用", verb: "花掉", higherBad: true },
  cash_conversion: { name: "利润变现金", base: "净利润", what: "元经营现金", verb: "带来", higherBad: false },
  receivables_share: { name: "回款压力", base: "收入", what: "元", verb: "对应期末应收", higherBad: true },
  inventory_share: { name: "库存压力", base: "收入", what: "元", verb: "对应期末存货", higherBad: true }
};

function metricTile(m) {
  const w = METRIC_WORDS[m.id];
  const num = v => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) ? null : Number(v);
  const cur = num(m.current), prev = num(m.previous), chg = num(m.change_pp);
  const fmt = v => Math.abs(v).toFixed(2);
  const name = w ? w.name : m.label;
  const formula = `<details class="mt-formula"><summary>计算口径</summary><p>${esc(m.label)}</p><p>${esc(m.formula)}</p></details>`;
  if (cur === null) {
    return `<article class="mt-tile mt-missing"><span class="mt-name">${esc(name)}</span><div class="mt-value">未识别</div><p class="mt-read">年报中未提取到计算所需数据，不以 0 代替。</p>${formula}</article>`;
  }
  const sentence = w ? `每 100 元${w.base}${w.verb} ${fmt(cur)} ${w.what}` : `${m.label}：${fmt(cur)}%`;
  let dir = "mt-flat", trend = prev === null ? "上期数据未识别，暂不比较" : "与上期基本持平";
  const delta = chg !== null ? chg : (prev !== null ? cur - prev : null);
  if (delta !== null && Math.abs(delta) >= 0.005) {
    const up = delta > 0;
    const good = w ? (up !== w.higherBad) : null;
    dir = `${up ? "mt-up" : "mt-down"}${good === null ? "" : good ? " good" : " bad"}`;
    trend = w ? `比上期${up ? "多" : "少"} ${fmt(delta)} 元` : `比上期${up ? "上升" : "下降"} ${fmt(delta)} 个百分点`;
  }
  const scale = Math.max(100, cur, prev ?? 0);
  const bar = v => `${Math.max(0, Math.min(100, (v / scale) * 100)).toFixed(1)}%`;
  return `<article class="mt-tile ${dir}"><span class="mt-name">${esc(name)}</span><div class="mt-value">${esc(fmt(cur))}<small>/ 100 元</small></div><p class="mt-read">${esc(sentence)}</p><div class="mt-bar" aria-hidden="true"><i class="mt-now" style="width:${bar(Math.max(cur, 0))}"></i>${prev !== null ? `<b class="mt-prev" style="left:${bar(Math.max(prev, 0))}" title="上期 ${esc(fmt(prev))}"></b>` : ""}</div><p class="mt-trend">${esc(trend)}${prev !== null ? `<small>上期 ${esc(fmt(prev))}</small>` : ""}</p>${formula}</article>`;
}

function diagnosisPanel() {
  const d = state.report.diagnosis;
  if (!d) return `<div class="empty"><h3>从数字，到经营解释。</h3><p>已有报告无需重新上传，点击自动分析即可生成经营诊断。</p><button class="btn btn-orange" data-action="automatic">生成经营诊断 ${icon("arrow")}</button></div>`;
  const statuses = { attention: "值得关注", observed: "未触发规则", insufficient: "暂不判断" };
  const facts = Object.fromEntries(d.facts.map(f => [f.id, f]));
  const source = (id, page) => `<button class="evidence-tag" data-action="evidence" data-id="${esc(id)}">${icon("file")}第 ${esc(page)} ${locationLabel()} · 查看原文 ${icon("arrow")}</button>`;
  return `<div class="diagnosis-wrap">
    <section class="diagnosis-intro"><div><span class="ledger-kicker">经营透视</span><h2>不止看增长，更看增长的质量。</h2><p>${esc(d.summary)}</p><span class="diagnosis-mode">规则复算 + ${state.report.analysis?.mode === "model" ? "AI 分析师研判" : "本地研判引擎"} · 每条结论附依据</span></div><div class="diagnosis-count"><strong>${d.attention_count}<span>/ 6</span></strong><small>触发关注的主题<br>不是风险评分</small></div></section>
    <div class="diagnosis-path"><span>01 / 提取事实</span><span>02 / 复算变化</span><span>03 / 交叉印证原文</span><span>04 / 给出研判与跟踪信号</span></div>
    ${state.report.product_signals?.length || state.report.product_attribution?.length ? productMarginPanel(state.report.product_signals, false, state.report.product_attribution) : ""}
    <p class="mt-legend"><span class="mt-key good"></span>向好<span class="mt-key bad"></span>需留意<span class="mt-key prev"></span>竖线为上期位置 · 数值均换算成"每 100 元"</p><div class="diagnosis-metrics mt-grid">${d.indicators.map(metricTile).join("")}</div>
    <div class="diagnosis-section-head"><h3>六个问题，读懂经营变化。</h3><span>${d.extracted_count} / ${d.fact_count} 项事实已提取 · ${d.decided_count} / 6 项具备初筛条件</span></div>
    <div class="diagnosis-cards">${d.cards.map((c, index) => `<article class="diagnosis-card ${esc(c.status)}" id="signal-${esc(c.id)}"><div class="diagnosis-card-head"><span class="diagnosis-index">0${index + 1}</span><span class="diagnosis-status">${statuses[c.status]}</span></div><h3>${esc(c.title)}</h3><p class="diagnosis-conclusion">${esc(c.conclusion)}</p>${c.formulas.length ? `<div class="diagnosis-calculations">${c.formulas.map(t => `<p>${esc(t)}</p>`).join("")}</div>` : `<p class="subtle">${c.missing.length ? `未提取：${esc(c.missing.join("、"))}。` : "请检查基期、期间和跨表收入口径是否满足计算条件。"}</p>`}${diagnosisFollowup(c)}<details class="diagnosis-evidence"><summary>查看输入事实与来源</summary>${c.fact_ids.map(id => diagnosisFact(facts[id])).join("")}</details>${d.leads.some(l => l.terms.some(t => c.lead_terms.includes(t))) ? `<div class="diagnosis-lead-links"><small>相关原文线索 · 未验证解释是否适用</small>${d.leads.filter(l => l.terms.some(t => c.lead_terms.includes(t))).slice(0, 2).map(l => source(l.evidence_id, l.page)).join("")}</div>` : ""}</article>`).join("")}</div>
    ${state.report.review ? reviewPanel() : diagnosisLeads(d.leads)}
    <details class="diagnosis-method"><summary>方法、阈值与未覆盖范围</summary><p>${esc(d.method)} · ${esc(d.version)}</p><p>显式初筛阈值：增速差至少10个百分点；现金覆盖低于80%或下降至少20个百分点；毛利率下降且四项期间费用率上升。这些是产品规则，不是会计标准或经过标定的风险预测模型。</p><ul>${d.limitations.map(t => `<li>${esc(t)}</li>`).join("")}</ul><p>${esc(d.notice)}</p></details>
  </div>`;
}
