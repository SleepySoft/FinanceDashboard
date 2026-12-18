<template>
  <div class="board">
    <header>
      <div>
        <h1>{{ showTrend ? '趋势初现' : '异动观察' }}</h1>
        <p>收盘日线 · 全市场扫描</p>
      </div>
      <div class="tools">
        <select aria-label="扫描记录" v-model="chosen" @change="loadDay">
          <option v-if="!chosen" value="">暂无记录</option>
          <optgroup v-for="group in archives" :key="group.key" :label="group.label">
            <option v-for="day in group.days" :key="day" :value="group.key + day">
              {{ day }}{{ group.key === 'old:' ? ' · 旧版' : '' }}
            </option>
          </optgroup>
        </select>
        <button @click="refresh(true)">最新记录</button>
        <button v-if="canWrite" class="primary" :disabled="busy" @click="scan()">扫描最新</button>
      </div>
    </header>
    <nav class="tools modes" aria-label="观察方式">
      <button :aria-pressed="showTrend" @click="router.push('/trends')">趋势初现</button>
      <button :aria-pressed="!showTrend" @click="router.push('/anomalies')">单日异动</button>
    </nav>
    <div v-if="canWrite" class="manual">
      <details>
        <summary>按日期扫描</summary>
        <input type="date" v-model="target" aria-label="指定交易日" />
        <button :disabled="busy || !target" @click="scan(target)">扫描该日</button>
        <small>今天的日线须北京时间 16:10 后扫描，往期日线随时可扫。首次需下载 121 个交易日，离开本页仍会继续。</small>
      </details>
      <span v-if="busy || notice" role="status">{{ busy ? progress || '准备扫描…' : notice }}</span>
    </div>
    <div v-if="error" class="alert" role="alert">{{ error }} <button @click="refresh()">重新加载</button></div>
    <p v-if="unavailable.length" class="alert">{{ unavailable.join('、') }}数据不可用，个人筛选和数量可能不完整。</p>
    <p v-if="loading || initializing" class="empty">读取扫描记录…</p>
    <section v-else-if="!record" class="panel empty">
      {{ showTrend ? '还没有生成「趋势初现」记录。' : '暂无扫描记录。' }}
      {{ !error && canWrite ? '点「扫描最新」扫描最近已收盘的交易日。' : !error ? '等待管理员完成首次扫描。' : '' }}
    </section>
    <template v-else>
      <section v-if="showTrend && !record.trend" class="panel empty">
        <p>本档案没有「趋势初现」结果，不代表没有符合条件的股票。</p>
        <p v-if="canWrite">点「扫描最新」扫描最近已收盘的交易日，也可用「按日期扫描」重扫此日。</p>
        <p v-else>等待管理员用新版完成扫描。</p>
      </section>
      <TrendBoard v-else-if="showTrend" :key="record.date" :snapshot="record.trend">
        <template #default="{ row }">
          <div class="tools">
            <router-link v-if="tracked.has(row.code)" :to="'/stock/' + row.code">查看个股 →</router-link>
            <button v-else-if="canWrite" :disabled="!!adding" @click="add(row.code)">加入看板</button>
            <span v-else>尚未加入看板</span>
          </div>
        </template>
      </TrendBoard>
      <template v-else>
      <div v-if="legacy" class="alert">
        旧版档案 · {{ record.date }} · 仅展示历史入选记录与当时信号。旧评分和板块均值不参与新统计。
      </div>
      <template v-else>
        <section class="panel counts">
          <div v-for="[label, value] in counts" :key="label"><span>{{ label }}</span><b>{{ value }}</b></div>
        </section>
        <details class="method">
          <summary>判断依据 · {{ record.start }} 至 {{ record.date }} · Tushare 日线</summary>
          <p>行情覆盖为当日有效日线数。pp 表示百分点。比较前 120 个交易日，至少需要 100 个有效样本。分位是历史中严格低于当日的比例。稳健 Z =（当日值 − 历史中位数）÷（1.4826 × 中位绝对偏差）。</p>
          <p>异常涨跌、独立强弱需绝对值分位 ≥ 99%、|Z| ≥ 3.5 且幅度 ≥ 2 个百分点。独立强弱使用个股涨跌减去至少 5 家其他同行的中位涨跌。同行可比数要求超额 Z 可计算。波动扩张需振幅分位 ≥ 99% 且 Z ≥ 3.5。</p>
          <p>异常放量按成交额分位 ≥ 99% 且至少为历史中位数的 2 倍识别。收盘越过此前 20 根日线的高低点为放量突破或跌破，其余涨跌不超过 1% 为放量滞涨。K 线按观察日价格调整。</p>
          <p>行业共振使用全部当日有效同行，至少 10 家，方向一致率 ≥ 75%，行业中位涨跌绝对值 ≥ 1% 且分位 ≥ 97.5%。行业采用扫描时的股票名录，历史补扫可能有偏差。</p>
        </details>
        <section v-if="record.sectors.length" class="sectors">
          <h2>行业共振 <small>同向家数 / 有效家数 · 中位涨跌</small></h2>
          <div class="tools">
            <button v-for="s in record.sectors" :key="s.sector" :aria-pressed="sector === s.sector"
              @click="sector = sector === s.sector ? '' : s.sector">
              {{ s.sector }} · {{ s.aligned }}/{{ s.count }} · <span :class="tone(s.median)">{{ signed(s.median) }}</span>
            </button>
          </div>
        </section>
      </template>

      <section class="panel">
        <div class="filters">
          <div class="tools">
            <button v-for="(label, key) in scopes" :key="key" :aria-pressed="scope === key" @click="scope = key">{{ label }}</button>
          </div>
          <div class="tools">
            <select v-if="!legacy" v-model="tag" aria-label="事件类型">
              <option value="">全部事件</option>
              <option v-for="t in tags" :key="t">{{ t }}</option>
            </select>
            <select v-model="sector" aria-label="行业">
              <option value="">全部行业</option>
              <option v-for="s in sectors" :key="s">{{ s }}</option>
            </select>
            <input v-model.trim="query" type="search" placeholder="名称 / 代码" aria-label="搜索股票" />
          </div>
        </div>
        <div class="sort">
          <span>个股记录 · {{ filtered.length }} 只</span>
          <select v-model="sort" aria-label="排序">
            <option value="mine">持仓和关注优先</option>
            <option v-if="!legacy" value="excess">行业超额绝对值</option>
            <option value="change_pct">涨跌幅绝对值</option>
            <option v-if="!legacy" value="amount_ratio">成交额倍数</option>
          </select>
        </div>
        <div v-if="filtered.length" class="line headings">
          <span>股票 / 行业</span><span>{{ legacy ? '历史信号' : '事件' }}</span><span>涨跌幅</span>
          <span>{{ legacy ? '振幅' : '行业超额' }}</span><span>{{ legacy ? '旧量比' : '成交额分位' }}</span>
        </div>
        <article v-for="stock in filtered.slice(0, limit)" :key="stock.code">
          <button class="line stock" :aria-expanded="expanded === stock.code" @click="expanded = expanded === stock.code ? '' : stock.code">
            <span class="identity"><strong>{{ stock.name }}</strong>
              <em v-if="held.has(stock.code)">持仓</em><em v-else-if="watched.has(stock.code)">关注</em>
              <small>{{ stock.code }} · {{ stock.sector || '行业未知' }}</small>
            </span>
            <span class="tags">
              <span v-for="t in labels(stock)" :key="t" :class="['chip', tagTone(t)]">{{ t }}</span>
            </span>
            <span :class="tone(stock.change_pct)">{{ signed(stock.change_pct) }}</span>
            <span :class="legacy ? '' : tone(stock.excess)"><small>{{ legacy ? '振幅' : '超额' }}</small>{{ legacy ? fmt(stock.amplitude, '%') : signed(stock.excess, ' pp') }}</span>
            <span><small>{{ legacy ? '量比' : '额分位' }}</small>{{ legacy ? fmt(stock.vol_ratio, '×') : fmt(stock.metrics.amount.percentile, '%', 1) }}</span>
          </button>
          <div v-if="expanded === stock.code" class="detail">
            <EventEvidence v-if="!legacy" :stock="stock" @jump="jump($event, stock.code)" />
            <div class="tools">
              <router-link v-if="tracked.has(stock.code)" :to="'/stock/' + stock.code">查看个股 →</router-link>
              <button v-else-if="canWrite" :disabled="!!adding" @click="add(stock.code)">加入看板</button>
              <span v-else>尚未加入看板</span>
              <span v-if="!legacy">成交额为中位数的 {{ fmt(stock.amount_ratio, ' 倍') }}</span>
            </div>
          </div>
        </article>
        <div class="empty" v-if="!filtered.length">
          {{ record.stocks.length ? '没有符合筛选的股票' : '本次扫描未发现个股事件' }}
          <button v-if="record.stocks.length" @click="reset">清除筛选</button>
        </div>
        <button v-if="limit < filtered.length" class="more" @click="limit += 60">显示更多</button>
      </section>
      <details v-if="!legacy" class="panel study">
        <summary>历史事件表现 · 前 120 个交易日内有 {{ record.study_days }} 日扫描记录</summary>
        <p>按事件次日起的个股累计收益减去每日同行中位收益的累计值，单位为百分点。括号内为正超额占比和有效样本数。窗口不完整的样本跳过。同股重复事件可能重叠，结果仅供描述。</p>
        <div v-if="record.study?.length" class="scroll">
          <table>
            <thead><tr><th>事件</th><th v-for="n in periods" :key="n">{{ n }} 日平均超额</th></tr></thead>
            <tbody><tr v-for="row in record.study" :key="row.tag">
              <td>{{ row.tag }}</td><td v-for="n in periods" :key="n">{{ outcome(row, n) }}</td>
            </tr></tbody>
          </table>
        </div>
        <p v-else>暂无已走完观察期的同版本样本。</p>
      </details>
      </template>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../../api.js'
import auth from '../../../composables/useAuth.js'
import { usePersistentRef, useScrollRestore } from '../../../composables/useSession.js'
import EventEvidence from '../EventEvidence.vue'
import TrendBoard from '../TrendBoard.vue'

const canWrite = auth.canWrite
const persist = (key, initial = '') => usePersistentRef('observation:' + key, initial)
const chosen = persist('date')
const route = useRoute()
const router = useRouter()
const scope = persist('scope', 'all')
const sort = persist('sort', 'mine')
const tag = persist('tag')
const sector = persist('sector')
const query = persist('query')
const expanded = persist('expanded')
const limit = persist('limit', 60)
const { restore } = useScrollRestore('anomaly:scroll')
const scopes = { all: '全市场', tracked: '看板', held: '持仓', watched: '关注' }
const periods = [1, 5, 20]
const archives = ref([])
const record = ref(null)
const target = ref('')
const pending = persist('pending', false)
const tracked = ref(new Set())
const watched = ref(new Set())
const held = ref(new Set())
const adding = ref('')
const initializing = ref(true)
const loading = ref(true)
const error = ref('')
const progress = ref('')
const busy = ref(false)
const notice = ref('')
const unavailable = ref([])
const showTrend = computed(() => route.meta.observation === 'trend')
const legacy = computed(() => record.value?.version === 1)
const stocks = computed(() => record.value?.stocks || [])
const tags = computed(() => [...new Set(stocks.value.flatMap(s => s.tags || []))])
const sectors = computed(() => [...new Set([...stocks.value.map(s => s.sector),
  ...(record.value?.sectors || []).map(s => s.sector)].filter(Boolean))].sort((a,b) => a.localeCompare(b, 'zh')))
const counts = computed(() => [
  ['行情覆盖', record.value.total], ['历史有效', record.value.valid], ['同行可比', record.value.comparable],
  ['异动股票', stocks.value.length], ['持仓 / 关注', stocks.value.filter(s => held.value.has(s.code) || watched.value.has(s.code)).length],
])
const priority = s => held.value.has(s.code) ? 2 : watched.value.has(s.code) ? 1 : 0
const filtered = computed(() => {
  const group = { tracked, held, watched }[scope.value]?.value
  const key = sort.value === 'mine' ? (legacy.value ? 'change_pct' : 'excess') : sort.value
  return stocks.value.filter(s => (!group || group.has(s.code))
    && (!tag.value || legacy.value || s.tags.includes(tag.value))
    && (!sector.value || sector.value === s.sector)
    && (s.name + s.code).toLowerCase().includes(query.value.toLowerCase()))
    .sort((a, b) => (sort.value === 'mine' && priority(b) - priority(a)) ||
      Math.abs(b[key] ?? 0) - Math.abs(a[key] ?? 0))
})
watch([scope, tag, sector, query, sort], () => { limit.value = 60 })
const labels = s => legacy.value ? (s.signals || []).map(sig => sig.desc) : s.tags
const tone = n => n > 0 ? 'up' : n < 0 ? 'down' : ''
const tagTone = t => /走强|上涨|突破/.test(t) ? 'up' : /走弱|下跌|跌破/.test(t) ? 'down' : ''
const fmt = (n, unit, d = 2) => Number.isFinite(n) ? n.toFixed(d) + unit : '—'
const signed = (n, unit = '%') => (n > 0 ? '+' : '') + fmt(n, unit)
function outcome(row, n) {
  const p = row.periods.find(item => item.days === n)
  return p ? signed(p.mean, '') + ' (' + fmt(p.positive, '%', 0) + ' · ' + p.n + ')' : '—'
}
function reset() {
  scope.value = 'all'
  tag.value = sector.value = query.value = ''
}
let request = 0
async function loadDay() {
  const id = ++request
  loading.value = true
  error.value = ''
  try {
    const day = chosen.value.split(':')[1]
    const data = day ? await api.anomalies.getByDate(day, chosen.value.startsWith('old:')) : null
    if (id !== request) return
    record.value = data
    if (!tags.value.includes(tag.value)) tag.value = ''
    if (!sectors.value.includes(sector.value)) sector.value = ''
    if (legacy.value && !['mine', 'change_pct'].includes(sort.value)) sort.value = 'mine'
  } catch (e) {
    if (id === request) { error.value = e.message; record.value = null }
  } finally {
    if (id === request) loading.value = false
  }
}
async function refresh(latest = false, day = '') {
  try {
    const data = await api.anomalies.listDates()
    archives.value = [
      { label: '日频观察', key: 'day:', days: data.current },
      { label: '旧版档案', key: 'old:', days: data.legacy },
    ].filter(g => g.days.length)
    const options = archives.value.flatMap(g => g.days.map(d => g.key + d))
    if (day) chosen.value = 'day:' + day
    if (latest || !options.includes(chosen.value)) chosen.value = options[0] || ''
    await loadDay()
  } catch (e) { loading.value = false; error.value = e.message }
}
async function jump(day, code) {
  reset()
  chosen.value = 'day:' + day
  query.value = code
  await loadDay()
}
async function add(code) {
  adding.value = code
  try {
    await api.anomalies.addToDashboard(code, chosen.value.slice(4), legacy.value)
    tracked.value.add(code)
  } catch (e) { error.value = e.message }
  finally { adding.value = '' }
}
let timer
let disposed = false
let scanGeneration = 0
async function status(initial = false, generation = scanGeneration) {
  if (disposed || generation !== scanGeneration) return
  const state = await api.anomalies.status()
  if (disposed || generation !== scanGeneration) return
  progress.value = state.message
  busy.value = state.running
  if (state.running) {
    timer = setTimeout(() => status(false, generation).catch(e => fail(e, generation)), 2500)
  } else if (state.error) {
    pending.value = false
    error.value = state.error
  } else if (state.result && (!initial || pending.value)) {
    pending.value = false
    notice.value = state.result.date + ' · 扫描完成'
    reset()
    await refresh(false, state.result.date)
  }
}
function fail(e, generation) {
  if (disposed || generation !== scanGeneration) return
  error.value = e.message
  pending.value = false
  busy.value = false
}
async function scan(day) {
  const generation = ++scanGeneration
  error.value = notice.value = progress.value = ''
  pending.value = false
  busy.value = true
  try {
    clearTimeout(timer)
    await api.anomalies.scan(day)
    if (disposed || generation !== scanGeneration) return
    pending.value = true
    await status(false, generation)
  } catch (e) { fail(e, generation) }
}
onMounted(async () => {
  await Promise.all([refresh(), api.dashboard.get().then(data => {
    tracked.value = new Set(data.stocks.map(s => s.code))
    watched.value = new Set(data.stocks.filter(s => s.watchlist).map(s => s.code))
  }).catch(() => { unavailable.value.push('看板') }),
  api.holdings.list().then(data => {
    held.value = new Set(data.filter(h => h.quantity > 0).map(h => h.code))
  }).catch(() => { unavailable.value.push('持仓') })])
  initializing.value = false
  if (!disposed && !busy.value && canWrite.value) {
    const generation = scanGeneration
    await status(true, generation).catch(e => fail(e, generation))
  }
  await nextTick()
  restore()
})
onUnmounted(() => { disposed = true; clearTimeout(timer) })
</script>
<style scoped>
.board { --edge:#26364c; --muted:#99abc2; font-size:13px; font-variant-numeric:tabular-nums; padding:10px 0 36px; }
header,.tools,.filters,.sort,.manual { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
header,.filters,.sort,.manual { justify-content:space-between; }
h1 { font-size:23px; letter-spacing:.05em; }
h2 { font-size:15px; margin-bottom:10px; }
p,small,.manual,.method,.sort,.detail { color:var(--muted); }
p { margin-top:6px; line-height:1.7; }
small { font-size:12px; font-weight:400; }
h2 small { margin-left:8px; }
button:not(.primary),select,input { color:#c5d4e8; background:#101b2d; border:1px solid #33455d; padding:7px 11px; font-size:13px; }
button:not(.primary):hover,button[aria-pressed=true] { border-color:#4074ad; color:#9dccff; background:#193452; }
button.primary { background:#2868c4; }
input[type=search] { width:142px; }
.modes { margin:14px 0; }
.manual,.method { margin:10px 0; font-size:12px; }
summary { color:#99bce3; cursor:pointer; padding:5px 0; }
.manual small { margin-left:8px; }
.alert { border:1px solid #634b2c; color:#f6c777; background:#292219; padding:10px 14px; border-radius:8px; line-height:1.6; margin-top:12px; }
.panel { background:#111c2e; border:1px solid var(--edge); border-radius:12px; margin-top:14px; }
.counts { display:grid; grid-template-columns:repeat(5,1fr); padding:16px 0; }
.counts div { padding:0 18px; display:grid; gap:6px; color:var(--muted); }
.counts div + div { border-left:1px solid var(--edge); }
.counts b { font-size:23px; color:#e3ecfa; }
.counts div:nth-last-child(-n+2) b { color:#86c3ff; }
.sectors { margin:18px 0; }
.filters { padding:14px 16px 8px; }
.sort { padding:0 16px 8px; font-size:12px; }
.sort select { color:#a3bad6; border:none; background:#111c2e; }
.line { display:grid; grid-template-columns: minmax(148px,1.25fr) 2.5fr .85fr 1fr 1fr; gap:10px; align-items:center; text-align:right; }
.line > :nth-child(-n+2) { text-align:left; }
.headings { color:var(--muted); background:#0d1728; padding:9px 16px; font-size:12px; }
article { border-top:1px solid var(--edge); }
button.stock { width:100%; border:0; border-radius:0; padding:13px 16px; color:#dce8f8; background:transparent; }
button.stock:hover,button.stock[aria-expanded=true] { background:#182b43; }
.stock strong { font-size:14px; }
.stock small { color:var(--muted); }
.identity small { display:block; margin-top:5px; }
.stock > span:not(.identity) small { display:none; }
em { font-style:normal; font-size:11px; margin-left:6px; color:#f5cb7e; }
.tags { display:flex; flex-wrap:wrap; gap:5px; }
.chip { font-size:12px; color:#9cc9ff; background:#203554; padding:4px 7px; border-radius:5px; }
.up { color:#ff9494; }
.down { color:#55dbb0; }
.chip.up { background:#402836; }
.chip.down { background:#123835; }
.detail { padding:16px; background:#0e192a; border-top:1px solid var(--edge); }
.detail .tools { justify-content:space-between; margin-top:12px; }
a { color:#92c3ff; text-decoration:none; }
.empty { padding:35px 12px; text-align:center; color:var(--muted); }
.more { display:block; margin:14px auto; }
.study { padding:12px 16px; }
.scroll { overflow-x:auto; }
table { border-collapse:collapse; width:100%; white-space:nowrap; }
th,td { padding:10px 6px; text-align:right; border-bottom:1px solid var(--edge); }
th:first-child,td:first-child { text-align:left; }
@media(max-width:720px) {
  header { gap:12px; }
  h1 { font-size:20px; }
  .board { padding-top:0; }
  .tools { gap:5px; }
  .tools button,.tools select,.tools input { padding:8px; font-size:12px; min-width:0; }
  .counts { padding:12px 0; }
  .counts div { padding:0 2px; text-align:center; font-size:11px; }
  .counts b { font-size:17px; }
  .filters,.sort,.detail { padding:10px; }
  .filters .tools { width:100%; }
  .filters .tools > * { flex:auto; }
  .filters input[type=search] { width:94px; }
  .sort { padding-top:0; }
  .headings { display:none; }
  button.stock { padding:12px 10px; grid-template-columns:1fr 1fr 1fr; gap:10px 4px; font-size:12px; }
  .identity { grid-column:1 / 4; }
  .identity small { float:right; margin:2px 0; font-size:11px; }
  .tags { grid-column:1 / 4; }
  .stock > span:not(.identity) small { display:inline; margin-right:3px; font-size:10px; }
  .stock > :nth-child(3) { text-align:left; }
  .stock > :nth-child(4) { text-align:center; }
  .manual small { display:block; margin:6px 0; }
}
</style>
