const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync('web/statistics-demo.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync('web/insights.js', 'utf8'), ctx);
const read = expression => vm.runInContext(expression, ctx);

test('separated observations join the nearest cluster in standardized space', () => {
  const result = read('statisticsFit([[0, 1], [2, 1], [10, 1], [12, 1]], 2)');
  assert.deepEqual(Array.from(result.assignments), [0, 0, 1, 1]);
  assert.ok(Math.abs(result.scores[0] - 9 / 11) < 1e-10);
  assert.ok(Math.abs(result.scores[1] - 7 / 9) < 1e-10);
});

test('demo partitions all companies and reports finite silhouettes for every cluster count', () => {
  ctx.ply = fs.readFileSync('web/statistics-cloud.ply', 'utf8');
  const total = read('statisticsParsePly(ply).length');
  assert.ok(total >= 400);
  for (const count of [2, 3, 4, 5]) {
    const result = read(`statisticsFit(statisticsParsePly(ply), ${count})`);
    assert.equal(new Set(result.assignments).size, count);
    assert.equal(result.assignments.length, total);
    assert.ok(result.scores.every(score => Number.isFinite(score) && score >= -1 && score <= 1));
  }
});

test('PLY preserves the third coordinate and rejects an incomplete vertex list', () => {
  ctx.ply = 'ply\nformat ascii 1.0\nelement vertex 2\nproperty float x\nproperty float y\nproperty float z\nend_header\n-5 12 31\n-5 12 43\n';
  const points = read('statisticsParsePly(ply)');
  assert.deepEqual(JSON.parse(JSON.stringify(points)), [[-5, 12, 31], [-5, 12, 43]]);
  assert.throws(() => read('statisticsParsePly(ply.replace("vertex 2", "vertex 3"))'), /PLY/);
});

test('orbit uses depth rather than flattening both points to the same coordinates', () => {
  const result = read(`(() => {
    const project = statisticsProjector(1000, 600, { yaw: -0.45, tilt: 0.36, zoom: 1 });
    return [project([0, 0.8, -0.8]), project([0, 0.8, 0.8])];
  })()`);
  assert.notEqual(result[0].x, result[1].x);
  assert.notEqual(result[0].depth, result[1].depth);
});

test('annual cloud uses sourced comparable figures, one observation per company and year', () => {
  const makeReport = (id, code, year = '2025') => {
    const fact = (key, current, previous, unit, page) => ({ id: key, current, previous, unit, page, period: `${year}年度`, evidence_id: `page-${page}` });
    return { id, source_type: 'pdf', profile: { code: { value: code }, short_name: { value: `企业${code}` }, year: { value: year } }, diagnosis: {
      facts: [fact('revenue', '120', '100', '万元', 3), fact('cashflow', '120000', '80000', '元', 4), fact('statement_revenue', '120', '100', '万元', 9), fact('cost', '84', '72', '万元', 9)],
      indicators: [{ id: 'gross_margin', current: '30.00', fact_ids: ['cost', 'revenue'] }],
    } };
  };
  const earlier = makeReport('duplicate', '000001');
  const missing = makeReport('missing', '000002');
  missing.diagnosis.facts[1].current = null;
  const incompatible = makeReport('wrong-year', '000003');
  incompatible.diagnosis.facts[1].period = '2024年度';
  const sample = makeReport('target', '000001');
  const zero = makeReport('zero', '000004');
  zero.diagnosis.facts[1].current = '0';
  ctx.reports = [earlier, missing, incompatible, sample, zero,
    { ...makeReport('quarter', '000006'), interim: { quarter: 1 } }, { ...makeReport('demo', '000007'), synthetic: true },
    makeReport('last-year', '000004', '2024')];
  const cohort = read('statisticsAnnualCohorts(reports, ["target"])');
  const panel = JSON.parse(JSON.stringify(cohort[0]));
  assert.equal(panel.year, '2025');
  assert.deepEqual(panel.points.map(point => point.id), ['target', 'zero']);
  assert.deepEqual(panel.points[0].values.map(value => Number(value.toFixed(2))), [20, 10, 30]);
  assert.equal(panel.points[1].values[1], 0);
  assert.deepEqual(panel.medians.map(value => Number(value.toFixed(2))), [20, 5, 30]);
  assert.deepEqual(panel.points[0].sources.map(axis => axis.map(source => source.evidence)), [['page-3'], ['page-4', 'page-3'], ['page-9', 'page-3']]);
  assert.deepEqual(panel.omitted, [{ name: '企业000002', missing: ['经营现金流率'] }, { name: '企业000003', missing: ['经营现金流率'] }]);
  assert.equal(cohort[1].year, '2024');
});
