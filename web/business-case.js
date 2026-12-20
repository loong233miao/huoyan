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

function capitalSummary(performance) {
  if (!performance?.first) return '缺连续两年同主体三表，不判断长期投入回报。';
  const text = [`${performance.first}–${performance.last}，连续 ${performance.count} 年。`];
  if (Number.isFinite(performance.free)) text.push(`经营现金合计 ${screenAmount(performance.cash)}，合并净利润 ${screenAmount(performance.net)}。扣购建支出后 ${performance.positive} 年为正，合计 ${screenAmount(performance.free)}，去掉最好一年余 ${screenAmount(performance.excluding_best)}。`);
  if (Number.isFinite(performance.incremental)) text.push(`未分配利润与盈余公积合计增加 ${screenAmount(performance.retained)}，每增加 1 元对应末年相较首年扣非变动 ${performance.incremental.toFixed(3)} 元。并购、追溯调整或增发都可能影响结果，不是年化收益率。`);
  return text.join('');
}

function longReading(data) {
  const years = [...data.rows].reverse();
  const column = (key,label) => [label,...years.map(row => screenAmount(row[key]))];
  const statements = years.length ? screenTable(['项目',...years.map(row => esc(row.year))],Object.entries({revenue:'营业总收入',cost:'营业成本',profit:'归母',core:'扣非归母',net:'合并净利润',cash:'经营现金',capex:'购建付现',depreciation:'折旧',acquisition:'取得子公司等净付现',borrow:'借款流入',repayment:'偿债付现',funds:'货币资金',short:'短借',long:'长借',interest:'财务费用中利息收入',receivables:'应收账款',collected:'销售收现',inventory:'存货',payable:'应付账款',cip:'在建工程',fixed:'固定资产',research:'研发费用',development:'开发支出',credit:'信用减值损益',impairment:'资产减值损益',goodwill:'商誉',retained:'未分配利润',reserve:'盈余公积',parent:'归母权益',assets:'总资产',debt:'总负债',equity:'权益'}).map(([key,label]) => column(key,label))) : '';
  const versions = years.map(row => `<p>${esc(row.year)}：${esc(row.reason || `最晚更新 ${Object.values(row.updates).sort().at(-1)}${row.revised ? '，晚于所选披露日' : ''}`)}</p>`).join('');
  const reports = (data.reports || []).map(item => marketLink(item.url,`${esc(item.year)} 年报 · ${esc(item.date)}`)).join(' ');
  const events = data.events.map(item => `<p>${esc(item.date)} · ${esc(item.group)}　${esc(item.title)} ${marketLink(item.url,'原件')}</p>`).join('');
  const checks = [...data.checks].reverse().map(item => `<p><b>${esc(item.year)} · ${esc(item.title)}</b>　${esc(item.evidence)} ${esc(item.check)}</p>`).join('');
  const dividends = data.dividends.map(item => `<p>${esc(item.period)} · ${esc(item.plan)} · 除权除息 ${esc(item.date)}</p>`).join('');
  return `<p>${esc(capitalSummary(data.performance))}</p>${expectationReading(data.expectations)}
    <details><summary>十年三表与原件 · ${years.filter(item=>!item.reason).length} 年可核对</summary><p>东方财富 F10 合并三表，按当前版本回看，年度公告不晚于 ${esc(data.cutoff)}。数据源可能追溯调整；缺数不补零。原件另列，不代表每项已与 PDF 逐字校验。</p>${statements}${versions}${reports}</details>
    <details><summary>历年财务异常组合 · ${data.checks.length} 项</summary><small>采用火眼筛查阈值，不是舞弊判定；无命中不代表安全。</small>${checks}</details>
    <details><summary>管理层与股东记录 · ${data.dividends.length} 条已实施分配，${data.events.length} 条公告线索</summary><p>东方财富分配表按报告期列示；巨潮公告只检索最近最多 120 条，列出至多 24 条命中标题。预案不等于已实施，不能凭标题判断管理层诚信。</p>${dividends}${events}</details><p>${esc(data.issues.join('；'))}</p>`;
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
  refreshResearchNote(context);
}
