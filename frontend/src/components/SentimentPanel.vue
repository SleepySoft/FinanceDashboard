<template>
  <div class="sentiment-panel" :class="{ collapsed: collapsed }">
    <div class="panel-head" @click="toggleCollapsed">
      <button class="panel-toggle" :aria-expanded="!collapsed">{{ collapsed ? '▸' : '▾' }} 市场情绪</button>
      <span class="latest-tag" v-if="latest">
        {{ latest.date }} · 涨停 {{ latest.zt ?? '–' }} · 跌停 {{ latest.dt ?? '–' }}
        · 最高 {{ latest.max_streak ?? '–' }} 连板
        <template v-if="latest.prev_zt_perf != null">
          · 昨涨停今均 {{ fmtSigned(latest.prev_zt_perf) }}%
        </template>
        <template v-if="latest.lhb_net != null">
          · 龙虎榜 {{ fmtSigned(latest.lhb_net) }}亿
        </template>
      </span>
      <span class="spacer"></span>
      <button v-if="canWrite" class="scan-btn" :disabled="scanning" @click.stop="runScan">
        {{ scanning ? '采集中…' : '采集' }}
      </button>
      <span v-if="!collapsed" class="win-btns" @click.stop>
        <button v-for="w in windows" :key="w.n" :class="{ on: win === w.n }" @click="win = w.n">
          {{ w.label }}
        </button>
      </span>
    </div>

    <div class="panel-body" v-if="!collapsed">
      <div class="legend" @click.stop>
        <label v-for="s in visibleSeries" :key="s.key" :style="{ '--c': s.color }">
          <input type="checkbox" v-model="enabled" :value="s.key" />
          <span class="dot"></span>{{ s.label }}
        </label>
        <label class="composite-toggle" v-if="hasComposite">
          <input type="checkbox" v-model="showComposite" /> 综合
        </label>
      </div>

      <div v-if="loading" class="hint">加载中…</div>
      <div v-else-if="!visible.length" class="hint">暂无数据（跑一次采集后开始积累）</div>

      <svg v-else :viewBox="`0 0 ${W} ${H}`" class="chart" @mousemove="onMove" @mouseleave="hover = null">
        <line v-for="t in yTicks" :key="'y' + t.y" :x1="PAD.l" :x2="W - PAD.r" :y1="t.y" :y2="t.y" class="grid" />
        <text v-for="t in yTicks" :key="'yt' + t.y" :x="PAD.l - 4" :y="t.y + 3" class="tick">{{ t.label }}</text>
        <line v-for="t in xTicks" :key="'x' + t.i" :x1="xAt(t.i)" :x2="xAt(t.i)" :y1="PAD.t" :y2="H - PAD.b" class="grid v" />
        <text v-for="t in xTicks" :key="'xt' + t.i" :x="xAt(t.i)" :y="H - PAD.b + 12" class="tick" text-anchor="middle">{{ t.label }}</text>

        <line v-if="zeroY != null" :x1="PAD.l" :x2="W - PAD.r" :y1="zeroY" :y2="zeroY" class="zero" />

        <g v-for="s in visible" :key="s.key">
          <path v-for="(seg, si) in segments(s)" :key="si" :d="seg" fill="none"
                :stroke="s.color" :stroke-width="s.key === '_composite' ? 2.4 : 1.5"
                :stroke-dasharray="s.key === '_composite' ? '5 3' : 'none'"
                :opacity="s.key === '_composite' ? 0.85 : 0.9" stroke-linejoin="round" />
        </g>

        <g v-if="hover != null" class="hover">
          <line :x1="xAt(hover)" :x2="xAt(hover)" :y1="PAD.t" :y2="H - PAD.b" class="cross" />
          <circle v-for="p in hoverPoints" :key="p.key" :cx="xAt(hover)" :cy="p.y" r="2.8" :fill="p.color" />
        </g>
      </svg>

      <div v-if="hover != null && visible.length" class="tooltip" :style="tooltipStyle">
        <div class="tt-date">{{ rows[hover].date }}</div>
        <div v-for="p in tooltipRows" :key="p.key" :style="{ color: p.color }">
          {{ p.label }}：{{ p.text }}
        </div>
      </div>
      <div class="hint small">z-score 归一化（窗口内均值/标准差）· 综合线已反向处理跌停 · 数据源：东方财富 / 龙虎榜 / Tushare（历史回填）</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../api.js'
import auth from '../composables/useAuth.js'

const canWrite = auth.canWrite

const W = 860, H = 260, PAD = { l: 34, r: 10, t: 10, b: 20 }
const K_BAND = 2.6

const ALL_SERIES = [
  { key: 'zt',           label: '涨停家数',   color: '#e64545', fmt: v => v + ' 家' },
  { key: 'zb_rate',      label: '炸板率',     color: '#e07b39', fmt: v => v.toFixed(1) + '%', pct: true },
  { key: 'dt',           label: '跌停家数',   color: '#3f9e4d', fmt: v => v + ' 家' },
  { key: 'max_streak',   label: '最高连板',   color: '#8b5cf6', fmt: v => v + ' 板' },
  { key: 'prev_zt_perf', label: '昨涨停今均', color: '#d4a017', fmt: v => fmtSigned(v) + '%' },
  { key: 'zt_fund',      label: '封板资金',   color: '#b0489b', fmt: v => v.toFixed(1) + ' 亿' },
  { key: 'lhb_net',      label: '龙虎榜净买', color: '#2f7fd4', fmt: v => fmtSigned(v) + ' 亿' },
]
const windows = [{ n: 60, label: '60日' }, { n: 120, label: '120日' }, { n: 99999, label: '全部' }]

const collapsed = ref(localStorage.getItem('fd_sentiment_collapsed') !== '0')
const loading = ref(true)
const scanning = ref(false)
const raw = ref([])
const enabled = ref(['zt', 'zb_rate', 'dt', 'max_streak', 'prev_zt_perf', 'lhb_net'])
const showComposite = ref(true)
const win = ref(60)
const hover = ref(null)

const latest = computed(() => {
  for (let i = raw.value.length - 1; i >= 0; i--) {
    if (raw.value[i].zt != null) return raw.value[i]
  }
  return null
})

const rows = computed(() => {
  const list = raw.value.slice(-win.value)
  return list.map(r => ({
    ...r,
    zb_rate: (r.zt != null && r.zb != null && (r.zt + r.zb) > 0)
      ? (r.zb / (r.zt + r.zb)) * 100 : null,
  }))
})

const stats = computed(() => {
  const out = {}
  for (const s of ALL_SERIES) {
    const vals = rows.value.map(r => r[s.key]).filter(v => v != null)
    if (vals.length < 5) { out[s.key] = null; continue }
    const mean = vals.reduce((a, b) => a + b, 0) / vals.length
    const sd = Math.sqrt(vals.reduce((a, b) => a + (b - mean) ** 2, 0) / vals.length) || 1
    out[s.key] = { mean, sd }
  }
  return out
})

function zAt(idx, key) {
  const v = rows.value[idx]?.[key]
  const st = stats.value[key]
  if (v == null || !st) return null
  return Math.max(-K_BAND, Math.min(K_BAND, (v - st.mean) / st.sd))
}

const visibleSeries = computed(() => {
  const list = ALL_SERIES.filter(s => stats.value[s.key] && rows.value.some(r => r[s.key] != null))
  if (showComposite.value && hasComposite.value) {
    list.push({ key: '_composite', label: '综合', color: '#e2e8f0', composite: true })
  }
  return list
})

// 综合线默认只叠「天然同向」的序列；主动反向映射后口径仍一致，但把映射开关亮出来给用户
const hasComposite = computed(() => enabled.value.some(k => stats.value[k]))

const visible = computed(() =>
  visibleSeries.value.filter(s => s.composite || enabled.value.includes(s.key))
)

function yAt(z) { return PAD.t + ((K_BAND - z) / (2 * K_BAND)) * (H - PAD.t - PAD.b) }
const zeroY = computed(() => yAt(0))

function xAt(i) {
  const n = rows.value.length
  return n <= 1 ? (W / 2) : PAD.l + (i / (n - 1)) * (W - PAD.l - PAD.r)
}

function segments(s) {
  const n = rows.value.length
  const segs = []
  let cur = []
  for (let i = 0; i < n; i++) {
    const z = s.composite ? compositeAt(i) : zAt(i, s.key)
    if (z == null) {
      if (cur.length > 1) segs.push(cur.join(' '))
      cur = []
    } else {
      cur.push(`${cur.length ? 'L' : 'M'}${xAt(i).toFixed(1)},${yAt(z).toFixed(1)}`)
    }
  }
  if (cur.length > 1) segs.push(cur.join(' '))
  return segs
}

// 综合线内部对反向指标做符号翻转（z 取负），保证「综合向上 = 情绪更贪婪」
const INVERT = { dt: true }

function compositeAt(i) {
  let sum = 0, cnt = 0
  for (const k of enabled.value) {
    let z = zAt(i, k)
    if (z == null) continue
    if (INVERT[k]) z = -z
    sum += z; cnt++
  }
  return cnt ? sum / cnt : null
}

const yTicks = computed(() => {
  const out = []
  for (const z of [2, 1, 0, -1, -2]) {
    out.push({ y: yAt(z), label: z > 0 ? '+' + z : '' + z })
  }
  return out
})

const xTicks = computed(() => {
  const n = rows.value.length
  if (!n) return []
  const step = Math.max(1, Math.ceil(n / 7))
  const out = []
  for (let i = 0; i < n; i += step) out.push({ i, label: rows.value[i].date.slice(5) })
  return out
})

const hoverPoints = computed(() => {
  if (hover.value == null) return []
  return visible.value.map(s => {
    const z = s.composite ? compositeAt(hover.value) : zAt(hover.value, s.key)
    return z == null ? null : { key: s.key, y: yAt(z), color: s.color }
  }).filter(Boolean)
})

const tooltipRows = computed(() => {
  if (hover.value == null) return []
  const r = rows.value[hover.value]
  return visible.value.map(s => {
    let v, label = s.label
    if (s.composite) {
      v = compositeAt(hover.value)
      return { key: s.key, color: s.color, label, text: v == null ? '–' : 'z=' + v.toFixed(2) }
    }
    v = r[s.key]
    return { key: s.key, color: s.color, label, text: v == null ? '–' : s.fmt(v) }
  })
})

const tooltipStyle = computed(() => {
  if (hover.value == null) return {}
  const x = xAt(hover.value)
  const leftPct = (x / W) * 100
  return { left: leftPct > 55 ? '8px' : 'auto', right: leftPct > 55 ? 'auto' : '8px' }
})

function onMove(e) {
  const n = rows.value.length
  if (!n) return
  const rect = e.currentTarget.getBoundingClientRect()
  const px = ((e.clientX - rect.left) / rect.width) * W
  const i = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (n - 1))
  hover.value = Math.max(0, Math.min(n - 1, i))
}

function fmtSigned(v) { return (v > 0 ? '+' : '') + Number(v).toFixed(2) }

function toggleCollapsed() {
  hover.value = null
  collapsed.value = !collapsed.value
  localStorage.setItem('fd_sentiment_collapsed', collapsed.value ? '1' : '0')
}

async function load() {
  loading.value = true
  try {
    const res = await api.sentiment.list()
    raw.value = (res && res.series) || []
  } catch (e) {
    console.error('sentiment load failed', e)
  } finally {
    loading.value = false
  }
}

async function runScan() {
  scanning.value = true
  try {
    await api.sentiment.scan()
    await load()
  } catch (e) {
    console.error('sentiment scan failed', e)
  } finally {
    scanning.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.sentiment-panel { background: #151e2e; border: 1px solid #334155; border-radius: 8px; padding: 8px 12px; margin-bottom: 8px; }
.panel-head { display: flex; align-items: center; gap: 8px; cursor: pointer; user-select: none; flex-wrap: wrap; }
.panel-toggle { background: transparent; padding: 4px 0; font-size: 14px; font-weight: 600; color: #e2e8f0; }
.latest-tag { font-size: 12px; color: #a6b7ce; }
.spacer { flex: 1; }
.scan-btn { font-size: 12px; padding: 2px 10px; border: 1px solid #475569; border-radius: 6px; background: #151e2e; cursor: pointer; color: #cbd5e1; }
.scan-btn:disabled { opacity: 0.5; cursor: default; }
.win-btns button { font-size: 12px; padding: 2px 8px; border: 1px solid #475569; border-left-width: 0; background: #151e2e; cursor: pointer; color: #a6b7ce; }
.win-btns button:first-child { border-left-width: 1px; border-radius: 6px 0 0 6px; }
.win-btns button:last-child { border-radius: 0 6px 6px 0; }
.win-btns button.on { background: #e2e8f0; color: #151e2e; border-color: #e2e8f0; }
.panel-body { margin-top: 6px; position: relative; }
.legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: #cbd5e1; margin-bottom: 4px; }
.legend label { display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }
.legend input { accent-color: var(--c, #e2e8f0); margin: 0; }
.legend .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--c); display: inline-block; }
.composite-toggle { font-weight: 600; }
.chart { width: 100%; height: auto; display: block; }
.grid { stroke: #334155; stroke-width: 1; }
.grid.v { stroke: #24324a; }
.zero { stroke: #c4c9d1; stroke-width: 1; stroke-dasharray: 4 3; }
.tick { font-size: 9px; fill: #9ca3af; }
.cross { stroke: #9ca3af; stroke-width: 1; stroke-dasharray: 3 2; }
.tooltip { position: absolute; top: 26px; background: rgba(15,23,42,0.96); border: 1px solid #334155; border-radius: 6px; padding: 6px 9px; font-size: 12px; pointer-events: none; box-shadow: 0 2px 8px rgba(0,0,0,0.08); z-index: 5; }
.tt-date { font-weight: 600; color: #e2e8f0; margin-bottom: 2px; }
.hint { color: #9ca3af; font-size: 12px; padding: 18px 0; text-align: center; }
.hint.small { padding: 4px 0 0; font-size: 11px; }
</style>
