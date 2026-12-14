const statisticsMetrics = ["营收同比", "经营现金流率", "毛利率"];
const statisticsColors = ["#93bb9f", "#ffc16d", "#ff714f", "#e3d4ba", "#b69aea"];
const statisticsCamera = { yaw: 0.32, tilt: 0.42, zoom: 1 };

const statisticsMean = values => values.reduce((sum, value) => sum + value, 0) / values.length;
const statisticsDistance = (left, right) => Math.hypot(...left.map((value, column) => value - right[column]));
const statisticsPercent = value => `${value.toFixed(1)}%`;

function statisticsAnnualCohorts(reports, preferences = []) {
  const years = new Map();
  const directories = new Map();
  const preferred = new Set(preferences);
  for (const report of reports) {
    if (report.interim || report.synthetic || !report.id) continue;
    const { name, code, year } = reportTitle(report);
    if (!/^20\d{2}$/.test(year) || !code) continue;
    const facts = factMap(report);
    const sourced = fact => fact?.period === `${year}年度` && fact.evidence_id && Number.isInteger(fact.page) && fact.page > 0;
    const amount = (fact, side = "current") => sourced(fact) && String(fact[side] ?? "").trim() !== "" ? factValue(fact, side) : null;
    const revenue = amount(facts.revenue), baseline = amount(facts.revenue, "previous");
    const cash = amount(facts.cashflow), cost = amount(facts.cost);
    const indicator = report.diagnosis?.indicators?.find(item => item.id === "gross_margin");
    const values = [
      revenue > 0 && baseline > 0 && !facts.revenue.disclosed_not_applicable ? (revenue / baseline - 1) * 100 : null,
      revenue > 0 && cash !== null ? cash / revenue * 100 : null,
      revenue > 0 && cost !== null && revenue === amount(facts.statement_revenue) && String(indicator?.current ?? "").trim() !== "" ? Number(indicator.current) : null,
    ];
    if (!years.has(year)) years.set(year, []);
    const missing = statisticsMetrics.filter((metric, index) => !Number.isFinite(values[index]));
    const source = (fact, label) => ({ label, evidence: fact.evidence_id, page: fact.page });
    const item = { id: report.id, code, name, year, sourceType: report.source_type, values, missing };
    if (!missing.length) item.sources = [[source(facts.revenue, "营收本期与基期")],
      [source(facts.cashflow, "经营现金流净额"), source(facts.revenue, "营业收入")],
      [source(facts.cost, "合并利润表营业成本"), source(facts.revenue, "营业收入")]];
    const key = `${year}:${code}`;
    const chosen = directories.get(key);
    if (!chosen || preferred.has(item.id) && !preferred.has(chosen.id) ||
        preferred.has(item.id) === preferred.has(chosen.id) && item.missing.length < chosen.missing.length) directories.set(key, item);
  }

  for (const item of directories.values()) years.get(item.year).push(item);
  return [...years.entries()].sort(([left], [right]) => right.localeCompare(left)).map(([year, reports]) => {
    const points = reports.filter(report => !report.missing.length);
    const medians = statisticsMetrics.map((_, axis) => {
      const ordered = points.map(point => point.values[axis]).sort((left, right) => left - right);
      const middle = Math.floor(ordered.length / 2);
      return !ordered.length ? null : ordered.length % 2 ? ordered[middle] : (ordered[middle - 1] + ordered[middle]) / 2;
    });
    return { year, points, medians, omitted: reports.filter(report => report.missing.length).map(({ name, missing }) => ({ name, missing })) };
  });
}

function statisticsFocusedReports(search) {
  return [...new Set((new URLSearchParams(search).get("focus") || "").split(",").filter(Boolean))].slice(0, 4);
}

function statisticsAnnualSelection(cohorts, search) {
  const focus = statisticsFocusedReports(search);
  const focused = cohorts.find(cohort => cohort.points.some(point => focus.includes(point.id)));
  const cohort = cohorts.find(item => item.year === new URLSearchParams(search).get("year")) || focused || cohorts.find(item => item.points.length) || cohorts[0];
  return { cohort };
}

function statisticsParsePly(source) {
  const parts = source.trim().split(/\r?\nend_header\r?\n/);
  const header = parts[0].split(/\r?\n/).filter(line => !line.startsWith("comment "));
  const count = Number(/^element vertex (\d+)$/.exec(header[2])?.[1]);
  const validHeader = header[0] === "ply" && header[1] === "format ascii 1.0" &&
    header.slice(3).join(";") === "property float x;property float y;property float z";
  if (parts.length !== 2 || !validHeader || !count || count > 2000) throw new Error("不支持的 PLY 格式");
  const points = parts[1].trim().split(/\r?\n/).map(line => line.trim().split(/\s+/).map(Number));
  if (points.length !== count || points.some(point => point.length !== 3 || point.some(value => !Number.isFinite(value)))) {
    throw new Error("PLY 顶点不完整");
  }
  return points;
}

function statisticsProjector(width, height, camera) {
  const sine = Math.sin(camera.yaw), cosine = Math.cos(camera.yaw);
  const tiltSine = Math.sin(camera.tilt), tiltCosine = Math.cos(camera.tilt);
  const scale = Math.min(width * 0.241, height * 0.305) * camera.zoom;
  return ([x, y, z]) => {
    const across = x * cosine + z * sine;
    const side = z * cosine - x * sine;
    const depth = side * tiltCosine + y * tiltSine;
    const perspective = 4.9 / (4.9 - depth);
    return {
      x: width * 0.5 + across * scale * perspective,
      y: height * 0.38 + (side * tiltSine - y * tiltCosine) * scale * perspective,
      depth, perspective,
    };
  };
}

function statisticsFit(values, count) {
  const means = values[0].map((_, column) => statisticsMean(values.map(row => row[column])));
  const scales = means.map((mean, column) => Math.sqrt(statisticsMean(values.map(row => (row[column] - mean) ** 2))) || 1);
  const points = values.map(row => row.map((value, column) => (value - means[column]) / scales[column]));
  const seeds = [points[0]];
  while (seeds.length < count) {
    const distances = points.map(point => Math.min(...seeds.map(seed => statisticsDistance(point, seed))));
    seeds.push(points[distances.indexOf(Math.max(...distances))]);
  }
  let centers = seeds;
  let assignments = [];
  for (let iteration = 0; iteration < 100; iteration += 1) {
    const next = points.map(point => {
      const distances = centers.map(center => statisticsDistance(point, center));
      return distances.indexOf(Math.min(...distances));
    });
    if (next.every((cluster, index) => cluster === assignments[index])) break;
    assignments = next;
    centers = centers.map((center, cluster) => {
      const members = points.filter((_, index) => assignments[index] === cluster);
      return members.length ? center.map((_, column) => statisticsMean(members.map(row => row[column]))) : center;
    });
  }

  const groups = centers.map((center, cluster) => ({
    cluster,
    center: center.map((value, column) => value * scales[column] + means[column]),
    members: points.flatMap((_, index) => assignments[index] === cluster ? [index] : []),
  })).filter(group => group.members.length).sort((left, right) => left.center[0] - right.center[0]);
  const scores = points.map((point, index) => {
    const own = groups.find(group => group.cluster === assignments[index]);
    const otherMembers = own.members.filter(member => member !== index);
    if (!otherMembers.length || groups.length < 2) return 0;
    const within = statisticsMean(otherMembers.map(member => statisticsDistance(point, points[member])));
    const nearest = Math.min(...groups.filter(group => group !== own).map(group =>
      statisticsMean(group.members.map(member => statisticsDistance(point, points[member])))));
    return Math.max(within, nearest) ? (nearest - within) / Math.max(within, nearest) : 0;
  });
  return { groups, scores, average: statisticsMean(scores), assignments: assignments.map(cluster => groups.findIndex(group => group.cluster === cluster)) };
}

function statisticsDemoView() {
  return `<div class="statistics-demo">
    <header class="cloud-heading">
      <div><p class="cloud-kicker"><i></i> 火眼研究台 <span>/ 01</span></p><h1>同行点云<span>。</span></h1><p class="cloud-lede">在三维空间里，看见经营表现相近的公司。</p></div>
      <div class="cloud-format"><span>SIMULATED DATA</span><strong>PLY <i>/</i> 03D</strong><small>模拟财务数据 · 不读取报告库</small><a class="cloud-link" href="/statistics">返回年报坐标 →</a></div>
    </header>
    <section class="cloud-stage" aria-label="可交互的三维聚类与密度投影">
      <div class="cloud-toolbar">
        <div class="cloud-options" role="group" aria-label="聚类数量"><span>分群 K</span>${[2, 3, 4, 5].map(count => `<button type="button" data-stat-count="${count}" aria-pressed="${count === 3}" disabled>${count}</button>`).join("")}</div>
        <div class="cloud-options cloud-tools"><button type="button" data-cloud-heat aria-pressed="true" disabled><i></i>密度投影</button><button type="button" data-cloud-reset disabled>复位</button></div>
      </div>
      <div class="cloud-window">
        <div class="cloud-stamp">FIG. 01 <b> / </b> K-MEANS</div>
        <div class="cloud-canvas-help" id="cloud-help">拖拽旋转 · 滚轮缩放 · 点击取样</div>
        <canvas tabindex="0" aria-label="三维点云" aria-describedby="cloud-help">三维点云需要浏览器支持 Canvas。</canvas>
        <p data-cloud-message role="status">正在读取 PLY 点云…</p>
        <div class="cloud-axis-key"><span><b>X</b> 营收同比</span><span><b>Y</b> 经营现金流率</span><span><b>Z</b> 毛利率</span></div>
        <div class="cloud-density-key"><i></i> 地面密度 · 低 → 高</div>
      </div>
      <div class="cloud-strip">
        <div class="cloud-summary" aria-live="polite"><span><b data-cloud-total>—</b> 个样本</span><span><b data-stat-mean>—</b> 平均轮廓系数</span></div>
        <p data-stat-detail aria-live="polite">点击一个粒子查看三项指标。</p>
      </div>
    </section>
    <div class="cloud-legend" data-stat-legend aria-label="簇筛选"></div>
  </div>`;
}

function statisticsAnnualView(cohorts, cohort, focus) {
  const chosen = new Set(cohort?.points.filter(point => focus.includes(point.id)).map(point => point.id));
  const years = cohorts.map(item => `<option value="${esc(item.year)}"${item === cohort ? " selected" : ""}>${esc(item.year)} 年报（${item.points.length} 家）</option>`).join("");
  const yearSelect = years ? `<label class="cloud-year">财年<select data-cloud-year aria-label="选择同一财年的年报">${years}</select></label>` : "";
  const missing = cohort?.omitted.length ? `<details class="cloud-method"><summary>${cohort.omitted.length} 家因为缺项或口径未核实，未绘入</summary><ul>${cohort.omitted.map(item => `<li>${esc(item.name)}：${item.missing.map(esc).join("、")}</li>`).join("")}</ul></details>` : "";
  const focusNote = focus.length && chosen.size !== focus.length ? `<p class="cloud-focus-note">${focus.length - chosen.size} 份指定年报未在本图显示：财年不同、指标缺失，或其公司已有一份年报入图。可切换财年查看。</p>` : "";
  const pointPicker = cohort?.points.map((point, index) => `<option value="${index}">${esc(point.name)} · ${esc(point.code)}${chosen.has(point.id) ? " · 已标记" : ""}</option>`).join("");
  return `<div class="statistics-demo statistics-annual">
    <header class="cloud-heading"><div><p class="cloud-kicker"><i></i> 火眼 <span>/ 年报对照</span></p><h1>年报经营坐标<span>。</span></h1><p class="cloud-lede">把增长、现金和毛利放在一起看。这家公司和同期样本相比，差在哪一项？</p></div>
      <div class="cloud-format"><span>来源</span><strong>我的年报资料库</strong><small>仅同一财年 · 不代表行业基准</small></div></header>
    ${cohort?.points.length ? `<section class="cloud-stage" aria-label="可交互的年报经营坐标">
      <div class="cloud-toolbar"><div class="cloud-options">${yearSelect}<label class="cloud-year">定位公司<select data-cloud-company aria-label="定位公司"><option value="">请选择公司</option>${pointPicker}</select></label></div>
        <div class="cloud-options cloud-tools">${cohort.points.length >= 5 ? '<button type="button" data-cloud-heat aria-pressed="false"><i></i>密度投影</button>' : ""}<button type="button" data-cloud-reset>复位</button></div></div>
      <div class="cloud-window"><div class="cloud-stamp">${esc(cohort.year)} <b> / </b> 同期样本</div><div class="cloud-canvas-help" id="cloud-help">拖拽旋转 · 滚轮缩放 · 点击取样</div>
        <canvas tabindex="0" aria-label="年报三维散点图，也可用上方公司下拉框定位" aria-describedby="cloud-help">年报数据仍可从下方读取。</canvas><p data-cloud-message role="status" hidden>当前浏览器无法显示三维图，请用下拉框查看数据。</p>
        <div class="cloud-axis-key"><span><b>X</b> 营收同比</span><span><b>Y</b> 经营现金流率</span><span><b>Z</b> 毛利率</span></div><div class="cloud-density-key" hidden><i></i> 地面密度 · 低 → 高</div></div>
      <div class="cloud-strip"><div class="cloud-summary"><span><b data-cloud-total>${cohort.points.length}</b> 家 · 各公司一份年报</span>${chosen.size ? '<span class="cloud-focus-label">◈ 入口标记的年报</span>' : ""}</div><p>坐标按本年样本范围缩放，不表示排名。</p></div>
    </section><section class="cloud-readout" data-cloud-readout aria-label="公司指标与原文"></section>` :
    `<section class="cloud-stage cloud-empty"><h2>这个财年还没有可绘制的年报</h2><p>仅纳入能核实公司、财年和三项原文指标的年报。缺失值不补零，也不以模拟数据替代。</p><div class="cloud-options">${yearSelect}<button type="button" data-view="library" data-library="saved">打开已入库报告 →</button></div></section>`}
    ${focusNote}${missing}<details class="cloud-method"><summary>怎么看这张图</summary><p>每个点是一家公司的同期年报，不是对公司好坏的评价。三个维度靠近只说明这里选的三个指标接近，业务和会计口径可能不同；中位数只来自当前图中样本。密度投影只显示营收同比、经营现金流率平面上的样本集中度，不表示风险。小样本不画密度；真实年报不自动做聚类。</p></details>
    <a class="cloud-link" href="/statistics?mode=demo">查看 PLY 模拟演示 →</a>
  </div>`;
}

function statisticsAnnualReadout(point, cohort) {
  if (!point) return `<div class="cloud-readout-empty"><h2>先选一家做对照</h2><p>点选散点或使用「定位公司」，可查看三个指标、与样本中位数的差值和对应的年报原文。</p></div>`;
  const formulas = ["（本年营收 ÷ 上年营收 − 1）× 100%", "经营现金流净额 ÷ 营业收入 × 100%", "（营业收入 − 营业成本）÷ 营业收入 × 100%"];
  const zero = 0.05;
  const [growth, cash, margin] = point.values.map((value, axis) => value - cohort.medians[axis]);
  const hint = cohort.points.length < 2 ? "目前仅有这家公司，可查看原文，暂不做同期差异判断。" :
    growth >= zero && cash <= -zero ? "营收增速高于样本中位数，但经营现金流率较低。先回查现金流及管理层对回款、备货的解释，不凭位置判断原因。" :
    margin >= zero && cash <= -zero ? "毛利率较高，但经营现金流率低于样本中位数。可从现金流量表和经营诊断的「应收与回款」着手核查。" :
    "高低反映的是当前样本中的相对位置。先看差得最多的指标，再回原文核对口径，不把三项指标合成排名。";
  const identifier = esc(point.id);
  return `<header><div><p class="cloud-kicker">样本读数 <span>/ ${esc(point.year)}</span></p><h2>${esc(point.name)} <small>${esc(point.code)}</small></h2></div><a class="cloud-link" data-action="open-report" data-id="${identifier}" href="/reports/${encodeURIComponent(point.id)}">打开这份年报 →</a></header>
    <div class="cloud-measures">${statisticsMetrics.map((label, axis) => {
      const median = cohort.medians[axis], value = point.values[axis], delta = value - median;
      const distance = cohort.points.length < 2 ? "仅一份样本，不比较" :
        `中位数 ${statisticsPercent(median)} · ${Math.abs(delta) < zero ? "基本持平" : `${delta > 0 ? "高" : "低"} ${Math.abs(delta).toFixed(1)} 个百分点`}`;
      const sources = point.sources[axis].map(source => `<button type="button" data-action="paired-evidence" data-report="${identifier}" data-id="${esc(source.evidence)}">${esc(source.label)} · 第 ${esc(source.page)} ${point.sourceType === "txt" ? "段" : "页"}</button>`).join("");
      return `<article><h3>${label}</h3><strong>${statisticsPercent(value)}</strong><p>${distance}</p><small>${formulas[axis]}</small><div class="cloud-sources">${sources}</div></article>`;
    }).join("")}</div><p class="cloud-reading-hint"><b>下一步怎么看</b> ${hint}</p>`;
}

function statisticsCloudGeometry(points) {
  const limits = points[0].map((_, column) => {
    const values = points.map(point => point[column]);
    const low = Math.min(...values), high = Math.max(...values);
    return { low, high, span: high - low };
  });
  const normalize = (value, axis) => limits[axis].span ? (value - limits[axis].low) / limits[axis].span : 0.5;
  const position = point => [normalize(point[0], 0) * 2.45 - 1.225, normalize(point[2], 2) * 1.66 - 0.76, 1 - normalize(point[1], 1) * 2];
  const world = points.map(position);
  const side = 16, floor = -0.97;
  const cells = Array.from({ length: side * side }, (_, index) => {
    const x = -1.4 + (index % side) * 2.8 / side;
    const z = -1.12 + Math.floor(index / side) * 2.24 / side;
    const width = 2.8 / side, depth = 2.24 / side;
    const density = world.reduce((sum, point) => {
      const distance = (point[0] - x - width / 2) ** 2 + (point[2] - z - depth / 2) ** 2;
      return sum + Math.exp(-distance / 0.027);
    }, 0);
    return { density, corners: [[x, floor, z], [x + width, floor, z], [x + width, floor, z + depth], [x, floor, z + depth]] };
  });
  const peak = Math.max(...cells.map(cell => cell.density));
  return { world, position, floor, limits, cells: cells.map(cell => ({ ...cell, strength: cell.density / peak })) };
}

function bindStatisticsDemo(root, annual = null) {
  const canvas = root.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const get = selector => root.querySelector(selector);
  const legend = get("[data-stat-legend]");
  const detail = get("[data-stat-detail]");
  const heatButton = get("[data-cloud-heat]");
  const densityKey = get(".cloud-density-key");
  const defaultHelp = "点击粒子查看三项指标；也可用方向键旋转。";
  const camera = { ...statisticsCamera };
  const company = get("[data-cloud-company]");
  const marked = new Set(annual?.focus || []);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let points, geometry, result, width, height, projected = [], showHeat = !annual;
  let groupFilter = null, selected = null, lens = null, drag = null, frame = 0;
  const fits = new Map();

  function line(start, end, color, weight = 1) {
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(end.x, end.y);
    ctx.stroke();
  }

  function ring(x, y, radius, color, weight = 1) {
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.stroke();
  }

  function dot(x, y, radius, color, alpha) {
    ctx.fillStyle = color;
    ctx.globalAlpha = alpha;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
  }

  function paintFloor(project) {
    const floor = geometry.floor;
    if (showHeat) {
      for (const cell of geometry.cells) {
        if (cell.strength < 0.06) continue;
        const vertices = cell.corners.map(project);
        const level = cell.strength;
        const alpha = 0.11 + 0.64 * level;
        ctx.fillStyle = `rgba(${Math.round(130 + 123 * level)},${Math.round(45 + 116 * level)},${Math.round(28 + 39 * level)},${alpha})`;
        ctx.beginPath();
        vertices.forEach((vertex, index) => index ? ctx.lineTo(vertex.x, vertex.y) : ctx.moveTo(vertex.x, vertex.y));
        ctx.closePath();
        ctx.fill();
      }
    }
    for (let index = 0; index <= 16; index += 1) {
      const across = -1.4 + index * 2.8 / 16;
      const depth = -1.12 + index * 2.24 / 16;
      const color = index === 0 || index === 16 ? "#a5836266" : "#92785b35";
      line(project([across, floor, -1.12]), project([across, floor, 1.12]), color);
      line(project([-1.4, floor, depth]), project([1.4, floor, depth]), color);
    }
    const origin = project([-1.4, floor, 1.12]);
    const axes = [
      { label: "X", point: [1.48, floor, 1.12], color: "#bd8c67" },
      { label: "Y", point: [-1.4, floor, -1.2], color: "#a9af86" },
      { label: "Z", point: [-1.4, 0.95, 1.12], color: "#c2a991" },
    ];
    for (const axis of axes) {
      const target = project(axis.point);
      line(origin, target, axis.color + "72");
      dot(target.x, target.y, 2, axis.color, 1);
      ctx.font = '600 12px "Consolas", monospace';
      ctx.fillStyle = axis.color;
      ctx.fillText(axis.label, target.x + 5, target.y - 5);
    }
    if (annual) {
      const axes = [
        { column: 0, start: [-1.225, floor, 1.15], end: [1.225, floor, 1.15], shift: [0, 16] },
        { column: 1, start: [-1.45, floor, 1], end: [-1.45, floor, -1], shift: [-4, 14] },
        { column: 2, start: [-1.43, -0.76, 1.12], end: [-1.43, 0.90, 1.12], shift: [-7, -4] },
      ];
      ctx.font = '11px "Consolas", monospace';
      ctx.fillStyle = "#b8a088";
      for (const axis of axes) {
        const range = geometry.limits[axis.column];
        const anchors = width < 500 ? [0, 1] : [0, 0.5, 1];
        for (const fraction of range.span ? anchors : [0.5]) {
          const at = project(axis.start.map((start, coord) => start + fraction * (axis.end[coord] - start)));
          const value = `${(range.low + fraction * range.span).toFixed(1)}%`;
          ctx.textAlign = axis.column === 0 ? "center" : "right";
          ctx.fillText(value, at.x + axis.shift[0], at.y + axis.shift[1]);
        }
      }
      ctx.textAlign = "start";
    }
  }

  function paint() {
    frame = 0;
    if (!root.isConnected || !ctx || !geometry || !result || !width) return;
    ctx.clearRect(0, 0, width, height);
    const project = statisticsProjector(width, height, camera);
    const pointSize = width < 540 ? 1.32 : 1.65;
    paintFloor(project);
    const visibleGroups = result.groups.map((group, index) => ({ ...project(geometry.position(group.center)), index }));
    for (const center of visibleGroups) {
      if (groupFilter !== null && groupFilter !== center.index) continue;
      const bloomSize = Math.min(width, height) * 0.19 * center.perspective;
      const bloom = ctx.createRadialGradient(center.x, center.y, 0, center.x, center.y, bloomSize);
      bloom.addColorStop(0, statisticsColors[center.index] + "24");
      bloom.addColorStop(1, statisticsColors[center.index] + "00");
      ctx.fillStyle = bloom;
      ctx.fillRect(center.x - bloomSize, center.y - bloomSize, bloomSize * 2, bloomSize * 2);
    }
    projected = geometry.world.map((point, index) => ({ ...project(point), index, cluster: result.assignments[index] }))
      .sort((left, right) => left.depth - right.depth);

    for (const point of projected) {
      const active = groupFilter === null || groupFilter === point.cluster;
      const focused = active && lens && Math.hypot(point.x - lens.x, point.y - lens.y) < lens.radius;
      const pinned = annual && marked.has(annual.cohort.points[point.index].id);
      const color = annual ? pinned ? "#ff9165" : "#ded0aa" : statisticsColors[point.cluster];
      const radius = (annual ? pointSize * 2.35 : pointSize) * point.perspective * (focused ? 1.42 : 1);
      if (active) dot(point.x, point.y, radius * 2.55, color, focused ? 0.28 : 0.105);
      dot(point.x, point.y, radius, color, active ? Math.min(1, 0.85 + point.depth * 0.17 + (focused ? 0.25 : 0)) : 0.10);
      if (pinned) ring(point.x, point.y, radius + 3, color);
    }

    if (lens && !drag && !reduce) {
      ring(lens.x, lens.y, lens.radius, "#e8c99b52");
      ctx.setLineDash([2, 6]);
      ring(lens.x, lens.y, lens.radius + 5, "#e4764561");
      ctx.setLineDash([]);
    }
    for (const center of visibleGroups) {
      if (groupFilter !== null && groupFilter !== center.index) continue;
      const color = statisticsColors[center.index];
      ring(center.x, center.y, 7, color + "b0");
      line({ x: center.x - 3, y: center.y }, { x: center.x + 3, y: center.y }, color);
      line({ x: center.x, y: center.y - 3 }, { x: center.x, y: center.y + 3 }, color);
      const tagX = center.x + 19;
      const tagY = center.y - 23;
      line({ x: center.x + 6, y: center.y - 6 }, { x: tagX - 2, y: tagY + 4 }, color + "77");
      ctx.fillStyle = "#191311";
      ctx.fillRect(tagX, tagY - 9, 24, 17);
      ctx.fillStyle = color;
      ctx.font = '600 12px "Consolas", monospace';
      ctx.fillText(`C${center.index + 1}`, tagX + 4, tagY + 3);
    }
    if (selected !== null) {
      const point = projected.find(vertex => vertex.index === selected);
      const foot = project([geometry.world[selected][0], geometry.floor, geometry.world[selected][2]]);
      ctx.setLineDash([3, 5]);
      line(point, foot, "#f5d2a293");
      ctx.setLineDash([]);
      ring(point.x, point.y, 9, "#ffe2b8", 1.3);
      dot(point.x, point.y, 3, "#ffe4be", 1);
      if (annual) {
        const name = annual.cohort.points[selected].name;
        ctx.font = '600 13px "Microsoft YaHei UI", sans-serif';
        const labelWidth = ctx.measureText(name).width + 14;
        const left = clamp(point.x + 13, 5, Math.max(5, width - labelWidth - 5));
        const top = clamp(point.y - 23, 27, height - 24);
        ctx.fillStyle = "#1a130f";
        ctx.fillRect(left, top, labelWidth, 22);
        ctx.fillStyle = "#ffe4be";
        ctx.fillText(name, left + 7, top + 15);
      }
    }
  }

  function render() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  function resize() {
    if (!root.isConnected) return;
    const bounds = canvas.getBoundingClientRect();
    width = bounds.width;
    height = bounds.height;
    const ratio = Math.min(2, devicePixelRatio || 1);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    render();
  }

  function select(index) {
    selected = index;
    if (annual) {
      company.value = index === null ? "" : index;
      get("[data-cloud-readout]").innerHTML = statisticsAnnualReadout(annual.cohort.points[index], annual.cohort);
      render();
      return;
    }
    detail.textContent = index === null ? defaultHelp :
      `样本 ${String(index + 1).padStart(3, "0")} · C${result.assignments[index] + 1} ｜ ${points[index].map((value, axis) => `${statisticsMetrics[axis]} ${statisticsPercent(value)}`).join(" · ")}`;
    render();
  }

  function filter(index) {
    groupFilter = groupFilter === index ? null : index;
    legend.querySelectorAll("[data-stat-group]").forEach(button => button.setAttribute("aria-pressed", groupFilter === Number(button.dataset.statGroup)));
    select(null);
    if (groupFilter !== null) {
      const group = result.groups[groupFilter];
      detail.textContent = `C${groupFilter + 1} · ${group.members.length} 个样本 ｜ 均值：${group.center.map((value, axis) => `${statisticsMetrics[axis]} ${statisticsPercent(value)}`).join(" · ")}`;
    }
  }

  function update(count) {
    if (!fits.has(count)) fits.set(count, statisticsFit(points, count));
    result = fits.get(count);
    groupFilter = null;
    root.querySelectorAll("[data-stat-count]").forEach(button => button.setAttribute("aria-pressed", Number(button.dataset.statCount) === count));
    get("[data-stat-mean]").textContent = result.average.toFixed(2);
    legend.innerHTML = result.groups.map((group, index) => `<button type="button" data-stat-group="${index}" aria-pressed="false" style="--series:${statisticsColors[index]}"><i></i><strong>C${index + 1}</strong><span>${group.members.length} 个样本</span></button>`).join("");
    select(null);
  }

  const coords = event => {
    const bounds = canvas.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  };
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const reset = () => { Object.assign(camera, statisticsCamera); lens = null; render(); };
  canvas.addEventListener("pointerdown", event => {
    if (!result || !event.isPrimary || event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { ...coords(event), yaw: camera.yaw, tilt: camera.tilt, moved: false };
    lens = null;
    render();
  });
  canvas.addEventListener("pointermove", event => {
    if (!result || !event.isPrimary) return;
    const point = coords(event);
    if (drag) {
      const dx = point.x - drag.x, dy = point.y - drag.y;
      if (Math.hypot(dx, dy) > 4) drag.moved = true;
      if (drag.moved) {
        camera.yaw = drag.yaw + dx * 0.008;
        camera.tilt = clamp(drag.tilt - dy * 0.006, 0.08, 1.16);
      }
    } else if (!reduce && event.pointerType === "mouse") lens = { ...point, radius: Math.min(width * 0.13, 76) };
    render();
  });
  canvas.addEventListener("pointerup", event => {
    if (!drag || !event.isPrimary) return;
    if (!drag.moved) {
      const point = coords(event);
      const nearest = projected.filter(vertex => groupFilter === null || vertex.cluster === groupFilter)
        .reduce((best, vertex) => {
          const distance = Math.hypot(point.x - vertex.x, point.y - vertex.y);
          return distance <= best.distance ? { index: vertex.index, distance } : best;
        }, { index: null, distance: 15 });
      select(nearest.index);
    }
    drag = null;
    render();
  });
  canvas.addEventListener("pointercancel", () => { drag = null; render(); });
  canvas.addEventListener("pointerleave", () => { lens = null; render(); });
  canvas.addEventListener("wheel", event => {
    if (!result || event.ctrlKey || event.metaKey) return;
    const zoom = clamp(camera.zoom * Math.exp(-event.deltaY * 0.001), 0.62, 1.62);
    if (camera.zoom === zoom) return;
    event.preventDefault();
    camera.zoom = zoom;
    render();
  }, { passive: false });
  canvas.addEventListener("keydown", event => {
    if (!result) return;
    const keys = {
      ArrowLeft: () => { camera.yaw -= 0.12; }, ArrowRight: () => { camera.yaw += 0.12; },
      ArrowUp: () => { camera.tilt = clamp(camera.tilt + 0.09, 0.08, 1.16); },
      ArrowDown: () => { camera.tilt = clamp(camera.tilt - 0.09, 0.08, 1.16); },
      "+": () => { camera.zoom = clamp(camera.zoom * 1.12, 0.62, 1.62); },
      "-": () => { camera.zoom = clamp(camera.zoom / 1.12, 0.62, 1.62); },
      Escape: () => select(null), Home: reset,
    };
    if (!Object.hasOwn(keys, event.key)) return;
    event.preventDefault();
    keys[event.key]();
    render();
  });
  root.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || !result) return;
    if (button.matches("[data-stat-count]")) update(Number(button.dataset.statCount));
    if (button.matches("[data-stat-group]")) filter(Number(button.dataset.statGroup));
    if (button.matches("[data-cloud-reset]")) reset();
    if (button === heatButton) {
      showHeat = !showHeat;
      heatButton.setAttribute("aria-pressed", showHeat);
      densityKey.hidden = !showHeat;
      render();
    }
  });

  const message = get("[data-cloud-message]");
  const observer = new ResizeObserver(resize);
  if (annual) {
    company.addEventListener("change", () => select(company.value === "" ? null : Number(company.value)));
    const target = annual.cohort.points.findIndex(point => marked.has(point.id));
    select(target < 0 ? null : target);
    if (!ctx) message.hidden = false;
    else {
      points = annual.cohort.points.map(point => point.values);
      geometry = statisticsCloudGeometry(points);
      result = { groups: [], assignments: points.map(() => 0) };
      observer.observe(canvas);
      resize();
    }
    return () => { observer.disconnect(); cancelAnimationFrame(frame); };
  }
  fetch("/static/statistics-cloud.ply").then(response => {
    if (!response.ok) throw new Error("PLY 资源不可用");
    return response.text();
  }).then(source => {
    if (!root.isConnected) return;
    if (!ctx) throw new Error("浏览器不支持 Canvas");
    points = statisticsParsePly(source);
    geometry = statisticsCloudGeometry(points);
    get("[data-cloud-total]").textContent = points.length;
    root.querySelectorAll("button[disabled]").forEach(button => { button.disabled = false; });
    message.hidden = true;
    update(3);
    observer.observe(canvas);
    resize();
  }).catch(() => { message.textContent = "点云暂时无法加载，请刷新重试。"; });
  return () => { observer.disconnect(); cancelAnimationFrame(frame); };
}
