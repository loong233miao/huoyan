const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const ctx = vm.createContext({
  state: {report: {}},
  esc: value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'),
  icon: () => '', pretty: String, locationLabel: () => '页',
  researchOpinion: () => '<article id="report-opinion">火眼观点</article>',
  reviewPanel: () => '<section class="review-desk">自动核查</section>'
});
vm.runInContext(fs.readFileSync('web/diagnosis.js', 'utf8'), ctx);
assert.match(vm.runInContext('diagnosisPanel()', ctx), /自动分析/);
ctx.state.report.diagnosis = {
  version: 'v1', summary: '<script>bad</script>', notice: '边界', method: '规则', limitations: ['两期'],
  attention_count: 1, decided_count: 1, extracted_count: 1, fact_count: 1,
  facts: [{id:'revenue',label:'收入',current:'10',previous:'8',unit:'元',period:'2025',page:1,evidence_id:'p1',quote:'<img>',reason:''}],
  indicators: [{id:'m',label:'比率',current:null,previous:null,change_pp:null,formula:'a/b'}],
  cards: [{id:'growth',title:'增长',status:'attention',conclusion:'<script>',fact_ids:['revenue'],formulas:['a/b'],alternatives:['假设'],checks:['反证'],lead_terms:['毛利率'],missing:[]}],
  leads: [{id:'l1',terms:['毛利率'],quote:'<img>',page:1,evidence_id:'p1'}]
};
const panel = vm.runInContext('diagnosisPanel()', ctx);
assert.match(panel, /mt-grid[\s\S]*report-opinion[\s\S]*diagnosis-method/);
assert.doesNotMatch(panel, /诊断卡|diagnosis-card|六个问题|经营变化|review-desk|diagnosis-leads/);
assert.match(panel, /未识别/);
ctx.state.report.review = {topics: []};
assert.equal(vm.runInContext('diagnosisPanel()', ctx), panel);
assert.equal(vm.runInContext('diagnosisDetail("unknown")', ctx), '');
const html = vm.runInContext('diagnosisDetail("growth")', ctx);
assert.ok(!html.includes('<script>'));
assert.ok(html.includes('&lt;script>'));
assert.match(html, /常见成因/, 'without an analysis, triggered cards show collapsed typical causes');
assert.ok(!html.includes('反证') && !html.includes('怎么验证'), 'no verification homework for the reader');
assert.match(html, /相关原文线索/);
assert.match(html, /data-action="evidence"/);
assert.match(html, /class="diagnosis-fact-values"/, 'facts have labeled period/value tiles');
assert.ok(!html.includes('diagnosis-raw'), 'lossy PDF rows are removed, not merely collapsed');
assert.match(html, /整理后的数据，不是 PDF 原表/, 'do not misrepresent reconstructed data as the original');
ctx.state.report.diagnosis.cards[0].status = 'observed';
ctx.state.report.diagnosis.cards[0].alternatives = ['毛利承压或低毛利业务占比增加。'];
const observed = vm.runInContext('diagnosisDetail("growth")', ctx);
assert.ok(!observed.includes('diagnosis-followup'), 'untriggered cards show no adverse hypotheses');
assert.ok(!observed.includes('<h4>可能解释'), 'do not show adverse hypotheses as explanations for an untriggered signal');
ctx.state.report.diagnosis.facts[0].current = '0';
ctx.state.report.diagnosis.facts[0].previous = null;
const zero = vm.runInContext('diagnosisDetail("growth")', ctx);
assert.match(zero, /未提取/);
assert.match(zero, /<strong>0<\/strong>/, 'actual zero stays zero');
const ar = {id:'receivables', label:'应收账款账面价值', current:'2538533232.43', previous:'715139103.21',
  unit:'元', period:'2024年度', previous_period:'2023年度', table:'合并资产负债表', baseline:'期初余额',
  page:80, evidence_id:'p80', quote:'应收账款 2,538,533,232.43 715,139,103.21'};
ctx.ar = ar;
ctx.state.report.source_type = 'pdf';
const readable = vm.runInContext('diagnosisFact(ar)', ctx);
assert.ok(!readable.includes(ar.quote), 'unlabeled raw row never enters the rendered card');
assert.ok(!readable.includes('2,538,533,232.43'), 'do not repeat long full-precision amounts');
assert.match(readable, /客户尚未支付/);
assert.match(readable, /坏账准备/);
assert.match(readable, /本期比上期增加/);
assert.match(readable, /18\.23/);
assert.match(readable, /不等于逾期/);
assert.match(readable, /查看 PDF 原页/);
assert.ok(!readable.includes('期初余额'), 'internal baseline jargon is not dumped to the reader');
ctx.ar.previous = null;
assert.ok(!vm.runInContext('diagnosisFact(ar)', ctx).includes('本期比上期增加'), 'missing baseline does not create a change');

// Ratio tiles read as sentences: plain names, "每 100 元" meaning, direction in words, no "pp" jargon.
ctx.m = {id: 'cash_conversion', label: '经营现金流 / 合并净利润', current: '22.59', previous: '181.01', change_pp: '-158.42', formula: 'a/b'};
let tile = vm.runInContext('metricTile(m)', ctx);
assert.match(tile, /利润变现金/);
assert.match(tile, /每 100 元净利润带来 22\.59 元经营现金/);
assert.match(tile, /比上期少 158\.42 元/);
assert.match(tile, /class="mt-bar"/);
assert.ok(!/\dpp/.test(tile), 'no percentage-point jargon');
assert.match(tile, /经营现金流 \/ 合并净利润/, 'the exact formula stays available');
ctx.m = {id: 'gross_margin', label: '毛利率', current: '44.72', previous: '30.99', change_pp: '13.73', formula: 'a/b'};
tile = vm.runInContext('metricTile(m)', ctx);
assert.match(tile, /每 100 元收入留下 44\.72 元毛利/);
assert.match(tile, /比上期多 13\.73 元/);
assert.match(tile, /mt-up good/, 'a higher margin is favourable');
ctx.m = {id: 'inventory_share', label: '期末存货 / 全年收入', current: '47.79', previous: '31.10', change_pp: '16.69', formula: 'a/b'};
assert.match(vm.runInContext('metricTile(m)', ctx), /mt-up bad/, 'more inventory per unit of revenue is unfavourable');
ctx.m = {id: 'expense_ratio', label: '期间费用率', current: null, previous: '4.5', change_pp: null, formula: 'a/b'};
tile = vm.runInContext('metricTile(m)', ctx);
assert.match(tile, /未识别/);
assert.ok(!tile.includes('mt-bar'), 'missing values draw no bar and no zero');
ctx.m = {id: 'unknown', label: '其他比率', current: '5', previous: '4', change_pp: '1', formula: 'a/b'};
assert.match(vm.runInContext('metricTile(m)', ctx), /其他比率/, 'unknown ratios fall back to the original label');
console.log('Diagnosis UI rendering: PASS');
