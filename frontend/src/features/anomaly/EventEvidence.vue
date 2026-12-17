<template>
  <div class="evidence">
    <div>
      <div class="legend">近 60 个交易日 · 价格与成交额 <span>收盘 ¥{{ fmt(stock.close) }}</span></div>
      <svg v-if="candles.length" viewBox="0 0 480 150" role="img" aria-label="按观察日价格调整的日 K 线与成交额">
        <path d="M0 7H480 M0 57H480 M0 107H480 M0 146H480" stroke="#27374c" />
        <g v-for="c in candles" :key="c.date" :fill="c.color" :stroke="c.color">
          <title>{{ c.text }}</title>
          <path :d="'M'+c.x+' '+c.high+'V'+c.low" />
          <rect :x="c.x-2" :y="c.top" width="4" :height="c.height" />
          <rect :x="c.x-2" :y="146-c.amount" width="4" :height="c.amount" opacity=".55" />
        </g>
      </svg>
      <div class="legend">前 20 日区间 ¥{{ fmt(stock.low20) }} – {{ fmt(stock.high20) }}
        <span>同行中位 {{ fmt(stock.peer, '%') }}</span>
      </div>
    </div>
    <div>
      <table>
        <thead><tr><th>指标</th><th>当日</th><th>中位</th><th>分位</th><th>稳健 Z</th><th>天数</th></tr></thead>
        <tbody>
          <tr v-for="m in metrics" :key="m.label">
            <td>{{ m.label }}</td><td>{{ fmt(m.value) }}</td><td>{{ fmt(m.median) }}</td>
            <td>{{ fmt(m.percentile, '%', 1) }}</td><td>{{ fmt(m.z) }}</td><td>{{ m.n }}</td>
          </tr>
        </tbody>
      </table>
      <p>比较窗口不含当日。涨跌和超额按绝对值排分位，Z 保留方向。样本不足或离散度为零时不计算 Z。</p>
      <p v-if="stock.recent?.length">近期同类
        <button v-for="r in stock.recent" :key="r.date" @click="$emit('jump', r.date)">{{ r.date }} {{ r.tags.join(' · ') }}</button>
      </p>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({ stock: { type: Object, required: true } })
defineEmits(['jump'])
const fmt = (n, suffix = '', digits = 2) => Number.isFinite(n) ? n.toFixed(digits) + suffix : '—'
const metrics = computed(() => Object.entries({
  price: '涨跌 %', excess: '超额 pp', amount: '成交亿', range: '振幅 %',
}).map(([key, label]) => ({ label, ...props.stock.metrics[key] })))

const candles = computed(() => {
  const bars = props.stock.bars || []
  const high = Math.max(...bars.map(b => b[2]))
  const low = Math.min(...bars.map(b => b[3]))
  const max = Math.max(...bars.map(b => b[5]), .000001)
  const y = v => 7 + 97 * (high - v) / (high - low || 1)
  return bars.map(([date, o, h, l, c, a], i) => ({
    date, x: (i + .5) * 480 / bars.length, high: y(h), low: y(l),
    top: y(Math.max(o, c)), height: Math.max(1, Math.abs(y(o) - y(c))),
    amount: 32 * a / max, color: c >= o ? '#fb8282' : '#34d399',
    text: `${date} 开 ${o} 高 ${h} 低 ${l} 收 ${c} 成交 ${a} 亿`,
  }))
})
</script>

<style scoped>
.evidence { display:grid; grid-template-columns: 44% 1fr; gap:24px; font-size:12px; color:#a6b6cc; line-height:1.7; }
.legend { display:flex; justify-content:space-between; flex-wrap:wrap; }
svg { display:block; width:100%; margin:5px 0; }
table { width:100%; text-align:right; border-collapse:collapse; font-variant-numeric:tabular-nums; }
th,td { padding:4px 0; border-bottom:1px solid #27374c; font-weight:400; }
td { color:#d5e2f2; }
td:first-child,th:first-child { text-align:left; }
p { margin-top:8px; }
button { color:#93c5fd; background:none; padding:3px; font-size:12px; }
@media(max-width:820px) { .evidence { grid-template-columns:1fr; gap:10px; } }
</style>
