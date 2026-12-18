<template>
  <section class="trend-panel" aria-labelledby="trend-heading">
    <header>
      <div>
        <h2 id="trend-heading">趋势初现</h2>
        <p>找的是横盘后刚走出方向，不是当天涨跌最大。{{ snapshot.eligible }} 只股票有足够数据可判断。</p>
      </div>
      <div class="filters">
        <select v-model="direction" aria-label="趋势方向">
          <option value="">全部方向</option><option value="up">向上初现</option><option value="down">向下初现</option>
        </select>
        <input v-model.trim="query" type="search" aria-label="搜索趋势股票" placeholder="名称 / 代码" />
      </div>
    </header>
    <div class="headings" aria-hidden="true">
      <span>股票 / 行业</span><span>最近 3 日</span><span>5 日</span><span>10 日</span>
    </div>
    <details v-for="row in visible.slice(0, limit)" :key="row.code">
      <summary :aria-label="row.name + ' · ' + label(row)">
        <span class="identity"><strong>{{ row.name }}</strong><small>{{ row.code }} · {{ row.sector || '行业未知' }}</small></span>
        <span :class="row.direction"><strong>{{ label(row) }}</strong><small>3 日 {{ pct(row.return3) }}</small></span>
        <span><small class="mobile">5 日</small>{{ pct(row.return5) }}</span>
        <span><small class="mobile">10 日</small>{{ pct(row.return10) }}</span>
      </summary>
      <div class="evidence">
        <p><b>之前较平静</b> · {{ day(row.quiet_start) }} 至 {{ day(row.quiet_end) }}，10 日累计 {{ pct(row.quiet_return) }}，日波动中位数为自身历史基准的 {{ (100 * row.quiet_ratio).toFixed(0) }}%。</p>
        <div>
          <p><b>最近在形成方向</b> · {{ row.aligned }}/3 日同向，最大一天占总波动 {{ (100 * row.concentration).toFixed(0) }}%。</p>
          <ul class="daily" aria-label="最近三个交易日的涨跌">
            <li v-for="session in row.daily" :key="session.date">
              <small>{{ day(session.date) }}</small>
              <strong :class="{ up: session.change > 0, down: session.change < 0 }">{{ pct(session.change) }}</strong>
            </li>
          </ul>
          <p v-if="Number.isFinite(row.amount_ratio)">近 3 日成交额中位数为平静期的 {{ row.amount_ratio.toFixed(2) }} 倍（仅供参考）。</p>
        </div>
        <slot :row="row" />
      </div>
    </details>
    <p v-if="!visible.length" class="empty">{{ snapshot.rows.length ? '没有符合筛选的股票' : snapshot.eligible ? '本次没有符合条件的趋势初现' : '可判定的历史行情不足' }}</p>
    <button v-if="limit < visible.length" class="more" @click="limit += 40">显示更多</button>
    <details class="method">
      <summary>如何判断？</summary>
      <p>只用截至观察日的收盘日线。先验证此前 10 个交易日相对个股自身较平静，再看近 3 日是否温和、同向推进且非单日主导。连续急涨急跌不列为趋势初现。按平静程度和路径一致性排序，不按涨跌幅排名。5 日、10 日涨跌，以及成交额仅作背景。这不是涨跌预测。</p>
    </details>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({ snapshot: { type: Object, required: true } })
const direction = ref('')
const query = ref('')
const limit = ref(40)
watch([direction, query], () => { limit.value = 40 })
const visible = computed(() => props.snapshot.rows.filter(row =>
  (!direction.value || row.direction === direction.value) &&
  (row.name + row.code).toLowerCase().includes(query.value.toLowerCase())))
const label = row => row.direction === 'up' ? '向上初现' : '向下初现'
const day = value => value.slice(4, 6) + '/' + value.slice(6)
const pct = value => Number.isFinite(value) ? (value > 0 ? '+' : '') + value.toFixed(2) + '%' : '—'
</script>

<style scoped>
.trend-panel { border:1px solid var(--edge); border-radius:12px; background:#111c2e; margin-top:14px; padding-bottom:6px; }
header { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; padding:14px 16px; }
h2 { font-size:16px; margin:0; }
p,small,.headings { color:var(--muted); }
p { line-height:1.65; margin:4px 0; }
.filters { display:flex; flex-wrap:wrap; gap:6px; }
select,input,.more { color:#c5d4e8; background:#101b2d; border:1px solid #33455d; padding:7px 10px; font-size:13px; }
input { width:120px; }
.headings,details:not(.method) > summary { display:grid; grid-template-columns:1.5fr 1fr .65fr .65fr; align-items:center; gap:10px; padding:11px 16px; }
.headings { background:#0d1728; font-size:12px; }
details:not(.method) { border-top:1px solid var(--edge); }
summary { cursor:pointer; }
details:not(.method) > summary:hover,details[open]:not(.method) > summary { background:#182b43; }
summary small { display:block; margin-top:4px; }
summary small.mobile { display:none; }
.up { color:#ff9494; }
.down { color:#55dbb0; }
.evidence { display:grid; gap:6px; padding:10px 16px 16px; background:#0e192a; }
.evidence b { color:#dce8f8; }
.daily { list-style:none; padding:0; display:flex; gap:8px; flex-wrap:wrap; margin:8px 0; }
.daily li { background:#182b43; border-radius:6px; padding:6px 10px; display:grid; gap:3px; }
.empty { text-align:center; padding:22px 10px; }
.more { display:block; margin:12px auto; }
.method { padding:8px 16px; color:#99bce3; }
@media(max-width:600px) {
  .headings { display:none; }
  details:not(.method) > summary { grid-template-columns:1fr 1fr 1fr; font-size:12px; gap:7px; }
  .identity { grid-column:1 / -1; }
  details:not(.method) > summary small.mobile { display:block; margin:0 0 3px; }
}
</style>
