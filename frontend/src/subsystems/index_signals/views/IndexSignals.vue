<template>
  <div class="index-signals">
    <div class="nav">
      <router-link to="/" class="logo">← 返回看板</router-link>
    </div>

    <h1 class="page-title">指数征兆</h1>
    <p class="page-subtitle">
      大跌的征兆能不能被提前看见？每个信号固化预测、到期自动结算、按市场状态分组统计命中率。
      信号必须带 regime 标签才有意义——牛市里的顶背离是假信号，熊市里的金叉是接飞刀。
    </p>

    <!-- 指数状态 -->
    <div class="card" v-if="Object.keys(indices).length">
      <h3>指数状态 <span class="muted">{{ indexDate }}</span></h3>
      <div class="idx-grid">
        <div v-for="(v, code) in indices" :key="code" class="idx-item" :class="v.regime?.close_vs_ma60">
          <div class="idx-name">{{ v.name }}</div>
          <div class="idx-close">{{ v.close }}</div>
          <div class="idx-pct" :class="v.pct >= 0 ? 'up' : 'down'">{{ v.pct }}%</div>
          <div class="idx-meta">
            <span class="chip" :class="v.regime?.close_vs_ma60">{{ v.regime?.close_vs_ma60 === 'above' ? 'MA60上' : 'MA60下' }}</span>
            <span class="chip slope" :class="v.regime?.ma60_slope">MA60{{ v.regime?.ma60_slope === 'up' ? '↑' : '↓' }}</span>
          </div>
          <div class="idx-rsi">RSI6 {{ v.rsi6 }}</div>
        </div>
      </div>
    </div>

    <!-- 控制 -->
    <div class="card controls">
      <button v-if="canWrite" class="primary" @click="scanNow" :disabled="scanning">
        {{ scanning ? '扫描中...' : '立即扫描' }}
      </button>
      <span class="muted">
        累计 {{ total }} 条信号{{ lastScan ? ' · 上次扫描 ' + fmtTime(lastScan) : '' }}
      </span>
      <div v-if="scanMsg" class="scan-result">{{ scanMsg }}</div>
    </div>

    <!-- 检测器统计矩阵 -->
    <div class="card">
      <h3>检测器准确度 <span class="muted">按触发时的市场状态（收盘价 vs MA60）分组 · hit=T+20命中率</span></h3>
      <div class="stats-table-wrap">
        <table class="stats-table">
          <thead>
            <tr>
              <th>检测器</th>
              <th>方向</th>
              <th>市场状态</th>
              <th class="num">样本</th>
              <th class="num">hit5</th>
              <th class="num">hit10</th>
              <th class="num">hit20</th>
              <th class="num">avg20%</th>
              <th class="num">未结算</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(r, i) in stats" :key="i"
                :class="{ retired: isRetired(r.detector), highlight: r.regime === 'below' && r.n >= 5 }">
              <td>{{ detName(r.detector) }}</td>
              <td :class="r.direction">{{ r.direction === 'bearish' ? '看空' : '看多' }}</td>
              <td>{{ regName(r.regime) }}</td>
              <td class="num">{{ r.n }}</td>
              <td class="num">{{ pct(r.hit5) }}</td>
              <td class="num">{{ pct(r.hit10) }}</td>
              <td class="num" :class="hitClass(r, 20)">{{ pct(r.hit20) }}</td>
              <td class="num" :class="r.avg20 < 0 ? 'down' : 'up'">{{ r.avg20 ?? '-' }}</td>
              <td class="num muted">{{ r.pending || '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="muted small">
        灰色行 = 已被回测证伪、不再检测的历史信号（保留样本用于对照）。
        高亮行 = MA60下方触发的信号（回测证明只有这一组有预测力）。
      </p>
    </div>

    <!-- 未结算预测 -->
    <div class="card" v-if="active.length">
      <h3>未结算预测 <span class="count-badge">{{ active.length }}</span></h3>
      <div class="sig-list">
        <div v-for="s in active.slice(0, 30)" :key="s.id" class="sig-item" :class="s.direction">
          <span class="sig-date">{{ s.date }}</span>
          <span class="sig-idx">{{ idxName(s.code) }}</span>
          <span class="sig-det">{{ detName(s.detector) }}</span>
          <span class="sig-dir" :class="s.direction">{{ s.direction === 'bearish' ? '看空' : '看多' }}</span>
          <span class="chip" :class="s.regime?.close_vs_ma60">{{ s.regime?.close_vs_ma60 === 'above' ? 'MA60上' : 'MA60下' }}</span>
          <span class="muted" v-if="s.outcome?.fwd5 != null">T+5: {{ s.outcome.fwd5 }}%</span>
          <span class="muted" v-if="s.outcome?.fwd10 != null">T+10: {{ s.outcome.fwd10 }}%</span>
          <span class="muted">{{ daysLeft(s) }}</span>
        </div>
      </div>
    </div>

    <!-- 信号时间线 -->
    <div class="card" v-if="signals.length">
      <h3>信号时间线 <span class="muted">近120天</span></h3>
      <div class="sig-list">
        <div v-for="s in signals" :key="s.id" class="sig-item" :class="s.direction">
          <span class="sig-date">{{ s.date }}</span>
          <span class="sig-idx">{{ idxName(s.code) }}</span>
          <span class="sig-det">{{ detName(s.detector) }}</span>
          <span class="sig-dir" :class="s.direction">{{ s.direction === 'bearish' ? '看空' : '看多' }}</span>
          <span class="sig-src" :class="s.source">{{ s.source === 'backtest' ? '回测' : '实盘' }}</span>
          <span v-if="s.outcome?.settled" class="sig-fwd">
            <span :class="hitColor(s, 5)">5日{{ s.outcome.fwd5 }}%</span>
            <span :class="hitColor(s, 20)">20日{{ s.outcome.fwd20 }}%</span>
          </span>
          <span v-else class="muted">结算中</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../../api.js'

const data = ref({})
const scanning = ref(false)
const scanMsg = ref('')
const canWrite = ref(document.cookie.includes('session') || true)

const indices = computed(() => data.value.indices || {})
const indexDate = computed(() => Object.values(indices.value)[0]?.date || '')
const stats = computed(() => (data.value.stats || []).filter(r => r.n >= 2 || r.pending >= 0).sort((a, b) => a.detector.localeCompare(b.detector)))
const signals = computed(() => data.value.signals || [])
const active = computed(() => data.value.active || [])
const total = computed(() => data.value.total || 0)
const lastScan = computed(() => data.value.last_scan)

const DET_NAMES = {
  top_divergence: '顶背离', rally_fail_ma20: '反抽不过MA20', shrinking_rally: '缩量反弹',
  bear_alignment: '空头排列', rsi6_extreme: 'RSI6极端', macd_cross: 'MACD交叉',
  ma_break_60: '跌破MA60(已停用)', vol_spike_drop: '放量下跌(已停用)',
  bot_divergence: '底背离(已停用)', bearish_engulfing: '高位吞没(已停用)',
}
const RETIRED = new Set(['ma_break_60', 'vol_spike_drop', 'bot_divergence', 'bearish_engulfing'])

function detName(d) { return DET_NAMES[d] || d }
function isRetired(d) { return RETIRED.has(d) }
function idxName(code) { return indices.value[code]?.name || code }
function pct(v) { return v == null ? '-' : v + '%' }
function regName(r) { return { above: 'MA60上方', below: 'MA60下方', unknown: '未知' }[r] || r }
function hitClass(r, h) {
  const v = r[`hit${h}`]
  if (v == null) return ''
  if (r.direction === 'bearish') return v >= 60 ? 'good' : v <= 40 ? 'bad' : ''
  return v >= 60 ? 'good' : v <= 40 ? 'bad' : ''
}
function hitColor(s, h) {
  const v = s.outcome?.[`fwd${h}`]
  if (v == null) return ''
  const hit = s.direction === 'bearish' ? v < 0 : v > 0
  return hit ? 'up' : 'down'
}
function daysLeft(s) {
  const fwd20 = s.outcome?.fwd20
  if (fwd20 != null) return ''
  const t10 = s.outcome?.fwd10
  return t10 != null ? '等T+20结算' : (s.outcome?.fwd5 != null ? '等T+10' : '等T+5')
}
function fmtTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

async function load() {
  data.value = await api('/index-signals')
}

async function scanNow() {
  scanning.value = true
  scanMsg.value = ''
  try {
    const r = await api('/index-signals/scan', { method: 'POST' })
    scanMsg.value = `完成：新信号 ${r.new_signals}，结算 ${r.settled}${r.errors?.length ? '，错误: ' + r.errors.join('; ') : ''}`
    await load()
  } catch (e) {
    scanMsg.value = '扫描失败: ' + e.message
  } finally {
    scanning.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.page-title { font-size: 22px; margin: 12px 0 4px; }
.page-subtitle { color: #94a3b8; font-size: 13px; margin: 0 0 16px; max-width: 760px; }
.muted { color: #64748b; font-size: 12px; }
.small { font-size: 12px; }
.card { background: #1e293b; border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; }
.card h3 { margin: 0 0 12px; font-size: 15px; }
.controls { display: flex; align-items: center; gap: 12px; }
button.primary { background: #2563eb; color: white; border: none; padding: 7px 16px; border-radius: 6px; cursor: pointer; }
button:disabled { opacity: 0.5; }
.scan-result { font-size: 13px; color: #94a3b8; }

.idx-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
.idx-item { background: #0f172a; border-radius: 8px; padding: 10px 12px; border-left: 3px solid #475569; }
.idx-item.above { border-left-color: #16a34a; }
.idx-item.below { border-left-color: #dc2626; }
.idx-name { font-size: 12px; color: #94a3b8; }
.idx-close { font-size: 20px; font-weight: 600; margin: 2px 0; }
.idx-pct.up { color: #f87171; }
.idx-pct.down { color: #4ade80; }
.idx-meta { display: flex; gap: 6px; margin: 4px 0; }
.chip { font-size: 11px; padding: 1px 7px; border-radius: 8px; background: #334155; }
.chip.above { background: #14532d; color: #86efac; }
.chip.below { background: #7f1d1d; color: #fca5a5; }
.chip.slope.up { background: #14532d; color: #86efac; }
.chip.slope.down { background: #7f1d1d; color: #fca5a5; }
.idx-rsi { font-size: 11px; color: #64748b; }

.stats-table-wrap { overflow-x: auto; }
.stats-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.stats-table th, .stats-table td { padding: 6px 10px; text-align: left; border-bottom: 1px solid #334155; }
.stats-table th.num, .stats-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
.stats-table tr.retired { opacity: 0.45; }
.stats-table tr.highlight { background: rgba(220, 38, 38, 0.07); }
.stats-table td.bearish { color: #f87171; }
.stats-table td.bullish { color: #4ade80; }
.num.good { color: #4ade80; font-weight: 600; }
.num.bad { color: #f87171; }
.up { color: #4ade80; }
.down { color: #f87171; }

.count-badge { background: #334155; border-radius: 9px; padding: 1px 8px; font-size: 12px; margin-left: 6px; }
.sig-list { display: flex; flex-direction: column; gap: 4px; }
.sig-item { display: flex; align-items: center; gap: 10px; padding: 6px 10px; background: #0f172a; border-radius: 6px; font-size: 13px; flex-wrap: wrap; }
.sig-item.bearish { border-left: 3px solid #dc2626; }
.sig-item.bullish { border-left: 3px solid #16a34a; }
.sig-date { color: #94a3b8; font-variant-numeric: tabular-nums; min-width: 92px; }
.sig-idx { min-width: 64px; font-weight: 600; }
.sig-det { color: #cbd5e1; }
.sig-dir.bearish { color: #f87171; }
.sig-dir.bullish { color: #4ade80; }
.sig-src { font-size: 11px; padding: 0 6px; border-radius: 6px; background: #1e3a5f; color: #93c5fd; }
.sig-src.live { background: #3f2d12; color: #fcd34d; }
.sig-fwd { display: flex; gap: 10px; font-variant-numeric: tabular-nums; }
</style>
