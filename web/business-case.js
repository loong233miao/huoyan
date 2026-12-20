"use strict";

const businessCases = [
  [/磷肥|磷酸[一二]铵|磷复肥/, '磷肥', '出口与海外供给 → 国内成交价；磷矿自给、硫磺和合成氨采购 → 单吨成本；吨差 × 外销量 → 产品毛利', '出口受限或硫磺涨价快于转嫁时，国际涨价未必增利。核对矿石自给率和每吨耗硫。'],
  [/煤制|煤化工|煤基|煤头/, '煤化工', '原料煤到厂价 × 单耗 + 能耗 → 单位成本；油基替代品价格 → 售价；价差 × 装置销量 → 毛利', '油煤比下降时查长协煤比例与检修损失，不能照搬现货价差。'],
  [/制冷剂|氟化氢|氟化工|氟聚合物/, '氟化工', '配额与开工 → 有效供给；萤石、氢氟酸 → 成本；实际成交价差 × 分品种销量 → 毛利', '若新增配额被终端需求减弱抵消，核对库存和各代制冷剂销量。'],
  [/炼油|石油化工|成品油|石化系列|炼化/, '炼化', '原油采购与库存计价 → 加工成本；成品油与化工品收率 × 售价 → 桶毛利；加工量 → 毛利总额', '排除油价波动产生的库存损益，再看装置负荷和检修。'],
  [/精细化工|特种化学品|电子化学品|化学助剂/, '精细化工', '客户认证 → 可交付品种；有效产能 × 良率 × 订单消化率 → 销量；产品组合与单位价差 → 毛利', '认证不等于复购，核对新产品放量和老产品降价。'],
  [/光模块|光通信|光收发|光器件/, '光通信', '算力投资 → 采购与验收；各代出货量 × 成交均价 → 收入；光芯片成本和良率 → 毛利', '若大客户推迟验收，先查备货、应收与回款。'],
  [/房屋建筑|基建工程|工程承包|建筑施工/, '工程承包', '新签与存量合同 → 履约进度 → 确认收入 → 合同资产与结算 → 现金', '若合同增长但结算和回款落后，不以新签额推算当期利润。'],
  [/白酒|系列酒|酒类/, '白酒', '终端动销 → 渠道补货 → 出厂销量；扣返利后的均价与产品结构 → 毛利', '对比批价、合同负债与经销库存，排除压货。'],
  [/电力销售|发电业务|售电/, '发电', '有效装机 × 利用小时 × 上网比例 × 电价 → 收入；燃料成本与折旧 → 利润', '核实来水、燃料长协和结算电价。新增装机不等于发电量。'],
  [/电池|储能系统/, '电池与储能', '装机与渠道库存 → 出货量；材料价格与调价时滞 → 单位价差；良率与利用率 → 固定成本摊薄', '成本下降若慢于降价，出货增长也可能减利。'],
];

function mainBusiness(products) {
  const rows = (products?.rows || []).filter(item => !item.offset && item.sales > 0).sort((left,right) => right.sales-left.sales);
  const first = rows[0];
  if (!first || /^(其他|其它|未分类|未分配)/.test(first.name) || rows[1]?.sales === first.sales) return null;
  return first;
}

function businessPath(context) {
  const {row,review,products} = context;
  if (/银行/.test(row.industry)) return {name:'银行',driver:'平均生息资产 × 净息差 + 非息净收入 − 费用 − 信用减值 → 税前利润',check:'同时看净息差、信用成本和资本消耗，避免把少提拨备当经营改善。',basis:'行业分类'};
  const product = mainBusiness(products);
  if (row.industrial && product && products.period === row.period && products.complete && product.share >= 50) {
    const rule = businessCases.find(([pattern]) => pattern.test(product.name));
    if (rule) return {name:rule[1],driver:rule[2],check:rule[3],basis:`最大分项「${product.name}」，仅解释该业务`};
  }
  return {...review.model,name:review.model.label,basis:'行业假设，待核主营'};
}

function matchedQuestions(context, top, signed) {
  const {row,forensics,capacity} = context;
  const questions = [];
  const add = (title,first,second,action) => questions.push({title,first,second,action});
  const rates = row.rates;
  if (top?.bridge && Math.sign(top.bridge.volume)*Math.sign(top.bridge.price) < 0) {
    add(`${top.name}的收入表现能否用需求走强解释？`,
      `林奇｜销量变化贡献 ${screenAmount(top.bridge.volume)}。${top.bridge.volume > 0 ? '实物放量支持出货增加。' : '出货量不支持需求扩张。'}`,
      `段永平｜均价变化贡献 ${screenAmount(top.bridge.price)}。${top.bridge.price > 0 ? '均价托住收入，但可能源于供给收缩或品种切换。' : '需要排除降价换量。'}`,
      '比较下一期同品销量、均价及渠道存货；二者不同向时，暂不认定定价权。');
  }
  if (signed && Number.isFinite(rates.revenue)) {
    add('新签合同是否已转入营收？',`林奇｜累计新签同比 ${screenPct(signed.contracts.growth)}，是未来工作量线索。`,
      `芒格｜同期营收同比 ${screenPct(rates.revenue)}，期末应收同比 ${screenPct(rates.receivables)}，可能由旧合同结转。`,
      '按同批合同核对验收和回款。只有增速差，不能确认转化率。');
  }
  const stress = forensics?.tests.find(item => item.label.includes('结清超出成本增幅'));
  const cash = forensics?.rows?.[0]?.cash;
  if (stress && Number.isFinite(cash)) add('不依靠应付扩张，经营现金仍为正吗？',
    `巴菲特｜本期累计经营现金 ${screenAmount(cash)}。`, `芒格｜若结清超出成本增幅的应付，余 ${screenAmount(stress.value)}。`,
    cash > 0 && stress.value <= 0 ? '压力假设下现金由正转为非正。查期后付款与信用期，尚不能认定延付。' : '这项压力未改变现金正负判断，仍要排除季节性结算。');
  if (capacity?.status === 'matched' && Number.isFinite(row.peers?.revenue?.median)) {
    const median = row.peers.revenue.median;
    add('行业收入变化能否证明产能趋紧？',`林奇｜同行单季营收增速中位数 ${screenPct(median)}。`,
      `马克斯｜行业大类同期产能利用率同比 ${screenGap(capacity.delta)}。`,
      median > 0 && capacity.delta < 0 ? '增收与利用率下行并存，先查价格和新增供给，不能认定产能紧张。' : '大类和细分行业范围不同，需查同品新增产能和订单。');
  }
  const now = row.quarter, old = row.base;
  if ([now.revenue,old.revenue,now.core,old.core].every(Number.isFinite) && row.industrial && Math.min(now.revenue,old.revenue)>0) {
    const scale = (now.revenue-old.revenue)*old.core/old.revenue;
    const margin = now.core-old.core-scale;
    add('扣非变化主要来自规模，还是利润率？',`林奇｜固定上年同季扣非净利率，收入变动贡献 ${screenAmount(scale)}。`,
      `段永平｜按本季收入，净利率变动贡献 ${screenAmount(margin)}。`,
      `${scale*margin < 0 ? '两项贡献互相抵消。' : '两项没有反向抵消。'}${Math.abs(scale) > Math.abs(margin) ? '先核对销量和价格。' : '先核对成本、业务组合和费用。'}算术拆分不能证明原因。`);
  }
  const ratios = context['annual-evidence']?.reports[0]?.ratios || [];
  const spread = ratios.find(item => item.label === '净息差'), risk = ratios.find(item => item.label === '信用成本');
  if (spread && risk) add('银行利差变化是否被信用成本抵消？',`段永平｜年度净息差同比 ${screenGap(spread.delta)}。`,
    `格雷厄姆｜信用成本同比 ${screenGap(risk.delta)}，另核对不良资产迁徙。`, '前者基于平均生息资产，后者基于平均贷款，不能直接相减。');
  return questions;
}

function growthReplay(result) {
  if (!result) return '';
  if (result.reason) return `<p>年报反例复盘未执行：${esc(result.reason)}。不把缺数视为增长中断。</p>`;
  const {year,inputs,outcome,actual,scale,margin} = result;
  const verdict = signal => signal === actual ? '方向相符' : signal ? '误报增长' : '漏掉增长';
  const metrics = [['revenue','营业收入'],['core','扣非归母'],['cash','经营现金净额']];
  const rows = metrics.map(([key,label]) =>
    [label, ...[inputs[key][1],inputs[key][0],outcome[key][1],outcome[key][0]].map(screenAmount)]);
  const misses = metrics.filter(([key]) => inputs[key][0] <= inputs[key][1]).map(([,label]) => label);
  const split = Number.isFinite(scale) && Number.isFinite(margin) ?
    `次年扣非变动 ${screenAmount(outcome.core[0]-outcome.core[1])}：按上年净利率，收入变化贡献 ${screenAmount(scale)}；按次年收入，净利率变化贡献 ${screenAmount(margin)}。${Math.abs(margin) > Math.abs(scale) ? '先复核成本、费用与产品结构。' : '先复核交付量与售价。'}这只是算术分解。` : '跨期基数或正收入条件未满足，不拆解规模和净利率。';
  return `<details><summary>${esc(year)} → ${esc(year+1)} 年报复盘 · 只看营收${verdict(result.revenue)}，三项联查${verdict(result.joint)}</summary>
    ${result.adjusted?.length ? `<p>${esc(result.adjusted.join('、'))} 年报含调整列，采用与原表同比增减率相符的调整后口径。</p>` : ''}
    <p>只用 ${esc(year)} 年报初筛：${misses.length ? `${result.revenue ? '营业收入增长，但' : ''}${misses.join('、')}未同比增加，三项联查不通过` : '营业收入、扣非和经营现金均同比增加'}。次年实际扣非${actual ? '增加' : '未增加'}。</p>
    ${screenTable(['项目',`${esc(year-1)} 年`,`${esc(year)} 年`, '次年披露的同期数',`${esc(year+1)} 年`],rows)}
    <p>${esc(split)}</p><small>仅检验把当年增长信号外推一年会怎样，不是当时的真实预测。增加包括亏损缩小，不代表已经盈利。</small>
    ${operatingPage(result.start_url,result.start_page,'起点')}${operatingPage(result.end_url,result.end_page,'结果')}</details>`;
}

function researchCoverage(context) {
  const {row,operations,products,forensics,capacity} = context;
  const annual = context['annual-evidence'];
  const reports = annual?.reports || [];
  const statuses = context.evidenceStatus || {};
  const status = (key,description) => statuses[key] || description || '未查';
  const rows = [['三表',`${context.history.filter(item => item.quarter && Number.isFinite(item.quarter.revenue)).length} 季可拆收入`,'快照可能含重述'],
    ['产品',status('products',products?.period),products?.complete && Math.abs(products.gap)<1 ? '分项合计已核对' : '不能归因全部收入'],
    ['经营原文',status('operations',operations?.coverage),operations?.sources.some(item => item.tables.volume?.some(entry => entry.bridge)) ? '部分量价可拆' : '量价未勾稽'],
    ['年报文字层',status('annual-evidence'),reports.length ? reports.map(item => `${item.year}：${item.readable || 0}/${item.total || '未知'} 页可读`).join('；') : '附注风险未知']];
  if (row.industrial) rows.push(['明细排雷',status('forensics'),forensics?.rows?.length === 2 ? '有同期对照' : '缺同期明细'],['产能',status('capacity'),capacity?.phase || '行业周期未确认']);
  rows.push(['长期记录',status('long-review'),context['long-review']?.issues.join('；') || '快照不能还原历史时点预期']);
  return rows;
}

function expectationReading(snapshot) {
  if (!snapshot) return '<p>未取得可核实的机构 EPS，不能判断超预期。</p>';
  const estimates = snapshot.estimates.map(item => `${esc(item.year)}E：${item.eps.toFixed(3)} 元`).join('；');
  return `<p><b>最新机构预期 · 独立于历史判断</b>　${estimates}</p><small>东方财富 RPT_WEB_RESPREDICT · 查询日 ${esc(snapshot.observed)}。评级机构数 ${esc(snapshot.ratings ?? '未知')}，不代表各年预测样本数。没有历史快照时间，不能用来判断过去是否超预期或与扣非总额直接比较。</small>`;
}

function noteAmountText(item) {
  const amount = entry => `${screenAmount(entry.part)} / ${screenAmount(entry.total)} = ${screenPct(entry.rate)}`;
  return `${item.label}：本期 ${amount(item.current)}${item.prior ? `，上期 ${amount(item.prior)}` : ''}。${item.issue || `变化 ${screenGap(item.delta)}。`}`;
}

function managementRecord(records) {
  if (!records?.length) return '';
  const settled = records.flatMap(record=>record.plans).filter(plan=>Number.isFinite(plan.actual));
  const entries = records.map(record=>{
    const body = record.plans.map(plan=>`<p>${esc(plan.text)} ${operatingPage(record.url,plan.page,'计划')}${(plan.other_pages || []).map(page=>operatingPage(record.url,page,'同一目标')).join('')}</p>${Number.isFinite(plan.actual) ? `<p>${esc(plan.year)} 年营业收入 ${screenAmount(plan.actual)}，相差 ${screenAmount(plan.gap)}，${plan.met ? '达标' : '未达标'}。${operatingPage(plan.actual_url,plan.actual_page,'实绩')}</p>` : '<p>没有可自动核验的同口径结果。</p>'}`).join('');
    return `<p><b>${esc(record.year)} 年报</b>　${esc(record.issue || (body ? '' : '未识别到明确经营计划'))}</p>${body}`;
  }).join('');
  return `<details><summary>五年经营计划 · 可比 ${settled.length} 项，达标 ${settled.filter(plan=>plan.met).length} 项</summary><small>仅查询每份年报前 130 页文字层。集团营业收入目标与次年同名金额比较，需另核合并范围；不作为诚信评级。</small>${entries}</details>`;
}

function researchHearing(context,tests,questions) {
  const {row,review,comparison,capacity,plan,basis} = context;
  const long = context['long-review'];
  const history = long?.performance;
  const recent = long?.rows.at(-1);
  const alerts = long?.checks.filter(item=>item.year === recent?.year) || [];
  const annual = context['annual-evidence']?.reports?.[0];
  const groups = comparison?.groups || [];
  const drivers = groups.filter(item=>item.count>=3 && Number.isFinite(item.median));
  const chain = drivers.map(item=>`${item.side}${item.industry} ${item.count} 家，单季增速中位数 ${screenPct(item.median)}，${item.growing} 家增收`).join('；');
  const downstream = drivers.filter(item=>item.side === '下游');
  const pressure = Number.isFinite(row.rates.inventory) && Number.isFinite(row.rates.revenue) ? row.rates.inventory-row.rates.revenue : null;
  const opposing = [];
  const support = [];
  const limits = [];
  const sources = [];
  const settled = (long?.plans || []).flatMap(record=>record.plans).filter(plan=>Number.isFinite(plan.actual));
  if (settled.length) {
    const misses = settled.filter(plan=>!plan.met);
    const record = `五年经营计划中有 ${settled.length} 项可比营业收入目标，${misses.length} 项未达到。`;
    if (misses.length) opposing.push(`${record} 先区分行业冲击、合并范围变动与执行偏差。`);
    questions.push({title:'过去的收入计划能当作未来业绩吗？',first:record,second:`最近可比的 ${settled[0].year} 年目标与实际之差为 ${screenAmount(settled[0].gap)}。`,action:'比较同业需求、项目进度和回款，不能用目标代替实绩或将偏差等同失信。'});
  }
  for (const item of annual?.amounts || []) {
    const text = `${annual.year} 年报 · ${noteAmountText(item)}`;
    sources.push({text,url:annual.url,page:item.page});
    if (item.issue) limits.push(`${item.label}：${item.issue}`);
    if (item.label.includes('应收') && item.delta > 0) opposing.push(`${text} 核实期后回款和信用损失。`);
    if (item.label.includes('存货') && item.delta < 0 && item.current.total>item.prior.total) opposing.push(`${text} 存货余额增加且准备率下降，核查库龄与售价，不代表少提。`);
  }
  const add = (name,evidence,challenge,source) => {
    const view = tests.find(item=>item.name === name);
    if (view) {
      view.evidence += ` ${evidence}`;
      view.challenge += ` ${challenge}`;
      view.source = source;
    } else tests.push({name,title:'长期经营反证',direction:0,evidence,challenge,source});
  };
  if (history?.count >= 3 && Number.isFinite(history.free)) {
    const cash = `${history.first}–${history.last} 有 ${history.positive}/${history.count} 年购建后现金为正，去掉最好一年后合计 ${screenAmount(history.excluding_best)}。`;
    add('巴菲特',cash,'扣购建后的现金还不是可分配给股东的钱。区分扩产和维持投入，再看现金是否依赖单年。','股东盈余检验 · 伯克希尔 1986 年股东信；这里采用购建后现金作为代理');
    (history.excluding_best > 0 ? support : opposing).push(cash);
    questions.push({title:'现金充裕能否证明资本配置有效？',first:`巴菲特｜${cash}`,second:'段永平｜目前只有资产负债表留存余额变化，缺少可归因于新增投入的资本回报序列。',action:'对照已实施分配、并购对价、股数变化和项目投入，再判断资本配置；现有数据不足时不推断再投资效率。'});
  } else if (row.industrial) limits.push('连续三年以上的购建后现金未确认');
  if (alerts.length) {
    const flags = alerts.map(item=>item.title).join('；');
    const distinct = new Set(alerts.map(item=>item.group)).size;
    const text = `${recent.year} 年有 ${distinct} 类异常：${flags}。`;
    opposing.push(text);
    add('查理·芒格',text,alerts.map(item=>item.check).join(''),'逆向检验 · 东方财富年度合并三表，不据此认定舞弊');
    for (const alert of alerts) {
      const topic = {资金:'资金可用性',周转:alert.title.includes('存货')?'资产减值':'收入确认与回款',收现:'收入确认与回款',付款:'现金流与供应商融资',研发:'利润与费用跨期',扩产:'资产减值',并购:'资产减值'}[alert.group];
      const lead = annual?.year === recent.year && annual.leads.find(item=>item.label===topic);
      if (lead) sources.push({text:`${alert.title}：${alert.evidence} 附注线索「${lead.key}」，需核实是否同一事项。`,url:annual.url,page:lead.page});
    }
  }
  if (chain) {
    add('霍华德·马克斯',chain+'。','若下游增收家数不足半数而供给扩张，先推演降价；行业映射不是实际客户名单。','二阶思维 · 《投资最重要的事》；同行数据仅作背景');
    if (downstream.length && Number.isFinite(row.yoy.revenue)) {
      const divergence = downstream.every(item=>item.median <= 0) && row.yoy.revenue > 0;
      if (divergence) opposing.push('公司增收，但所映射下游行业增速中位数均非正；终端需求还需验证。');
      questions.push({title:'如果终端并未复苏，本季增收还有什么解释？',first:`林奇｜本季收入同比 ${screenPct(row.yoy.revenue)}。`,second:`马克斯｜${chain}。`,action:divergence ? '分开检验提价、补库存与份额转移。下一季若应收和库存继续快于收入，先否定回款同步改善。' : '行业收入含量价和结构变化。用下一期同品销量、均价与渠道库存区分真实动销和补库。'});
    }
  } else limits.push('上下游样本未可靠映射');
  if (capacity?.status === 'matched' && pressure > 0 && capacity.delta < 0) opposing.push(`大类利用率下行，存货增速比累计收入快 ${screenGap(pressure)}，先核实新增产能和价格压力。`);
  const streak = long?.rows.filter(item=>!item.reason && !item.revised && !item.source_only && Number.isFinite(item.eps) && Number.isFinite(item.profit)) || [];
  if (recent && !recent.revised && !recent.source_only && streak.length >= 2 && streak.at(-1).year === recent.year && streak.at(-2).year === recent.year-1) {
    const prior = streak.at(-2);
    const text = `${recent.year} 归母变动 ${screenAmount(recent.profit-prior.profit)}，基本 EPS 从 ${prior.eps.toFixed(3)} 到 ${recent.eps.toFixed(3)} 元。`;
    add('彼得·林奇',text,'每股收益和总利润不同向时，核实送转、增发和股本加权口径。','增长质量 · 《彼得·林奇的成功投资》；报告年度每股口径');
    if (recent.profit>prior.profit && recent.eps<=prior.eps) opposing.push('归母利润增加而每股收益未增加，警惕增长被稀释。');
  }
  if (recent && !recent.reason && [recent.inventory,recent.receivables,recent.core].every(Number.isFinite) && recent.inventory+recent.receivables>0 && recent.core>0) {
    const ratio = recent.core/(recent.inventory+recent.receivables)*100;
    add('格雷厄姆',`以 ${recent.year} 年末应收和存货为暴露，按一比一冲减全年扣非的盈亏平衡损失率为 ${screenPct(ratio)}。`,'忽略税盾、回收和少数股东。若比率高于 100%，即使两项全部损失也不足以单独抹去该年扣非。','安全边际 · 《聪明的投资者》第 20 章；压力算式为火眼假设');
  }
  if (recent?.revised) limits.push('长期三表含所选披露日之后的更新，不能作为当时的预测依据');
  if (long?.issues.length) limits.push(...long.issues);
  if (!annual || annual.status!=='read') limits.push('年报附注尚未核对');
  if (!row.industrial && /银行/.test(row.industry)) {
    for (const item of annual?.ratios || []) {
      if (!['净息差','信用成本','不良贷款率','拨备覆盖率'].includes(item.label)) continue;
      const good = ['净息差','拨备覆盖率'].includes(item.label) ? item.delta>0 : item.delta<0;
      if (item.delta) (good ? support : opposing).push(`${annual.year} 年${item.label}同比 ${screenGap(item.delta)}。`);
    }
  }
  const target = plan?.targets[0] || (!plan && plan !== null && basis ? quarterScenario(row,basis,0,0)?.targets[0] : null);
  const levels = target ? [['revenue','营收'],['core','扣非'],['cash','经营现金']].filter(([key])=>Number.isFinite(target[key])).map(([key,label])=>`${label} ${screenAmount(target[key])}`).join('、') : '';
  const next = levels ? `${target.period} 查单季${levels}。任一低于门槛，重新核对当前假设；未设情景时用上年同季。` : '缺完整、有效的季度假设或可比基数，不设数字门槛。';
  const positive = [...support,...(review.pro || [])].slice(0,3);
  const negative = [...opposing,...review.risks.map(item=>item.title),...(review.con || [])].slice(0,3);
  const conclusion = positive.length && negative.length ? '证据有分歧，不能把改善直接外推。' : !positive.length ? '支持增长延续的证据不足。' : '已有支持证据，仍需下一期验证。';
  return {positive,negative,limits,conclusion,next,sources,performance:history,expectations:long?.expectations,plans:long?.plans};
}

function hearingReading(hearing) {
  if (!hearing) return '';
  const list = (title,items) => `<p><b>${title}</b>　${esc(items.join('；') || '暂无可核依据。')}</p>`;
  return `<details><summary>正方、反方与复核 · ${esc(hearing.conclusion)}</summary>
    ${list('支持经营改善',hearing.positive)}${list('反对直接外推',hearing.negative)}${list('证据边界',hearing.limits)}
    <p>复核顺序：先查口径与缺失，再查同业、现金与利润是否相互印证。跨期快照不当作原始披露，方法数量不当作独立证据数量。</p>
    ${hearing.performance?.first ? `<p>${esc(capitalSummary(hearing.performance))}</p>` : ''}${expectationReading(hearing.expectations)}</details>${managementRecord(hearing.plans)}`;
}

function capitalSummary(performance) {
  if (!performance?.first) return '缺连续两年同主体三表，不判断长期投入回报。';
  const text = [`${performance.first}–${performance.last}，连续 ${performance.count} 年。`];
  if (Number.isFinite(performance.free)) text.push(`经营现金合计 ${screenAmount(performance.cash)}，合并净利润 ${screenAmount(performance.net)}。扣购建支出后 ${performance.positive} 年为正，合计 ${screenAmount(performance.free)}，去掉最好一年余 ${screenAmount(performance.excluding_best)}。`);
  return text.join('');
}

function longReading(data) {
  const years = [...data.rows].reverse();
  const column = (key,label) => [label,...years.map(row => screenAmount(row[key]))];
  const statements = years.length ? screenTable(['项目',...years.map(row => esc(row.year))],Object.entries({revenue:'营业总收入',cost:'营业成本',profit:'归母',core:'扣非归母',net:'合并净利润',cash:'经营现金',capex:'购建付现',depreciation:'折旧',acquisition:'取得子公司等净付现',borrow:'借款流入',repayment:'偿债付现',funds:'货币资金',short:'短借',long:'长借',interest:'财务费用中利息收入',receivables:'应收账款',collected:'销售收现',inventory:'存货',payable:'应付账款',cip:'在建工程',fixed:'固定资产',research:'研发费用',development:'开发支出',credit:'信用减值损益',impairment:'资产减值损益',goodwill:'商誉',retained:'未分配利润',reserve:'盈余公积',parent:'归母权益',assets:'总资产',debt:'总负债',equity:'权益'}).map(([key,label]) => column(key,label))) : '';
  const versions = years.map(row => {
    const latest = row.latest ? `；当前公开快照仅供查看：${[['revenue','收入'],['profit','归母'],['core','扣非'],['cash','经营现金']].filter(([key])=>Number.isFinite(row.latest[key])).map(([key,label])=>`${label} ${screenAmount(row.latest[key])}`).join('、') || '关键金额缺失'}，不参与历史推论` : '';
    const values = [['revenue','营收'],['core','扣非'],['cash','经营现金']].filter(([key])=>Number.isFinite(row[key])).map(([key,label])=>`${label} ${screenAmount(row[key])}`).join('、');
    const standalone = row.source_only ? `；年报单年金额 ${values || '不可用'}，不并入跨年推論` : '';
    return `<p>${esc(row.year)}：${esc(row.source_status || row.reason || `${row.source_timing || '来源更新时间已核'}；最近观察 ${Object.values(row.observed || {}).sort().at(-1) || '未知'}；数据更新 ${Object.values(row.updates).sort().at(-1) || '未知'}`)}${standalone}${latest}${row.source_audit ? ` ${marketLink(row.source_audit.url,`原年报第 ${row.source_audit.page} 页`)}${Object.keys(row.source_audit.differences).length ? `；差异 ${Object.entries(row.source_audit.differences).map(([key,item])=>`${key} ${screenAmount(item.statement)} / ${screenAmount(item.annual)}`).join('、')}` : ''}` : ''}</p>`;
  }).join('');
  const reports = (data.reports || []).map(item => marketLink(item.url,`${esc(item.year)} 年报 · ${esc(item.date)}`)).join(' ');
  const events = data.events.map(item => `<p>${esc(item.date)} · ${esc(item.group)}　${esc(item.title)} ${marketLink(item.url,'原件')}</p>`).join('');
  const checks = [...data.checks].reverse().map(item => `<p><b>${esc(item.year)} · ${esc(item.title)}</b>　${esc(item.evidence)} ${esc(item.check)}</p>`).join('');
  const dividends = data.dividends.map(item => `<p>${esc(item.period)} · ${esc(item.plan)} · 除权除息 ${esc(item.date)}</p>`).join('');
  const coverage = data.event_coverage || {};
  const historyStatus = data.history_status === 'ready' ? '本机已有符合披露时点的逐次快照' : '本次开始积累披露时点快照';
  return `<p>${esc(capitalSummary(data.performance))}</p>${expectationReading(data.expectations)}
    <details><summary>十年三表与原件 · ${years.filter(item=>!item.reason && !item.source_only).length} 年三表可核对，${years.filter(item=>item.source_only).length} 年仅核年报</summary><p>东方财富 F10 合并三表；${esc(historyStatus)}。按来源所报更新日期和本机观察时间筛选早于所选公告的版本；晚到值只供查看。原件关键金额需同页复核；只有原件时展示单年金额，不与缺失的三表拼接成历史推论。</p>${statements}${versions}${reports}</details>
    <details><summary>历年财务异常组合 · ${data.checks.length} 项</summary><small>采用火眼筛查阈值，不是舞弊判定；无命中不代表安全。</small>${checks}</details>
    <details><summary>管理层与股东记录 · ${data.dividends.length} 条已实施分配，${data.events.length} 条公告线索</summary><p>东方财富分配表按报告期列示。巨潮按 ${esc(coverage.start || '未知')} 至 ${esc(coverage.end || '未知')} 检索；${esc(coverage.queries ?? '未知')} 次区间查询${coverage.complete ? '均已完整' : '仍有查询或单日公告超限缺口'}；每区间最多 120 条，最多列出 24 条命中标题。预案不等于已实施，不能凭标题判断管理层诚信。</p>${dividends}${events}</details><p>${esc(data.issues.join('；'))}</p>`;
}

function caseScenarios(context) {
  const {row,products,operations} = context;
  if (!row.industrial) return null;
  const source = operations?.sources.find(item => item.tables.volume?.some(entry => entry.bridge));
  if (!source) return null;
  for (const item of source.tables.volume.filter(entry => entry.bridge).sort((left,right) => right.revenue-left.revenue)) {
    const price = source.tables.sale.find(entry => entry.name === item.name);
    const product = products?.period === row.period && products.rows.find(entry => entry.name === item.name && !entry.offset);
    if (!price || item.sales <= 0 || !Number.isFinite(item.sales_change)) continue;
    const cost = Number.isFinite(product?.gross) && product.sales > 0 && Math.abs(product.sales/item.revenue-1) <= .005 ? product.sales-product.gross : null;
    const volumeMove = Math.min(30,Math.abs(item.sales_change));
    const priceMove = Math.min(30,Math.abs(price.change));
    const lines = [-1,0,1].map((sign,index) => {
      const volume = 1+sign*volumeMove/100, unitPrice = 1+sign*priceMove/100;
      const sales = item.revenue*volume*unitPrice;
      const gross = cost == null ? null : sales-cost*volume;
      return {label:['承压','持平','改善'][index],volume:item.sales*volume,price:price.current*unitPrice,sales,gross};
    });
    return {name:item.name,unit:item.unit,priceUnit:price.unit,lines,volumeMove,priceMove,url:source.url,page:item.page,pricePage:price.page};
  }
  return null;
}

function caseScenarioTable(model) {
  if (!model) return '';
  return `<details><summary>${esc(model.name)} · 量价三情景</summary><p>以本期累计为基准，取销量同比绝对值 ${screenPct(model.volumeMove)}、均价同比绝对值 ${screenPct(model.priceMove)} 作对称冲击（各上限 30%）。收入按披露值乘两项变化倍数，保留量价舍入差异。相同期间长度，不年化。</p>
    ${screenTable(['情景',`销量（${esc(model.unit)}）`,`均价（${esc(model.priceUnit)}）`,'产品收入','情景毛利'],model.lines.map(line=>[esc(line.label),line.volume.toFixed(2),line.price.toFixed(2),screenAmount(line.sales),screenAmount(line.gross)]))}
    <small>同期间、同名且收入偏差不超过 0.5% 才用 F10 成本，假定单位总成本不变；范围仍需人工核实。不是公司利润预测。</small>${operatingPage(model.url,model.page,'产销')}${operatingPage(model.url,model.pricePage,'价格')}</details>`;
}

function normalizedEarnings(context) {
  const {row,history} = context;
  const periods = history.slice(0,12);
  if (!row.industrial || periods.length !== 12 || periods.some(item => item.industry !== row.industry ||
    !Number.isFinite(item.quarter?.core) || !(item.quarter.revenue > 0) || item.date > history[0].date)) return null;
  const years = [0,4,8].map(start => {
    const quarters = periods.slice(start,start+4);
    const sum = key => quarters.reduce((total,item) => total + item.quarter[key],0);
    return {period:quarters[0].period,margin:sum('core')/sum('revenue'),core:sum('core')};
  });
  const margin = years.map(item => item.margin).sort((left,right) => left-right)[1];
  return {years,margin,core:row.ttm.revenue*margin};
}

function stableAssumptions(discount,terminal) {
  return Number.isFinite(discount) && Number.isFinite(terminal) && discount <= 80 && terminal >= 0 && terminal <= 5 && discount-terminal >= 2;
}

function operatingInputs() {
  const field = (name,label,value=0) => `<label>${label}<input name="${name}" type="number" step="any" value="${value}"></label>`;
  return `<details><summary>量价成本联动 · 从经营变化推到四季与估值</summary>
    <p>勾选后替代上方统一增速和利润率。对每个同季基数，按假设业务收入占比调整销量、均价与单位成本，其他业务不变。下方比例由你核实，不把产品累计金额当作季度数据。</p>
    <label><input type="checkbox" name="linked"> 使用经营联动情景</label><button type="button" class="btn" data-action="use-business-base">从已核平的全年分项代入占比与毛利率</button><p id="ms-linked-basis"></p>
    <div class="ms-cost">${field('share','受影响业务收入占比（%）','')}${field('gross','该业务基期毛利率（%）','')}${field('volume','销量变化（%）')}${field('price','售价变化（%）')}${field('cost','单位成本变化（%）')}${field('pass','毛利增量转为扣非的比例（%）','')}${field('working','新增营运资金 / 收入增量（%）')}${field('investment','四季额外购建付现（亿元）')}${field('pe','情景扣非倍数（可选）','')}${field('shares','假设加权股数（亿股，可选）','')}${field('nonrecurring','四季归母减扣非（亿元，可选）','')}</div>
    <small>按收入增量估算营运资金变化，假设其余非现金调整及少数股东损益不变。购建支出平均落在四季。不假设新增借款和分红，负现金余量不代表必然违约。与机构预测对照须为完整日历年且填写股数、非经常性差额。</small></details>`;
}

function adoptOperatingBase(context,panel) {
  const {products,row} = context;
  const product = mainBusiness(products);
  const info = panel.querySelector('#ms-linked-basis');
  if (!product || !row.period.endsWith('Q4') || products.period !== row.period || !products.complete ||
      !Number.isFinite(products.gap) || Math.abs(products.gap) >= 1 || !Number.isFinite(product.margin) ||
      !(product.share > 0 && product.share <= 100) || Math.abs(products.revenue-row.ttm.revenue) >= 1 || !Number.isFinite(products.revenue)) {
    info.textContent = '未取得同一完整年度、分项合计与近四季收入核平的主营数据。季度或口径不一致时请手填假设。';
    return;
  }
  panel.querySelector('[name=share]').value = product.share;
  panel.querySelector('[name=gross]').value = product.margin;
  panel.querySelector('[name=linked]').checked = true;
  context.adopted = {period:products.period,name:product.name,share:product.share,gross:product.margin};
  info.textContent = `${products.period} 最大分项「${product.name}」。将全年业务结构假设用于每一季，不表示实际季度构成。`;
  updateQuarterPlan();
}

function operatingPlan(row,basis,inputs) {
  const {share,gross,volume,price,cost,pass,working,investment,pe,shares,nonrecurring} = inputs;
  const within = (value,min,max) => Number.isFinite(value) && value >= min && value <= max;
  if (!row.industrial || !within(share,.01,100) || !within(gross,-100,100) || !within(pass,0,100) ||
      !within(working,0,100) || !within(investment,0,1e6) || ![volume,price,cost].every(value=>within(value,-99.99,300)) ||
      (Number.isFinite(pe) && !within(pe,.01,200)) || (Number.isFinite(shares) && !within(shares,.0001,1e6)) ||
      (Number.isFinite(nonrecurring) && !within(nonrecurring,-1e6,1e6))) return null;
  const growth = share*((1+volume/100)*(1+price/100)-1);
  const plan = quarterScenario(row,basis,growth,0);
  if (!plan || plan.targets.some((target,index)=>!Number.isFinite(target.core) || !Number.isFinite(basis[index].base.cash) || !(basis[index].base.capex >= 0 && Number.isFinite(basis[index].base.capex)))) return null;
  plan.targets.forEach((target,index) => {
    const base = basis[index].base;
    const salesDelta = target.revenue-base.revenue;
    const costsDelta = base.revenue*share/100*(1-gross/100)*((1+volume/100)*(1+cost/100)-1);
    target.grossChange = salesDelta-costsDelta;
    target.working = salesDelta*working/100;
    target.core = base.core+target.grossChange*pass/100;
    target.cash = base.cash+target.core-base.core-target.working;
    target.capex = base.capex+investment*1e8/4;
    target.free = target.cash-target.capex;
  });
  const totals = Object.fromEntries(['revenue','grossChange','core','working','cash','capex','free'].map(key=>[key,plan.targets.reduce((sum,item)=>sum+item[key],0)]));
  const baseTotal = key => basis.reduce((sum,item)=>sum+item.base[key],0);
  const earnings = totals.core-baseTotal('core');
  const fixed = investment*1e8;
  const cash = totals.free-baseTotal('cash')+baseTotal('capex');
  const balance = {cash,working:totals.working,fixed,earnings,residual:cash+totals.working+fixed-earnings};
  if (Math.abs(balance.residual) > 1 || !Object.values(balance).every(Number.isFinite)) return null;
  const first = plan.targets[0].period;
  const calendar = /^20\d\dQ1$/.test(first) && plan.targets.every((item,index)=>item.period === `${first.slice(0,4)}Q${index+1}`);
  const eps = calendar && shares > 0 && Number.isFinite(nonrecurring) ? (totals.core/1e8+nonrecurring)/shares : null;
  plan.linked = {inputs,totals,balance,eps,year:calendar ? Number(first.slice(0,4)) : null,value:pe > 0 && totals.core > 0 ? totals.core*pe : null};
  return plan;
}

function operatingReading(plan) {
  if (!plan?.linked) return '';
  const {inputs,totals,eps,year,value,balance,source} = plan.linked;
  const matrix = [-5,0,5].map(priceShift=>[screenPct(inputs.price+priceShift),...[-5,0,5].map(costShift=>{
    if (inputs.price+priceShift <= -100 || inputs.cost+costShift <= -100) return '—';
    const baseSales = totals.revenue/(1+plan.growth/100);
    const impact = baseSales*(inputs.share/100)*(1+inputs.volume/100)*(priceShift-costShift*(1-inputs.gross/100))/100;
    return screenAmount(totals.core+impact*inputs.pass/100);
  })]);
  return `<p>${source ? `${esc(source.period)} 全年「${esc(source.name)}」结构外推。` : '手填业务假设。'}业务占比 ${screenPct(inputs.share)}，基期毛利率 ${screenPct(inputs.gross)}，销量 ${screenPct(inputs.volume)}、售价 ${screenPct(inputs.price)}、单位成本 ${screenPct(inputs.cost)}。毛利传导 ${screenPct(inputs.pass)}，营运资金比例 ${screenPct(inputs.working)}，额外购建 ${screenAmount(inputs.investment*1e8)}。</p>
    ${screenTable(['目标季','毛利变化','营运资金增量','购建付现','购建后现金'],plan.targets.map(item=>[esc(item.period),...[item.grossChange,item.working,item.capex,item.free].map(screenAmount)]))}
    <p>毛利变化 ${screenAmount(totals.grossChange)} → 扣非 ${screenAmount(totals.core)} → 经营现金 ${screenAmount(totals.cash)} → 购建后现金 ${screenAmount(totals.free)}。${value ? `按 ${esc(inputs.pe)} 倍扣非测算股权价值 ${screenAmount(value)}。` : '未填倍数或扣非非正，不估值。'}${Number.isFinite(eps) ? `按 ${esc(inputs.shares)} 亿股、非经常性差额 ${screenAmount(inputs.nonrecurring*1e8)}，${esc(year)} 年归母 EPS ${eps.toFixed(3)} 元。` : ''}</p>
    ${balance ? `<details><summary>增量三表勾稽 · 残差 ${screenAmount(balance.residual)}</summary><p>相对同季不变基准，货币资金变化 ${screenAmount(balance.cash)} + 非现金营运资金变化 ${screenAmount(balance.working)} + 新增固定投入 ${screenAmount(balance.fixed)} = 留存收益变化 ${screenAmount(balance.earnings)}。假设利润增量全部留存、负债和折旧不变，仅核对情景增量，不是完整资产负债表。</p></details>` : ''}
    <details><summary>九格压力测试 · 四季扣非</summary>${screenTable(['售价变化 / 单位成本变化',...[-5,0,5].map(shift=>screenPct(inputs.cost+shift))],matrix)}<small>在输入值上下各变动 5 个百分点；其余条件不变。</small></details>`;
}

function operatingExpectations(context) {
  const scenario = context.plan?.linked;
  if (!scenario) return '';
  const {totals,value,eps,year,inputs} = scenario;
  const estimate = context['long-review']?.expectations?.estimates.find(item=>item.year === year);
  const parts = [`四季情景扣非 ${screenAmount(totals.core)}，购建后现金 ${screenAmount(totals.free)}。`];
  if (value) parts.push(`按 ${inputs.pe} 倍扣非测算股权价值 ${screenAmount(value)}。`);
  if (Number.isFinite(eps) && estimate) parts.push(`${year} 年情景 EPS ${eps.toFixed(3)} 元，最新机构快照 ${estimate.eps.toFixed(3)} 元，相差 ${(eps-estimate.eps).toFixed(3)} 元。不是历史一致预期。`);
  const required = context.plan.valuation?.required;
  if (Number.isFinite(required)) {
    const gap = required-totals.core;
    parts.push(`与倒推首年扣非门槛相比${gap>0 ? '还差' : '多出'} ${screenAmount(Math.abs(gap))}。`);
    if (inputs.pass > 0) {
      const base = totals.revenue/(1+context.plan.growth/100)*inputs.share/100*(1+inputs.volume/100);
      const threshold = inputs.price+gap/(base*inputs.pass/100)*100;
      if (Number.isFinite(threshold) && threshold > -100 && threshold <= 300) parts.push(`销量与成本假设不变时，该业务售价相对基期需变化 ${screenPct(threshold)} 才能达到门槛。`);
    }
  }
  return parts.join('');
}

function valuationGrid(values,bank) {
  const shifts = [-1,0,1];
  const rows = shifts.map(rate=>[screenPct(values.discount+rate),...shifts.map(growth=>{
    const sample = valuationCases({...values,discount:values.discount+rate,terminal:values.terminal+growth});
    const model = sample.find(item=>item.name === (bank ? '稳定增长 PB–ROE' : '股权现金流折现'));
    return model ? screenAmount(model.value*1e8) + (model.fragile ? ' *' : '') : '—';
  })]);
  return `<details><summary>折现率与永续增长敏感性</summary>${screenTable(['折现率 / 永续增速',...shifts.map(shift=>screenPct(values.terminal+shift))],rows)}<small>各上下 1 个百分点。* 终值占比过高；— 不满足试算条件。</small></details>`;
}

function valuationCases({cash,growth,discount,terminal,roe,book,market,multiple,normal}) {
  const valid = value => Number.isFinite(value) && value > 0;
  if (!stableAssumptions(discount,terminal)) return [];
  const rate = discount / 100, stable = terminal / 100;
  const cases = [];
  const add = (name,value,detail,fragile=false) => {
    if (valid(value)) cases.push({name,value,detail,fragile,gap:!fragile && valid(market) ? (1-market/value)*100 : null});
  };
  if (valid(cash) && Number.isFinite(growth) && growth > -100 && growth <= 100) {
    let flow = cash, present = 0;
    for (let year = 1; year <= 5; year++) {
      flow *= 1 + growth/100;
      present += flow / (1 + rate)**year;
    }
    const tail = flow*(1+stable)/(rate-stable)/(1+rate)**5;
    const weight = tail/(present+tail);
    add('股权现金流折现',present+tail,`终值占 ${screenPct(weight*100)}。${weight >= .85 ? '达到 85% 警戒线，不展示安全边际。' : '对折现率与永续增速敏感。'}`,weight >= .85);
  }
  if (valid(normal) && valid(multiple) && multiple <= 1000) add('历史中枢利润 × 倍数',normal*multiple,`按假设 ${multiple} 倍扣非市盈率，不直接外推当前利润。`);
  if (valid(roe) && roe <= 100 && roe > terminal && valid(book)) {
    const pb = (roe-terminal)/(discount-terminal);
    add('稳定增长 PB–ROE',book*pb,`隐含市净率 ${pb.toFixed(2)} 倍，假定 ROE 稳定、留存足以支持增长。`);
  }
  return cases;
}

function valuationPanel(context) {
  const {row} = context;
  const bank = /银行/.test(row.industry);
  if (!row.industrial && !bank) return '';
  const normal = normalizedEarnings(context);
  const input = (label,key,initial='') => `<label>${label}<input type="number" step="any" name="${key}" value="${initial}"></label>`;
  const fields = bank ? input('归属普通股净资产（亿元）','book') + input('可持续普通股 ROE（%）','roe') :
    input('基准股权自由现金流（亿元）','cash') + input('前五年增速（%）','growth',0) + (normal?.core > 0 ? input('中枢利润倍数','multiple') : '');
  const basis = bank ? '从年报核对普通股净资产，排除优先股和永续债；历史 ROE 不是可持续 ROE。' :
    `股权现金流需自行核实净借款、维持性支出和少数股东影响。${Number.isFinite(row.ttm.cash) && Number.isFinite(row.ttm.capex) && row.ttm.capex >= 0 ? `近四季经营现金减购建付现 ${screenAmount(row.ttm.cash-row.ttm.capex)}，仅供对照，不自动代入。` : ''}`;
  const evidence = normal ? `<p>三个不重叠年度截至 ${normal.years.map(item => `${esc(item.period)}（${screenPct(item.margin*100)}）`).join('、')}，扣非净利率中位数 ${screenPct(normal.margin*100)} × 近四季收入 = ${screenAmount(normal.core)}。三年不一定覆盖完整周期。${normal.core <= 0 ? '中枢非正，不用倍数估值。' : ''}</p>` : !bank ? '<p>缺连续十二季同业口径，不给历史中枢估值。</p>' : '';
  return `<details><summary>${bank ? '银行估值 · PB–ROE' : '估值交叉核对 · 股权现金流与中枢利润'}</summary><p>${esc(basis)}</p>${evidence}
    <div class="ms-cost" id="ms-valuation">${fields}${input('股权折现率（%）','discount',10)}${input('永续增速（%）','terminal',2)}${input('比较市值（亿元，可选）','marketValue')}</div>
    <div role="status">填入经核实的基数。</div><small>火眼试算限制：永续增速 0–5%，折现率至少高 2 个百分点；终值占比达 85% 时隐藏安全边际。安全边际 = 1 − 比较市值 / 情景估值。均为假设，不是目标价。</small></details>`;
}

function updateValuation(panel, context) {
  const values = Object.fromEntries([...panel.querySelectorAll('input')].map(input => [input.name,input.valueAsNumber]));
  const normal = normalizedEarnings(context);
  const cases = valuationCases({...values,market:values.marketValue,normal:normal?.core/1e8});
  context.crossValue = cases.length ? {values,cases} : null;
  panel.nextElementSibling.innerHTML = cases.length ? screenTable(['方法','假设价值','安全边际'],cases.map(item => [item.name,screenAmount(item.value*1e8),screenPct(item.gap)])) + cases.map(item => `<p>${esc(item.detail)}</p>`).join('') : '暂停估值：核对正数基数、永续增速（0–5%）和折现率（至少高 2 个百分点，不超过 80%）；ROE 需高于永续增速。';
  if (cases.some(item=>item.name !== '历史中枢利润 × 倍数')) panel.nextElementSibling.innerHTML += valuationGrid(values,/银行/.test(context.row.industry));
  refreshResearchNote(context);
}
