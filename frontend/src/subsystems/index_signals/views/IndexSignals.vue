<template>
  <div class="index-signals">
    <div class="nav">
      <router-link to="/" class="logo">← 返回看板</router-link>
    </div>

    <h1 class="page-title">指数征兆</h1>
    <p class="page-subtitle">大跌前有没有征兆？每个信号触发时留下不可篡改的预测，到期对答案。历史数据说话，不靠感觉。</p>

    <!-- ① 市场状态评估卡 -->
    <div class="card verdict-card" v-if="marketVerdict">
      <div class="verdict-headline">
        <span class="regime-badge" :class="marketVerdict.regime">{{ marketVerdict.regimeText }}</span>
        <span class="verdict-text">{{ marketVerdict.text }}</span>
      </div>
      <div class="verdict-detail">
        <div class="v-item" v-for="(v, i) in marketVerdict.points" :key="i">{{ v }}</div>
      </div>
      <div class="controls-row">
        <button v-if="canWrite" class="primary" @click="scanNow" :disabled="scanning">
          {{ scanning ? '扫描中...' : '立即扫描' }}
        </button>
        <span class="muted">累计 {{ total }} 条信号{{ lastScan ? ' · 上次 ' + fmtTime(lastScan) : '' }}</span>
        <span v-if="scanMsg" class="scan-msg">{{ scanMsg }}</span>
      </div>
    </div>

    <!-- 指数状态条 -->
    <div class="card" v-if="Object.keys(indices).length">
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

    <!-- ② 检测器评估表 -->
    <div class="card">
      <h3>检测器评估 <span class="muted">当前市场状态下的实测表现 · n=样本数 hit20=T+20命中率</span></h3>
      <div class="stats-table-wrap">
        <table class="stats-table">
          <thead>
            <tr><th>评级</th><th>检测器</th><th class="num">样本</th><th class="num">hit20</th><th class="num">avg20%</th><th>评语</th></tr>
          </thead>
          <tbody>
            <tr v-for="(v, i) in verdicts" :key="i" :class="v.verdict">
              <td class="badge-cell">{{ v.verdict_label }}</td>
              <td>{{ detName(v.detector) }}<span v-if="v.direction" class="dir-tag" :class="v.direction">{{ v.direction === 'bearish' ? '空' : '多' }}</span></td>
              <td class="num">{{ v.n }}</td>
              <td class="num" :class="hitTone(v)">{{ v.hit20 == null ? '—' : v.hit20 + '%' }}</td>
              <td class="num" :class="v.avg20 < 0 ? 'down' : 'up'">{{ v.avg20 ?? '—' }}</td>
              <td class="note-cell">{{ v.note }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- ③ 大跌事件复盘 -->
    <div class="card">
      <h3>大跌事件复盘 <span class="muted">每波10日跌超5%的下跌 · 事前信号与接飞刀记录</span></h3>
      <div class="event-list">
        <div v-for="(e, i) in events.slice(0, expandedEvents ? events.length : 4)" :key="e.trough_date" class="event-item">
          <div class="event-head" @click="toggleEvent(i)">
            <span class="event-date">📉 {{ e.trough_date }}</span>
            <span class="event-ret">{{ e.worst_ret10 }}%</span>
            <span class="muted">{{ e.indices.join(' · ') }}</span>
          </div>
          <template v-if="openEvents.includes(i) || i < 2">
            <div v-if="e.warnings.length" class="event-group">
              <div class="group-label">事前预警（{{ e.warnings.length }}）</div>
              <div v-for="(w, j) in e.warnings" :key="'w' + j" class="event-sig warn">
                <span class="sig-date">{{ w.date }}</span>
                <span class="sig-idx">{{ w.name }}</span>
                <span class="sig-det">{{ detName(w.detector) }}</span>
                <span class="sig-lead">提前{{ w.days_before }}天</span>
                <span class="sig-move" :class="w.move_to_trough < 0 ? 'down' : 'up'">至谷底{{ w.move_to_trough }}%</span>
                <span class="sig-verdict" :class="w.verdict">{{ w.verdict === 'hit' ? '✅ 命中' : '❌ 未中' }}</span>
              </div>
            </div>
            <div v-if="e.noise.length" class="event-group">
              <div class="group-label bad">接飞刀记录（{{ e.noise.length }}）<span class="muted"> — 看多信号在下跌段全部失效，是噪音</span></div>
              <div v-for="(n, j) in e.noise" :key="'n' + j" class="event-sig noise">
                <span class="sig-date">{{ n.date }}</span>
                <span class="sig-idx">{{ n.name }}</span>
                <span class="sig-det">{{ detName(n.detector) }}</span>
                <span class="sig-lead">提前{{ n.days_before }}天</span>
                <span class="sig-move down">至谷底{{ n.move_to_trough }}%</span>
              </div>
            </div>
            <div v-if="!e.warnings.length && !e.noise.length" class="muted small">事前30天无信号记录</div>
          </template>
        </div>
      </div>
      <button v-if="events.length > 4" class="ghost" @click="expandedEvents = !expandedEvents">
        {{ expandedEvents ? '收起' : `展开全部 ${events.length} 个事件` }}
      </button>
    </div>

    <!-- ④ 细节：未结算 + 时间线 -->
    <div class="card">
      <h3 class="foldable" @click="showDetail = !showDetail">{{ showDetail ? '▾' : '▸' }} 明细数据（未结算预测 · 信号时间线）</h3>
      <template v-if="showDetail">
        <div v-if="active.length" class="sub-section">
          <div class="subsection-title">未结算预测（{{ active.length }}）</div>
          <div class="sig-list">
            <div v-for="s in active.slice(0, 20)" :key="s.id" class="sig-item" :class="s.direction">
              <span class="sig-date">{{ s.date }}</span>
              <span class="sig-idx">{{ idxName(s.code) }}</span>
              <span class="sig-det">{{ detName(s.detector) }}</span>
              <span class="sig-dir" :class="s.direction">{{ s.direction === 'bearish' ? '看空' : '看多' }}</span>
              <span class="muted" v-if="s.outcome?.fwd5 != null">T+5: {{ s.outcome.fwd5 }}%</span>
              <span class="muted" v-if="s.outcome?.fwd10 != null">T+10: {{ s.outcome.fwd10 }}%</span>
              <span class="muted">{{ pendingHint(s) }}</span>
            </div>
          </div>
        </div>
        <div class="sub-section">
          <div class="subsection-title">信号时间线（近120天）</div>
          <div class="sig-list">
            <div v-for="s in signals" :key="s.id" class="sig-item" :class="s.direction">
              <span class="sig-date">{{ s.date }}</span>
              <span class="sig-idx">{{ idxName(s.code) }}</span>
              <span class="sig-det">{{ detName(s.detector) }}</span>
              <span class="sig-dir" :class="s.direction">{{ s.direction === 'bearish' ? '看空' : '看多' }}</span>
              <span class="sig-src" :class="s.source">{{ s.source === 'backtest' ? '回测' : '实盘' }}</span>
              <span v-if="s.outcome?.settled" class="sig-fwd">
                <span :class="fwdHit(s, 5)">5日{{ s.outcome.fwd5 }}%</span>
                <span :class="fwdHit(s, 20)">20日{{ s.outcome.fwd20 }}%</span>
              </span>
              <span v-else class="muted">结算中</span>
            </div>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../../api.js'
import auth from '../../../composables/useAuth.js'

const data = ref({})
const scanning = ref(false)
const scanMsg = ref('')
const canWrite = auth.canWrite
const showDetail = ref(false)
const expandedEvents = ref(false)
const openEvents = ref([])

const indices = computed(() => data.value.indices || {})
const verdicts = computed(() => data.value.verdicts || [])
const events = computed(() => data.value.events || [])
const signals = computed(() => data.value.signals || [])
const active = computed(() => data.value.active || [])
const total = computed(() => data.value.total || 0)
const lastScan = computed(() => data.value.last_scan)

// ─── 市场状态评估卡 ───
const marketVerdict = computed(() => {
  const idxs = Object.values(indices.value)
  if (!idxs.length) return null
  const below = idxs.filter(v => v.regime?.close_vs_ma60 === 'below').length
  const slopeDown = idxs.filter(v => v.regime?.ma60_slope === 'down').length
  const allBelow = below === idxs.length
  const allDown = slopeDown >= idxs.length * 0.7
  const oversold = idxs.filter(v => (v.rsi6 ?? 100) < 15).length
  const today = new Date().toISOString().slice(0, 10)
  const todaySignals = signals.value.filter(s => s.date === today && s.source === 'live')

  let regimeText, text
  if (allBelow && allDown) {
    regimeText = '下跌趋势'
    text = '全部指数在MA60下方且MA60下拐——历史上这个状态下，看空信号有效、看多信号是接飞刀。反弹是减仓窗口，不是抄底信号。'
  } else if (allBelow) {
    regimeText = 'MA60下方'
    text = '指数在MA60下方但中期均线尚未全面下拐——趋势转换期，信号可信度打折，等方向确认。'
  } else if (!allBelow && !allDown) {
    regimeText = '上涨趋势'
    text = '多数指数在MA60上方——历史上这个状态下，看多信号（低位金叉、超卖）有效，看空信号多为假警报。'
  } else {
    regimeText = '震荡分化'
    text = '指数状态分化——没有统一方向，信号按单指数状态分别参考。'
  }

  const points = []
  points.push(`${below}/${idxs.length} 个指数在MA60下方，${slopeDown} 个MA60下拐`)
  if (oversold) points.push(`${oversold} 个指数RSI6低于15（极端超卖）——历史上超卖反弹只限牛市有效，下跌趋势中超卖之后还有超卖`)
  for (const s of todaySignals.slice(0, 3)) {
    const vd = verdicts.value.find(v => v.detector === s.detector && v.direction === s.direction)
    const perf = vd && vd.n >= 3 ? `当前状态下历史 hit20=${vd.hit20}%` : '当前状态下历史样本不足'
    points.push(`今日信号：${idxName(s.code)} ${detName(s.detector)}${s.direction === 'bearish' ? '看空' : '看多'}——${vd ? vd.verdict_label : ''} · ${perf}`)
  }
  if (!todaySignals.length) points.push('今日暂无新触发信号')

  return { regime: allBelow && allDown ? 'bear' : allBelow ? 'warn' : 'bull', regimeText, text, points }
})

const DET_NAMES = {
  top_divergence: '顶背离', rally_fail_ma20: '反抽不过MA20', shrinking_rally: '缩量反弹',
  bear_alignment: '空头排列', rsi6_extreme: 'RSI6极端', macd_cross: 'MACD交叉',
  ma_break_60: '跌破MA60', vol_spike_drop: '放量下跌',
  bot_divergence: '底背离', bearish_engulfing: '高位吞没',
}
function detName(d) { return DET_NAMES[d] || d }
function idxName(code) { return indices.value[code]?.name || code }
function fmtTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
function hitTone(v) {
  if (v.hit20 == null) return ''
  if (v.direction === 'bearish') return v.hit20 >= 60 ? 'good' : v.hit20 <= 40 ? 'bad' : ''
  return v.hit20 >= 60 ? 'good' : v.hit20 <= 40 ? 'bad' : ''
}
function fwdHit(s, h) {
  const v = s.outcome?.[`fwd${h}`]
  if (v == null) return ''
  const hit = s.direction === 'bearish' ? v < 0 : v > 0
  return hit ? 'up' : 'down'
}
function pendingHint(s) {
  if (s.outcome?.fwd10 != null) return '等T+20结算'
  if (s.outcome?.fwd5 != null) return '等T+10'
  return '等T+5'
}
function toggleEvent(i) {
  const p = openEvents.value.indexOf(i)
  if (p >= 0) openEvents.value.splice(p, 1)
  else openEvents.value.push(i)
}

async function load() {
  data.value = await api.indexSignals.list()
}

async function scanNow() {
  scanning.value = true
  scanMsg.value = ''
  try {
    const r = await api.indexSignals.scan()
    scanMsg.value = `新信号 ${r.new_signals}，结算 ${r.settled}`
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
.foldable { cursor: pointer; user-select: none; }

/* 评估卡 */
.verdict-card { border-left: 4px solid #475569; }
.verdict-card:has(.regime-badge.bear) { border-left-color: #dc2626; }
.verdict-card:has(.regime-badge.bull) { border-left-color: #16a34a; }
.verdict-card:has(.regime-badge.warn) { border-left-color: #d97706; }
.verdict-headline { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.regime-badge { font-size: 15px; font-weight: 700; padding: 3px 14px; border-radius: 8px; }
.regime-badge.bear { background: #7f1d1d; color: #fca5a5; }
.regime-badge.bull { background: #14532d; color: #86efac; }
.regime-badge.warn { background: #78350f; color: #fcd34d; }
.verdict-text { font-size: 14px; line-height: 1.6; color: #e2e8f0; flex: 1; min-width: 260px; }
.verdict-detail { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }
.v-item { font-size: 13px; color: #94a3b8; padding-left: 12px; position: relative; }
.v-item::before { content: '·'; position: absolute; left: 0; }
.controls-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
button.primary { background: #2563eb; color: white; border: none; padding: 7px 16px; border-radius: 6px; cursor: pointer; }
button.ghost { background: transparent; color: #94a3b8; border: 1px solid #475569; padding: 5px 12px; border-radius: 6px; cursor: pointer; margin-top: 8px; }
button:disabled { opacity: 0.5; }
.scan-msg { font-size: 13px; color: #94a3b8; }

/* 指数状态条 */
.idx-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.idx-item { background: #0f172a; border-radius: 8px; padding: 10px 12px; border-left: 3px solid #475569; }
.idx-item.above { border-left-color: #16a34a; }
.idx-item.below { border-left-color: #dc2626; }
.idx-name { font-size: 12px; color: #94a3b8; }
.idx-close { font-size: 18px; font-weight: 600; margin: 2px 0; }
.idx-pct.up { color: #f87171; }
.idx-pct.down { color: #4ade80; }
.idx-meta { display: flex; gap: 6px; margin: 4px 0; }
.chip { font-size: 11px; padding: 1px 7px; border-radius: 8px; background: #334155; }
.chip.above { background: #14532d; color: #86efac; }
.chip.below { background: #7f1d1d; color: #fca5a5; }
.chip.slope.up { background: #14532d; color: #86efac; }
.chip.slope.down { background: #7f1d1d; color: #fca5a5; }
.idx-rsi { font-size: 11px; color: #64748b; }

/* 评估表 */
.stats-table-wrap { overflow-x: auto; }
.stats-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.stats-table th, .stats-table td { padding: 7px 10px; text-align: left; border-bottom: 1px solid #334155; vertical-align: top; }
.stats-table th.num, .stats-table td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stats-table tr.retired { opacity: 0.45; }
.stats-table tr.trusted { background: rgba(22, 163, 74, 0.08); }
.badge-cell { white-space: nowrap; font-size: 12px; }
.note-cell { color: #94a3b8; font-size: 12px; line-height: 1.5; }
.dir-tag { font-size: 10px; padding: 0 5px; border-radius: 5px; margin-left: 6px; }
.dir-tag.bearish { background: #7f1d1d; color: #fca5a5; }
.dir-tag.bullish { background: #14532d; color: #86efac; }
.num.good { color: #4ade80; font-weight: 600; }
.num.bad { color: #f87171; }
.up { color: #4ade80; }
.down { color: #f87171; }

/* 事件复盘 */
.event-list { display: flex; flex-direction: column; gap: 10px; }
.event-item { background: #0f172a; border-radius: 8px; padding: 10px 12px; }
.event-head { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; cursor: pointer; }
.event-date { font-weight: 600; }
.event-ret { color: #f87171; font-weight: 700; font-variant-numeric: tabular-nums; }
.event-group { margin-top: 8px; }
.group-label { font-size: 12px; color: #94a3b8; margin-bottom: 4px; }
.group-label.bad { color: #fbbf24; }
.event-sig { display: flex; align-items: center; gap: 10px; padding: 4px 8px; font-size: 13px; flex-wrap: wrap; border-left: 2px solid #475569; margin: 3px 0; }
.event-sig.warn { border-left-color: #dc2626; }
.event-sig.noise { border-left-color: #b45309; opacity: 0.85; }
.sig-lead { color: #94a3b8; font-size: 12px; }
.sig-move { font-variant-numeric: tabular-nums; }
.sig-verdict.hit { color: #4ade80; font-size: 12px; }
.sig-verdict.miss { color: #f87171; font-size: 12px; }

/* 明细 */
.sub-section { margin-top: 10px; }
.subsection-title { font-size: 13px; color: #94a3b8; margin-bottom: 6px; }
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
