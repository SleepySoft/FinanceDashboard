/* AI Capex Lab frontend.
   Charts follow the FT graphics style: few colors, honest axes, no 3D junk. */

const FT = {
  blue: '#0F5499', blueDeep: '#0A3A6B', teal: '#0F8299',
  red: '#990F3D', green: '#0E8A5F', ochre: '#C77B12',
  ink: '#26221D', inkSoft: '#5C564F', inkFaint: '#8A8378', line: '#E4DCCB',
};
const wallShades = ['#BFD3E6', '#9BBAD9', '#6E9CC9', '#4A7FB8', '#2F639E', '#174F8C', '#0F3C6E', '#0A2C50', '#071F3A', '#051526', '#03101F', '#020A14', '#010508'];

const SLIDERS = [
  { key: 'rev_growth',       label: 'AI收入年增速 (2027+)', min: -0.20, max: 1.50, step: 0.05, fmt: v => pct(v) },
  { key: 'rev2026_narrow',   label: '2026 模型厂收入 ($B)',  min: 40,    max: 250,  step: 5,    fmt: v => `$${v}` },
  { key: 'ai_share',         label: '资本开支中AI占比',      min: 0.30,  max: 0.95, step: 0.01, fmt: pct },
  { key: 'dep_life',         label: '折旧年限（直线）',      min: 3,     max: 10,   step: 1,    fmt: v => `${v}年` },
  { key: 'capex_growth_2027',label: '2027 资本开支增速',     min: -0.50, max: 0.60, step: 0.01, fmt: pct },
  { key: 'capex_peak_year',  label: '开支峰值年份',          min: 2026,  max: 2031, step: 1,   fmt: v => `${v}` },
  { key: 'capex_decay',      label: '峰值后年变化',          min: -0.40, max: 0.10, step: 0.01, fmt: pct },
  { key: 'cloud_ai_2026',    label: '云厂AI归因收入 2026 ($B)', min: 0,   max: 250,  step: 5,    fmt: v => `$${v}` },
];
const CHECKS = [
  { key: 'include_oracle',   label: '纳入Oracle' },
  { key: 'include_cloud_ai', label: '计入云AI收入（宽口径）' },
];
const PARAM_KEYS = [...SLIDERS.map(s => s.key), ...CHECKS.map(c => c.key)];

const state = {
  rev_growth: 0.60, rev2026_narrow: 120, ai_share: 0.65, dep_life: 6,
  capex_growth_2027: 0.20, capex_peak_year: 2028, capex_decay: -0.08,
  cloud_ai_2026: 80, include_oracle: false, include_cloud_ai: false,
};

const $ = s => document.querySelector(s);
const pct = v => `${(v * 100).toFixed(0)}%`;
const bn = v => v == null ? '—' : `${Math.round(v).toLocaleString('en-US')}`;
let debounce = null;

function buildControls() {
  const box = $('#sliders');
  box.innerHTML = '';
  for (const s of SLIDERS) {
    const row = document.createElement('div');
    row.className = 'slider-row';
    row.innerHTML = `
      <div class="slider-head"><span>${s.label}</span><span class="slider-val" id="val-${s.key}">${s.fmt(state[s.key])}</span></div>
      <input type="range" min="${s.min}" max="${s.max}" step="${s.step}" value="${state[s.key]}" data-key="${s.key}">`;
    box.appendChild(row);
  }
  for (const c of CHECKS) {
    const row = document.createElement('div');
    row.className = 'slider-row';
    row.innerHTML = `<label class="slider-check"><input type="checkbox" data-key="${c.key}" ${state[c.key] ? 'checked' : ''}> ${c.label}</label>`;
    box.appendChild(row);
  }
  box.addEventListener('input', e => {
    const k = e.target.dataset.key;
    if (!k) return;
    state[k] = e.target.type === 'checkbox' ? e.target.checked : parseFloat(e.target.value);
    const def = SLIDERS.find(s => s.key === k);
    if (def) $(`#val-${k}`).textContent = def.fmt(state[k]);
    scheduleFetch();
  });
  document.querySelectorAll('.preset-btn').forEach(btn => {
    btn.addEventListener('click', () => applyPreset(btn.dataset.preset));
  });
}

async function applyPreset(name) {
  const presets = await (await fetch('./api/presets')).json();
  const p = presets[name];
  if (!p) return;
  for (const k of PARAM_KEYS) if (k in p) state[k] = p[k];
  document.querySelectorAll('.preset-btn').forEach(b => b.classList.toggle('active', b.dataset.preset === name));
  // re-render control values
  for (const s of SLIDERS) {
    const input = document.querySelector(`input[data-key="${s.key}"]`);
    if (input) { input.value = state[s.key]; $(`#val-${s.key}`).textContent = s.fmt(state[s.key]); }
  }
  for (const c of CHECKS) {
    const input = document.querySelector(`input[data-key="${c.key}"]`);
    if (input) input.checked = state[c.key];
  }
  scheduleFetch();
}

function scheduleFetch() {
  clearTimeout(debounce);
  debounce = setTimeout(refresh, 150);
}

async function refresh() {
  const q = new URLSearchParams();
  for (const k of PARAM_KEYS) q.set(k, state[k]);
  const res = await (await fetch(`./api/simulate?${q}`)).json();
  renderScoreboard(res);
  renderGap(res.rows);
  renderWall(res.rows, state.dep_life);
  renderPL(res.rows);
}

function axisBase(x) {
  return {
    type: 'category', data: x,
    axisLine: { lineStyle: { color: FT.inkFaint } },
    axisLabel: { color: FT.inkSoft },
    axisTick: { show: false },
  };
}
function valueAxis(name) {
  return {
    type: 'value', name, nameTextStyle: { color: FT.inkFaint },
    axisLabel: { color: FT.inkSoft },
    splitLine: { lineStyle: { color: FT.line, type: 'dashed' } },
  };
}
const splitHistProj = (years, vals) => {
  const hist = [], proj = [];
  years.forEach((y, i) => {
    const isProj = y > 2026;
    hist.push(isProj ? null : vals[i]);
    proj.push(isProj ? vals[i] : null);
  });
  // bridge point so the dashed line connects
  const idx2026 = years.indexOf(2026);
  if (idx2026 >= 0 && idx2026 + 1 < years.length) {
    proj[idx2026] = vals[idx2026];
  }
  return [hist, proj];
};

const charts = {};
function chart(id) {
  if (!charts[id]) charts[id] = echarts.init($(id), null, { renderer: 'canvas' });
  return charts[id];
}
window.addEventListener('resize', () => Object.values(charts).forEach(c => c.resize()));

/* ── 1. The Gap ─────────────────────────────────────────────── */
function renderGap(rows) {
  const years = rows.map(r => r.year);
  const cx = rows.map(r => r.cum_capex_ai);
  const rev = rows.map(r => r.cum_ai_revenue);
  const [cxH, cxP] = splitHistProj(years, cx);
  const [revH, revP] = splitHistProj(years, rev);

  // gap band, two stacks: red where capex leads, green where revenue leads
  const baseRed = cx.map((v, i) => v > rev[i] ? rev[i] : 0);
  const deltaRed = cx.map((v, i) => v > rev[i] ? v - rev[i] : 0);
  const baseGreen = cx.map((v, i) => rev[i] >= v ? v : 0);
  const deltaGreen = cx.map((v, i) => rev[i] >= v ? rev[i] - v : 0);

  const cross = rows.find(r => r.year >= 2024 && r.cum_ai_revenue >= r.cum_capex_ai);

  chart('#chart-gap').setOption({
    animation: false,
    grid: { left: 70, right: 30, top: 40, bottom: 40 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#fff', borderColor: FT.line,
      textStyle: { color: FT.ink, fontSize: 12 },
      valueFormatter: v => v == null ? '—' : `${bn(v)} B`,
    },
    xAxis: axisBase(years),
    yAxis: valueAxis('累计 $B'),
    series: [
      { name: '_bR', type: 'line', stack: 'gapR', data: baseRed,
        lineStyle: { opacity: 0 }, symbol: 'none', silent: true,
        areaStyle: { opacity: 0 }, tooltip: { show: false } },
      { name: '_dR', type: 'line', stack: 'gapR', data: deltaRed,
        lineStyle: { opacity: 0 }, symbol: 'none', silent: true,
        areaStyle: { color: FT.red, opacity: 0.10 }, tooltip: { show: false } },
      { name: '_bG', type: 'line', stack: 'gapG', data: baseGreen,
        lineStyle: { opacity: 0 }, symbol: 'none', silent: true,
        areaStyle: { opacity: 0 }, tooltip: { show: false } },
      { name: '_dG', type: 'line', stack: 'gapG', data: deltaGreen,
        lineStyle: { opacity: 0 }, symbol: 'none', silent: true,
        areaStyle: { color: FT.green, opacity: 0.12 }, tooltip: { show: false } },
      { name: '累计AI资本开支', type: 'line', data: cxH, color: FT.blue,
        lineStyle: { width: 3 }, symbol: 'none',
        areaStyle: { color: FT.blue, opacity: 0.06 } },
      { name: '累计AI资本开支(投影)', type: 'line', data: cxP, color: FT.blue,
        lineStyle: { width: 3, type: 'dashed' }, symbol: 'none' },
      { name: '累计AI收入', type: 'line', data: revH, color: FT.green,
        lineStyle: { width: 3 }, symbol: 'none',
        markPoint: cross ? {
          symbol: 'pin', symbolSize: 52, color: FT.green,
          label: { formatter: '交点\n{c}', fontSize: 11, color: '#fff' },
          data: [{ coord: [cross.year, cross.cum_ai_revenue], value: cross.year }],
        } : undefined,
      },
      { name: '累计AI收入(投影)', type: 'line', data: revP, color: FT.green,
        lineStyle: { width: 3, type: 'dashed' }, symbol: 'none' },
    ],
    legend: {
      bottom: 0, textStyle: { color: FT.inkSoft, fontSize: 12 },
      data: ['累计AI资本开支', '累计AI收入'],
    },
    graphic: cross ? [] : [{
      type: 'text', right: 60, top: 60,
      style: {
        text: '2035年内未闭合', fill: FT.red, fontSize: 15,
        fontWeight: 'bold', fontFamily: 'Georgia, serif',
      },
    }],
  }, true);
}

/* ── 2. Depreciation wall ───────────────────────────────────── */
function renderWall(rows, life) {
  const years = rows.map(r => r.year);
  const vintages = rows.filter(r => r.capex_ai > 0).map(r => r.year);
  const series = vintages.map((v, idx) => {
    const data = years.map(y => (y >= v && y < v + life) ? rows.find(r => r.year === v).capex_ai / life : 0);
    return {
      name: `${v}`, type: 'line', stack: 'wall', data,
      symbol: 'none', lineStyle: { width: 0 },
      areaStyle: { color: wallShades[idx % wallShades.length], opacity: 0.9 },
    };
  });
  chart('#chart-wall').setOption({
    animation: false,
    grid: { left: 60, right: 20, top: 20, bottom: 40 },
    tooltip: {
      trigger: 'axis', backgroundColor: '#fff', borderColor: FT.line,
      textStyle: { color: FT.ink, fontSize: 12 },
      valueFormatter: v => `${bn(v)} B`,
    },
    xAxis: axisBase(years),
    yAxis: valueAxis('年折旧 $B'),
    series,
  }, true);
}

/* ── 3. Ground truth (static) ───────────────────────────────── */
async function renderTruth() {
  const ds = await (await fetch('./api/dataset')).json();
  const years = ds.capex_annual.years.map(String);
  const barSeries = [];
  for (const [name, c] of Object.entries(ds.capex_annual.companies)) {
    if (c.optional) continue;
    barSeries.push({
      name, type: 'bar', stack: 'cx', data: c.values,
      itemStyle: { color: { Amazon: FT.blue, Microsoft: FT.teal, Alphabet: FT.ochre, Meta: FT.red }[name] || FT.inkSoft },
      emphasis: { focus: 'series' },
    });
  }
  const nvda = [47.4, 115.2, 193.5, 356];  // FY24/25/26 → CY23/24/25; last = FY27Q2×4 年化
  chart('#chart-truth').setOption({
    animation: false,
    grid: { left: 60, right: 70, top: 30, bottom: 40 },
    tooltip: {
      trigger: 'axis', backgroundColor: '#fff', borderColor: FT.line,
      textStyle: { color: FT.ink, fontSize: 12 },
      valueFormatter: v => `${bn(v)} B`,
    },
    xAxis: axisBase([...years.slice(0, 3).map(String), '2026E']),
    yAxis: [valueAxis('资本开支 $B'), { ...valueAxis('NVDA $B'), splitLine: { show: false } }],
    series: [
      ...barSeries,
      { name: 'NVIDIA数据中心', type: 'line', yAxisIndex: 1, data: nvda,
        color: FT.ink, lineStyle: { width: 3 }, symbolSize: 7,
        label: { show: true, position: 'top', color: FT.inkSoft, fontSize: 10,
          formatter: p => p.dataIndex === 3 ? '年化' : '' } },
    ],
    legend: { bottom: 0, textStyle: { color: FT.inkSoft, fontSize: 12 } },
  }, true);
}

/* ── 4. Annual P&L duel ─────────────────────────────────────── */
function renderPL(rows) {
  const years = rows.map(r => r.year);
  chart('#chart-pl').setOption({
    animation: false,
    grid: { left: 60, right: 20, top: 30, bottom: 40 },
    tooltip: {
      trigger: 'axis', backgroundColor: '#fff', borderColor: FT.line,
      textStyle: { color: FT.ink, fontSize: 12 },
      valueFormatter: v => `${bn(v)} B`,
    },
    xAxis: axisBase(years),
    yAxis: valueAxis('年度 $B'),
    series: [
      { name: 'AI收入', type: 'bar', data: rows.map(r => r.ai_revenue),
        itemStyle: { color: FT.green }, barMaxWidth: 22 },
      { name: 'AI基础设施折旧', type: 'bar', data: rows.map(r => -r.depreciation),
        itemStyle: { color: FT.red }, barMaxWidth: 22 },
      { name: '年度差值', type: 'line', data: rows.map(r => r.ai_pl_proxy),
        color: FT.ink, lineStyle: { width: 2 }, symbol: 'none',
        markLine: { silent: true, symbol: 'none', label: { show: false },
          lineStyle: { color: FT.inkFaint }, data: [{ yAxis: 0 }] } },
    ],
    legend: { bottom: 0, textStyle: { color: FT.inkSoft, fontSize: 12 } },
  }, true);
}

/* ── scoreboard ──────────────────────────────────────────────── */
function renderScoreboard(res) {
  $('#sb-cross').textContent = res.cross_year ?? '永不*';
  $('#sb-cumcx').textContent = `$${bn(res.summary.cum_capex_ai_2035)}B`;
  $('#sb-cumrev').textContent = `$${bn(res.summary.cum_ai_revenue_2035)}B`;
  $('#sb-dep').textContent = `$${bn(res.summary.dep_peak[0])}B @${res.summary.dep_peak[1]}`;
  $('#sb-pl').textContent = res.summary.first_ai_pl_positive ?? '—';
}

buildControls();
renderTruth();
refresh();
