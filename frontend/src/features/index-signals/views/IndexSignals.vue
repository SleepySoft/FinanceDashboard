<template>
  <div class="index-signals" :aria-busy="loading || scanning">
    <header class="page-head">
      <div>
        <router-link to="/" class="back">← 返回看板</router-link>
        <h1>指数信号</h1>
        <p>收盘后的市场观察，按交易日和证据来源区分。</p>
      </div>
      <button v-if="canWrite" type="button" class="primary" :disabled="scanning || loading" @click="scanNow">
        {{ scanning ? '正在扫描…' : '立即扫描' }}
      </button>
    </header>

    <div v-if="loadError" class="notice warning" role="alert">
      <span>{{ data ? '刷新失败，仍显示上次读到的数据。' : '暂时无法读取指数信号。' }}{{ loadError }}</span>
      <button type="button" :disabled="loading || scanning" @click="load">重试</button>
    </div>
    <p v-if="scanNotice" class="notice" :class="{ warning: scanWarning }" aria-live="polite">{{ scanNotice }}</p>
    <p v-if="loading && !data" class="notice" role="status">正在读取指数信号…</p>

    <template v-if="data">
      <section class="signal-card" aria-labelledby="market-heading">
        <div class="section-head">
          <h2 id="market-heading">市场概况</h2>
          <span class="badge" :class="market.status">{{ marketStatus }}</span>
        </div>
        <dl class="facts">
          <div><dt>参考交易日（北京时间）</dt><dd>{{ market.date || '尚未确认' }}</dd></div>
          <div><dt>行情可用</dt><dd>{{ coverage }}</dd></div>
          <div><dt>上次成功扫描（北京时间）</dt><dd>{{ stamp(data.last_scan) }}</dd></div>
          <div><dt>市场方向</dt><dd>{{ directionText }}</dd></div>
        </dl>
        <p v-if="marketReason" class="muted">{{ marketReason }}</p>
        <p v-if="scanSummary.attempted_at" class="muted">最近扫描尝试（北京时间）：{{ stamp(scanSummary.attempted_at) }} · {{ scanStatus }}<span v-if="scanSummary.expected_date && !market.date"> · 待确认交易日 {{ scanSummary.expected_date }}</span><span v-if="asList(scanSummary.errors).length"> · {{ asList(scanSummary.errors).length }} 项未完成</span></p>
        <details v-if="visibleScanErrors.length" class="nested">
          <summary>查看未完成项目（{{ visibleScanErrors.length }}）</summary>
          <ul class="failure-list"><li v-for="(entry, i) in visibleScanErrors" :key="i">{{ errorItem(entry) }}</li></ul>
        </details>
        <p v-if="market.status === 'ready' && Number.isInteger(market.above) && Number.isInteger(market.below)" class="muted">
          MA60 上方 {{ market.above }} 个 · 下方 {{ market.below }} 个<span v-if="market.equal"> · 持平 {{ market.equal }} 个</span><span v-if="Number.isInteger(market.slope_up) && Number.isInteger(market.slope_down)"> · 均线上行 {{ market.slope_up }} 个 · 下行 {{ market.slope_down }} 个</span><span v-if="market.slope_flat"> · 均线持平 {{ market.slope_flat }} 个</span>
        </p>
      </section>

      <section class="signal-card" aria-labelledby="latest-heading">
        <div class="section-head">
          <h2 id="latest-heading">最新信号</h2>
          <span v-if="confirmedDay" class="muted">{{ confirmedDay }} · 确认可显示的记录</span>
        </div>
        <ul v-if="latest.length" class="stack">
          <li v-for="s in latest" :key="signalKey(s)" class="record">
            <div class="record-head"><strong>{{ idxName(s.code) }} · {{ detName(s.detector) }}</strong><span class="badge" :class="s.direction">{{ signalDirection(s.direction) }}</span></div>
            <p class="muted">{{ sourceName(s.source) }} · 首次记录（北京时间）：{{ stamp(firstRecord(s)) }}<span v-if="s.date"> · 信号交易日 {{ s.date }}</span></p>
            <p v-if="latestEvidence(s)" class="evidence">{{ latestEvidence(s) }}</p>
            <p v-if="signalRegime(s)" class="muted">触发时：{{ signalRegime(s) }}</p>
          </li>
        </ul>
        <p v-else class="muted">{{ latestEmpty }}</p>
      </section>

      <section class="signal-card" aria-labelledby="indices-heading">
        <div class="section-head"><h2 id="indices-heading">跟踪指数</h2><span class="muted">各指数分别标注行情日期</span></div>
        <ul class="index-grid">
          <li v-for="idx in indexCards" :key="idx.code" class="record index-card">
            <div class="record-head"><strong>{{ idx.name }}</strong><span class="badge" :class="idx.freshness">{{ freshnessLabel(idx) }}</span></div>
            <p class="muted">行情交易日：{{ idx.date || '未知' }}</p>
            <p class="quote"><strong>{{ value(idx.close) }}</strong><span :class="tone(idx.pct)">{{ percent(idx.pct, true) }}</span></p>
            <p class="muted">{{ maDistance(idx.regime?.close_vs_ma60) }} · {{ maSlope(idx.regime?.ma60_slope) }} · RSI6 {{ value(idx.rsi6) }}</p>
          </li>
        </ul>
      </section>

      <details class="signal-card disclosure">
        <summary>检测器评估与规则</summary>
        <p class="muted">以下是历史样本结果，不是置信度。命中率须结合对应期限的已结算样本数、市场状态和记录来源解读。</p>
        <ul v-if="verdicts.length" class="stack stats-grid">
          <li v-for="(v, i) in verdicts" :key="i" class="record">
            <div class="record-head"><strong>{{ detName(v.detector) }}<template v-if="v.direction"> · {{ signalDirection(v.direction) }}</template></strong><span v-if="v.verdict_label" class="badge">{{ v.verdict_label }}</span></div>
            <p class="muted">{{ statsScope(v) }} · {{ sourceName(v.source) }}</p>
            <div class="metric-row">
              <span v-for="h in horizons" :key="h">T+{{ h }}：{{ hitText(v, h) }}</span>
            </div>
            <p v-if="validNum(v.avg20)" class="muted">T+20 平均涨跌：{{ percent(v.avg20, true) }}</p>
          </li>
        </ul>
        <p v-else class="muted">暂无带样本口径的历史评估。</p>
        <details class="nested">
          <summary>六项检测规则</summary>
          <dl class="rules">
            <div v-for="(rule, detector) in detectorRules" :key="detector"><dt>{{ detName(detector) }}</dt><dd>{{ rule }}</dd></div>
          </dl>
        </details>
      </details>

      <details class="signal-card disclosure">
        <summary>历史与结算</summary>
        <p class="muted">同一行区分信号交易日、首次记录时间和来源。T+5/10/20 按可用收盘日线的观察位置计数，不是自然日。</p>
        <details v-if="active.length" class="nested">
          <summary>未完全结算（{{ active.length }} 条）</summary>
          <ul class="stack">
            <li v-for="s in active.slice(0, 20)" :key="signalKey(s)" class="record">
              <div class="record-head"><strong>{{ idxName(s.code) }} · {{ detName(s.detector) }}</strong><span>{{ s.date || '交易日未知' }}</span></div>
              <p class="muted">{{ signalDirection(s.direction) }} · {{ sourceName(s.source) }} · 首次记录（北京时间）：{{ stamp(firstRecord(s)) }}</p>
              <p v-if="latestEvidence(s)" class="evidence">{{ latestEvidence(s) }}</p>
              <p v-if="signalRegime(s)" class="muted">触发时：{{ signalRegime(s) }}</p>
              <div class="metric-row"><span v-for="h in horizons" :key="h">T+{{ h }}：{{ outcome(s, h) }}</span></div>
            </li>
          </ul>
          <p v-if="active.length > 20" class="muted">展示较新的 20 条。</p>
        </details>
        <details class="nested">
          <summary>信号时间线（近 120 自然日 · {{ signals.length }} 条）</summary>
          <ul v-if="signals.length" class="stack">
            <li v-for="s in signals" :key="signalKey(s)" class="record">
              <div class="record-head"><strong>{{ idxName(s.code) }} · {{ detName(s.detector) }}</strong><span>{{ s.date || '交易日未知' }}</span></div>
              <p class="muted">{{ signalDirection(s.direction) }} · {{ sourceName(s.source) }} · 首次记录（北京时间）：{{ stamp(firstRecord(s)) }}</p>
              <p v-if="latestEvidence(s)" class="evidence">{{ latestEvidence(s) }}</p>
              <p v-if="signalRegime(s)" class="muted">触发时：{{ signalRegime(s) }}</p>
              <div class="metric-row"><span v-for="h in horizons" :key="h">T+{{ h }}：{{ outcome(s, h) }}</span></div>
            </li>
          </ul>
          <p v-else class="muted">暂无时间线记录。</p>
        </details>
      </details>

      <details class="signal-card disclosure">
        <summary>下跌区间复盘</summary>
        <p class="muted">回看 10 个交易日跌幅达到 5% 的事件。关联记录按谷底日前 30 个自然日及谷底当日归组，不代表下跌前预警。</p>
        <details v-for="(event, i) in events" :key="i" class="nested">
          <summary>{{ event.trough_date || '日期未知' }} 谷底 · 10 日涨跌 {{ percent(event.worst_ret10, true) }}</summary>
          <p class="muted">{{ asList(event.indices).join(' · ') }}</p>
          <ul v-if="related(event).length" class="stack">
            <li v-for="(s, j) in related(event)" :key="j" class="record">
              <div class="record-head"><strong>{{ s.name || idxName(s.code) }} · {{ detName(s.detector) }}</strong><span class="badge" :class="s.direction">{{ signalDirection(s.direction) }}</span></div>
              <p class="muted">{{ s.date || '交易日未知' }} · {{ troughGap(s.days_before) }} · 至谷底涨跌 {{ percent(s.move_to_trough, true) }}</p>
              <p class="muted">{{ sourceName(s.source) }} · 首次记录（北京时间）：{{ stamp(firstRecord(s)) }}</p>
            </li>
          </ul>
          <p v-else class="muted">复盘窗口中没有关联记录。</p>
        </details>
        <p v-if="!events.length" class="muted">暂无可展示的复盘事件。</p>
      </details>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '../../../api.js'
import auth from '../../../composables/useAuth.js'

const data = ref(null)
const loading = ref(false)
const scanning = ref(false)
const loadError = ref('')
const scanNotice = ref('')
const scanWarning = ref(false)
const scanErrors = ref([])
const canWrite = auth.canWrite
const horizons = [5, 10, 20]
const configured = {
  '000001.SH': '上证指数', '399001.SZ': '深证成指', '399006.SZ': '创业板指',
  '000300.SH': '沪深300', '000688.SH': '科创50', '000016.SH': '上证50',
}
const detectorNames = {
  top_divergence: '顶背离', rally_fail_ma20: '反抽不过 MA20', shrinking_rally: '缩量反弹',
  bear_alignment: '空头排列', rsi6_extreme: 'RSI6 极端', macd_cross: 'MACD 交叉',
  ma_break_60: '跌破 MA60', vol_spike_drop: '放量下跌', bot_divergence: '底背离', bearish_engulfing: '高位吞没',
}
const detectorRules = {
  top_divergence: '价格创 20 日新高，DIF 和 RSI12 都低于此前最高价对应日。',
  rally_fail_ma20: '连续 10 个收盘价在各自的 MA20 下方，近 5 日涨超 1%，最近 3 个收盘价仍低于当日 MA20。',
  shrinking_rally: '近 5 日涨超 3%，当日量低于 20 日均量的 0.8 倍。',
  bear_alignment: '当日收盘价低于 MA20、MA20 又低于 MA60，而 3 日前同一关系不成立。',
  rsi6_extreme: 'RSI6 大于 90 且 5 日涨超 4%，或 RSI6 小于 10 且 5 日跌超 4%。',
  macd_cross: 'DIF 高于零且下穿 DEA，或 DIF 低于零且上穿 DEA。',
}
const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const market = computed(() => data.value?.market || {})
const indices = computed(() => data.value?.indices || {})
const scanSummary = computed(() => data.value?.scan_summary || {})
const visibleScanErrors = computed(() => scanErrors.value.length ? scanErrors.value : asList(scanSummary.value.errors))
const scanStatus = computed(() => ({
  success: '成功', partial: '部分完成', failed: '未成功', deferred: '尚未开始',
})[scanSummary.value.status] || '结果未确认')
const confirmedDay = computed(() => (
  ['ready', 'partial'].includes(market.value.status) && market.value.date ? market.value.date : null
))
const latest = computed(() => confirmedDay.value
  ? asList(data.value?.latest_signals).filter(s => s.date === confirmedDay.value) : [])
const marketStatus = computed(() => ({
  ready: '行情已确认', partial: '部分可用', unavailable: '不可用',
})[market.value.status] || '确认状态未知')
const marketReason = computed(() => {
  if (market.value.status === 'ready') return ''
  const reason = market.value.reason
  if (typeof reason === 'string' && /[\u3400-\u9fff]/.test(reason)) return reason
  return {
    partial: '部分指数未更新或缺少资料。下面保留可读记录，不推断整体市场方向。',
    unavailable: '未取得足以确认交易日期和市场状态的资料。',
  }[market.value.status] || '当前数据未提供可验证的市场日期与覆盖状态。'
})
const directionText = computed(() => market.value.status === 'ready'
  ? ({ up: '上行', down: '下行', mixed: '分化' })[market.value.direction] || '尚未确认' : '尚未确认')
const coverage = computed(() => Number.isInteger(market.value.available) && Number.isInteger(market.value.expected) && market.value.expected > 0
  ? market.value.available + ' / ' + market.value.expected + ' 个指数' : '尚未确认')
const latestEmpty = computed(() => {
  if (market.value.status === 'ready' && confirmedDay.value && Array.isArray(data.value?.latest_signals)
      && scanSummary.value.status === 'success' && scanSummary.value.expected_date === confirmedDay.value
      && scanSummary.value.detectors_complete === true && !scanWarning.value && !loadError.value) {
    return '该交易日没有可展示的新信号。'
  }
  return '尚不能确认该交易日有无新信号。历史记录仍可在下方查看。'
})
const indexCards = computed(() => Object.entries(configured).map(([code, name]) => ({
  ...indices.value[code], name: indices.value[code]?.name || name, code,
})))
const verdicts = computed(() => asList(data.value?.stats).filter(v => horizons.some(h => Number.isInteger(v['ntot' + h]))))
const events = computed(() => asList(data.value?.events))
const signals = computed(() => asList(data.value?.signals))
const active = computed(() => asList(data.value?.active))

function asList(value) { return Array.isArray(value) ? value : [] }
function validNum(v) { return typeof v === 'number' && Number.isFinite(v) }
function value(v) { return validNum(v) ? v : '—' }
function percent(v, sign = false) { return validNum(v) ? (sign && v > 0 ? '+' : '') + v + '%' : '—' }
function tone(v) { return !validNum(v) || v === 0 ? '' : v > 0 ? 'positive' : 'negative' }
function stamp(when) {
  // Naive timestamps cannot be converted to Beijing time without an origin timezone.
  if (typeof when !== 'string' || !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(when)) return '未知'
  const d = new Date(when)
  return Number.isFinite(d.getTime()) ? timeFormat.format(d) : '未知'
}
function detName(detector) { return detectorNames[detector] || detector || '检测器未知' }
function idxName(code) { return indices.value[code]?.name || configured[code] || code || '指数未知' }
function signalKey(s) { return s.id || [s.code, s.detector, s.date, s.direction, s.source].join(':') }
function signalDirection(dir) { return ({ bearish: '看空', bullish: '看多' })[dir] || '方向未知' }
function sourceName(source) {
  return ({
    confirmed_day: '交易日确认记录', legacy_same_day: '旧记录（日期相同，未核验）',
    legacy_retrospective: '旧记录（疑似补录）', legacy_unknown: '旧记录（来源不明）',
    legacy_backtest: '旧回测记录', backtest: '回测', live: '扫描记录（可能含补录）', observed: '当日观察', contemporaneous: '当日观察',
    backfill: '历史补录', retrospective: '历史补录', replay: '历史回放', mixed: '混合来源',
  })[source] || '来源未区分'
}
function firstRecord(s) { return s.created_at || s.first_recorded_at || s.recorded_at }
function freshnessLabel(idx) {
  if (!indices.value[idx.code] || (!idx.date && !validNum(idx.close))) return '无记录'
  if (!idx.date) return '日期未知'
  return ({ confirmed: '已确认', stale: '旧行情', unknown: '时效未知' })[idx.freshness] || '时效未知'
}
function maDistance(v) { return ({ above: 'MA60 上方', below: 'MA60 下方', equal: '持平 MA60' })[v] || '距 MA60 未知' }
function maSlope(v) { return ({ up: 'MA60 上行', down: 'MA60 下行', flat: 'MA60 持平' })[v] || 'MA60 方向未知' }
function latestEvidence(s) {
  const detail = s.evidence || s.detail
  if (typeof detail === 'string') return detail
  const metrics = {
    high: '本次高点', prev_high: '前次高点', dif_now: '本次 DIF', dif_prev: '前次 DIF', dif: 'DIF',
    rsi12_now: '本次 RSI12', rsi12_prev: '前次 RSI12', rsi6: 'RSI6',
    ret5: '5 日涨跌', ma20: 'MA20', ma60: 'MA60', vol_ratio: '成交量 / 20 日均量',
  }
  if (!detail || typeof detail !== 'object') return ''
  return Object.entries(metrics).filter(([key]) => validNum(detail[key]))
    .map(([key, label]) => label + ' ' + (key === 'ret5' ? percent(detail[key], true) : detail[key]))
    .join(' · ')
}
function signalRegime(s) {
  const r = s.regime
  if (!r) return ''
  return [
    r.close_vs_ma60 && maDistance(r.close_vs_ma60),
    r.ma60_slope && maSlope(r.ma60_slope),
    ({ above: 'MA250 上方', below: 'MA250 下方' })[r.close_vs_ma250],
  ].filter(Boolean).join(' · ')
}
function statsScope(v) {
  const state = ({ above: 'MA60 上方', below: 'MA60 下方', equal: '与 MA60 持平' })[v.regime]
  if (!state) return '市场状态口径未标明'
  return '样本状态：' + state + (v.ma60_slope ? ' · ' + maSlope(v.ma60_slope) : '') + ({ above: ' · MA250 上方', below: ' · MA250 下方' }[v.close_vs_ma250] || '')
}
function hitText(v, h) {
  const n = v['ntot' + h]
  const pct = v['hit' + h]
  if (!Number.isInteger(n) || n < 0) return validNum(pct) ? percent(pct) + '（样本数未知）' : '—'
  if (!n) return '0 个结算样本'
  const hit = v['nhit' + h]
  const verified = v['nverified' + h]
  const parts = [Number.isInteger(hit) && hit >= 0 && hit <= n ? hit + '/' + n : 'n=' + n]
  if (Number.isInteger(verified) && verified >= 0 && verified <= n) parts.push('已核验 ' + verified)
  return percent(pct) + '（' + parts.join('；') + '）'
}
function outcome(s, h) {
  const v = s.outcome?.['fwd' + h]
  return validNum(v) ? percent(v, true) : (s.outcome?.settled ? '未记录' : '待结算')
}
function related(event) {
  return [
    ...asList(event.warnings).map(s => ({ direction: 'bearish', ...s })),
    ...asList(event.noise).map(s => ({ direction: 'bullish', ...s })),
  ].sort((a, b) => String(a.date || '').localeCompare(String(b.date || '')))
}
function troughGap(days) {
  if (!Number.isInteger(days) || days < 0) return '距谷底未知'
  return days === 0 ? '谷底当日' : '距谷底 ' + days + ' 个自然日'
}
function errorItem(entry) {
  if (typeof entry === 'string') {
    const [id, reason] = entry.split(': ', 2)
    const localized = ({ latest_final_bar_before_expected_date: '日线尚未更新到待确认日期',
      TimeoutError: '行情请求超时', URLError: '行情来源暂不可用', HTTPError: '行情来源返回错误',
      ValueError: '行情缺失或格式异常' })[reason]
    return localized ? idxName(id) + '：' + localized : entry
  }
  if (!entry || typeof entry !== 'object') return '错误详情未记录'
  return [entry.code, entry.detector, entry.reason || entry.message].filter(x => typeof x === 'string').join(' · ') || '错误详情未记录'
}
function uiError(e) {
  return e?.name === 'AbortError' ? ' 请求超时，请稍后再试。' : (e?.message ? ' ' + e.message : '')
}
async function load() {
  if (loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const result = await api.indexSignals.list()
    if (!result || typeof result !== 'object' || Array.isArray(result)) throw new Error('响应格式异常。')
    data.value = result
  } catch (e) {
    loadError.value = uiError(e) || ' 请稍后再试。'
  } finally {
    loading.value = false
  }
}
async function scanNow() {
  if (!canWrite.value || scanning.value || loading.value) return
  scanning.value = true
  scanNotice.value = ''
  scanWarning.value = false
  scanErrors.value = []
  try {
    const result = await api.indexSignals.scan()
    scanErrors.value = asList(result?.errors)
    if (result?.status === 'busy') {
      scanWarning.value = true
      scanNotice.value = '已有扫描在运行，请稍后重试。'
      return
    }
    if (result?.status === 'up_to_date') {
      scanNotice.value = (result.expected_date || '上一交易日') + ' 已完整扫描，无需重复补扫。'
      await load()
      return
    }
    if (result?.ok === false && result?.status !== 'partial') {
      scanWarning.value = true
      scanNotice.value = '扫描未成功，已保留上次读到的数据。'
      await load()
      return
    }
    const failed = scanErrors.value.length
    const partial = result?.status === 'partial' || failed > 0
    scanWarning.value = partial
    const session = result?.expected_date ? result.expected_date + ' · ' : ''
    scanNotice.value = session + (partial ? '扫描部分完成' + (failed ? '（' + failed + ' 项失败）' : '') + '。' : '扫描完成。')
      + '新增信号 ' + value(result?.new_signals) + ' 条，结算 ' + value(result?.settled) + ' 条。'
    await load()
  } catch (e) {
    scanWarning.value = true
    scanNotice.value = '扫描未成功，已保留上次读到的数据。' + uiError(e)
  } finally {
    scanning.value = false
  }
}
onMounted(load)
</script>

<style scoped>
.index-signals { min-width: 0; color: #e2e8f0; }
.page-head, .section-head, .record-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: .55rem .8rem; }
.page-head, h1, .signal-card { margin: 0 0 .8rem; }
.page-head h1 { margin-top: .35rem; font-size: 1.4rem; }
.page-head p, .record p, .signal-card > p { margin: .4rem 0; }
.page-head p, .muted { color: #a5b4c8; line-height: 1.55; font-size: .82rem; }
.back { color: #93c5fd; font-size: .85rem; }
button { color: #e2e8f0; background: #334155; min-height: 2.4rem; }
button.primary { background: #1d4ed8; }
button:disabled { opacity: .65; cursor: wait; }
.notice, .signal-card { border: 1px solid #334155; background: #162338; border-radius: .65rem; padding: .8rem; overflow-wrap: anywhere; min-width: 0; }
.notice { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin-bottom: .7rem; }
.notice.warning { border-color: #a16207; color: #fde68a; }
.section-head { margin-bottom: .55rem; }
.section-head h2, summary { font-size: 1rem; font-weight: 650; }
.badge { font-size: .75rem; background: #334155; color: #e2e8f0; padding: .15rem .5rem; border-radius: 1rem; max-width: 100%; }
.badge.ready, .badge.confirmed { background: #14532d; color: #bbf7d0; }
.badge.partial, .badge.stale { background: #713f12; color: #fef3c7; }
.badge.unavailable { background: #7f1d1d; color: #fecaca; }
.badge.bullish, .positive { color: #fca5a5; }
.badge.bearish, .negative { color: #86efac; }
.facts, .index-grid, .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 11.5rem), 1fr)); gap: .55rem; }
.facts > div, .record { background: #0f1a2c; border-radius: .45rem; padding: .55rem .65rem; min-width: 0; }
.facts dt { font-size: .78rem; color: #a5b4c8; margin-bottom: .15rem; }
.facts dd { margin: 0; font-variant-numeric: tabular-nums; }
.index-grid, .stack { list-style: none; margin: 0; padding: 0; }
.stack:not(.stats-grid) { display: grid; gap: .4rem; }
.record .evidence { font-size: .88rem; line-height: 1.5; }
.record .quote { display: flex; align-items: baseline; flex-wrap: wrap; gap: .75rem; font-variant-numeric: tabular-nums; }
.record .quote strong { font-size: 1.18rem; }
.disclosure > summary, .nested > summary { cursor: pointer; padding: .15rem 0; line-height: 1.5; }
details[open] > summary { margin-bottom: .5rem; }
.nested { margin-top: .5rem; padding: .5rem; border: 1px solid #334155; border-radius: .4rem; }
.nested > summary { font-weight: 500; }
.failure-list { padding-left: 1.2rem; color: #fde68a; font-size: .82rem; line-height: 1.5; }
.metric-row { display: flex; flex-wrap: wrap; gap: .3rem .75rem; color: #d4dfed; font-size: .82rem; }
.rules { display: grid; gap: .55rem; }
.rules dt { font-size: .83rem; font-weight: 600; }
.rules dd { color: #a5b4c8; font-size: .8rem; line-height: 1.55; }
button:focus-visible, summary:focus-visible, .back:focus-visible { outline: 2px solid #93c5fd; outline-offset: 2px; }
@media (max-width: 520px) {
  .index-grid, .stats-grid, .facts { grid-template-columns: minmax(0, 1fr); }
  .page-head { align-items: flex-start; }
  .signal-card { padding: .65rem; }
}
</style>
