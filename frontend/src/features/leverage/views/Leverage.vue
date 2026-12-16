<template>
  <div class="leverage">
    <div class="nav">
      <router-link to="/" class="logo">← 返回看板</router-link>
    </div>

    <h1 class="page-title">杠杆资金</h1>
    <p class="page-subtitle">两融(融资融券) + 股票质押。平均维持担保比例是全市场杠杆账户的"平均血量"，质押比例是公司股东的"抵押水位"。强平没有公开日频数据——这里用可观测的代理指标拼出压力全景。</p>

    <div v-if="loading" class="card muted">加载中...</div>
    <div v-else-if="error" class="card error">{{ error }}</div>

    <template v-else>
      <!-- ① 压力状态卡 -->
      <div class="card verdict-card" :class="pressure.level">
        <div class="verdict-headline">
          <span class="level-badge" :class="pressure.level">{{ levelText(pressure.level) }}</span>
          <span class="verdict-text">
            平均维持担保比例 <b>{{ pressure.guarantee_ratio }}%</b>
            · 距观察线({{ pressure.guarantee_watch_line }}%)余 {{ pressure.margin_to_watch }}pt
            · 距危险线({{ pressure.guarantee_danger_line }}%)余 {{ pressure.margin_to_danger }}pt
          </span>
        </div>
        <div class="verdict-detail">
          <div class="v-item">融资余额 <b>{{ fmt(pressure.rz_ye) }}</b> 亿元（20日 {{ signed(pressure.rz_chg_20d_pct) }}%）</div>
          <div class="v-item">担保物总价值 <b>{{ fmt(pressure.collateral_value) }}</b> 亿元</div>
          <div class="v-item">有负债投资者 <b>{{ fmt(pressure.inv_liab) }}</b> 户</div>
          <div class="v-item">担保比例历史分位 <b>{{ pressure.guarantee_pctile_full_history }}%</b>（2012 年以来）</div>
        </div>
        <div class="controls-row">
          <button v-if="canWrite" class="primary" @click="scanNow" :disabled="scanning">{{ scanning ? '采集中...' : '立即采集' }}</button>
          <span class="muted">两融数据 T+1（交易所晚间报送）· 上次更新 {{ fmtTime(marginUpdatedAt) }}</span>
          <span v-if="scanMsg" class="scan-msg">{{ scanMsg }}</span>
        </div>
      </div>

      <!-- ② 主图: 融资余额 + 担保比例 双轴 -->
      <div class="card">
        <h3>融资余额 × 平均维持担保比例
          <span class="muted">{{ marginChartRange }} · 蓝柱=融资余额(左轴,万亿) · 棕线=担保比例%(右轴) · 虚线=观察线/危险线 · 竖线=政策事件</span>
        </h3>
        <div class="chart-range">
          <button v-for="r in [['2026', '2026年'], ['2025-06', '近18个月'], ['2024-01', '2024至今']]" :key="r[0]"
                  class="chip-btn" :class="{ on: chartSince === r[0] }" @click="chartSince = r[0]">{{ r[1] }}</button>
        </div>
        <svg v-if="chartRows.length" class="dual-chart" :viewBox="`0 0 ${CW} ${CH}`" preserveAspectRatio="xMidYMid meet">
          <!-- 危险区底色 -->
          <rect :x="padL" :y="padT" :width="CW-padL-padR" :height="yRatio(240) - padT" fill="rgba(220,38,38,0.07)" />
          <!-- 横向网格线 + 双轴刻度 -->
          <g v-for="(t, i) in yTicks" :key="'y'+i">
            <line :x1="padL" :x2="CW-padR" :y1="t.y" :y2="t.y" stroke="rgba(148,163,184,0.12)" stroke-width="1" />
            <text :x="padL-6" :y="t.y+3" class="axis-label" text-anchor="end">{{ t.leftLabel }}</text>
            <text :x="CW-padR+6" :y="t.y+3" class="axis-label" text-anchor="start">{{ t.rightLabel }}</text>
          </g>
          <!-- 轴框 -->
          <line :x1="padL" :x2="padL" :y1="padT" :y2="CH-padB" stroke="#334155" stroke-width="1" />
          <line :x1="padL" :x2="CW-padR" :y1="CH-padB" :y2="CH-padB" stroke="#334155" stroke-width="1" />
          <!-- 观察线/危险线 -->
          <line :x1="padL" :x2="CW-padR" :y1="yRatio(250)" :y2="yRatio(250)" stroke="#d97706" stroke-dasharray="5 4" stroke-width="1" />
          <line :x1="padL" :x2="CW-padR" :y1="yRatio(240)" :y2="yRatio(240)" stroke="#dc2626" stroke-dasharray="5 4" stroke-width="1" />
          <text :x="CW-padR-5" :y="yRatio(250)-3" class="axis-label warn" text-anchor="end">观察 250</text>
          <text :x="CW-padR-5" :y="yRatio(240)+9" class="axis-label danger" text-anchor="end">危险 240</text>
          <!-- 融资余额柱(左轴) -->
          <g>
            <rect v-for="(r, i) in chartRows" :key="'b'+i"
                  :x="xPos(i) - barW/2" :y="yBar(r.rz_ye)" :width="barW" :height="Math.max(0, CH-padB - yBar(r.rz_ye))"
                  fill="rgba(96,165,250,0.45)" />
          </g>
          <!-- 担保比例线(右轴) -->
          <polyline :points="chartRows.map((r,i) => `${xPos(i)},${yRatio(r.guarantee_ratio)}`).join(' ')"
                    fill="none" stroke="#b45309" stroke-width="1.6" />
          <!-- 事件竖线 -->
          <g v-for="e in visibleEvents" :key="e.date">
            <line :x1="xDate(e.date)" :x2="xDate(e.date)" :y1="padT" :y2="CH-padB" :stroke="e.level === 'alert' ? '#dc2626' : '#64748b'" stroke-dasharray="2 3" stroke-width="1" />
            <text :x="xDate(e.date)" :y="padT - 4" class="event-label" text-anchor="middle">{{ shortTitle(e.title) }}</text>
          </g>
          <!-- X 轴时间标签 -->
          <text v-for="t in xTicks" :key="t.label" :x="t.x" :y="CH-6" class="axis-label" text-anchor="middle">{{ t.label }}</text>
          <!-- 最新值标注 -->
          <circle :cx="xPos(chartRows.length-1)" :cy="yRatio(lastRow.guarantee_ratio)" r="3" fill="#b45309" />
          <text :x="xPos(chartRows.length-1)" :y="yRatio(lastRow.guarantee_ratio) - 6" class="latest-label" text-anchor="end">{{ lastRow.guarantee_ratio }}% ({{ lastRow.date }})</text>
        </svg>
      </div>

      <!-- ②.5 杠杆计算器 -->
      <div class="card">
        <h3>杠杆计算器
          <span class="muted">三个率的分工：保证金比例管开仓能借多少，担保比例管 ongoing 生死。每块下面是它的算法。拖滑块。</span>
        </h3>
        <div class="calc-grid">
          <div class="calc-controls">
            <label class="calc-field">
              <span>自有资金<b>{{ calcE0 }} 万</b></span>
              <input type="range" v-model.number="calcE0" min="10" max="500" step="10" />
            </label>
            <label class="calc-field">
              <span>保证金比例<b>{{ calcM }}%</b>
                <button type="button" class="calc-chip" @click="calcM = 80">80%</button>
                <button type="button" class="calc-chip" @click="calcM = 100">100%</button>
                <button type="button" class="calc-chip" @click="calcM = 200">200%</button>
              </span>
              <input type="range" v-model.number="calcM" min="30" max="300" step="5" />
            </label>
            <label class="calc-field">
              <span>平仓线<b>{{ calcR }}%</b></span>
              <input type="range" v-model.number="calcR" min="110" max="150" step="5" />
            </label>
            <label class="calc-field">
              <span>买入后跌幅<b>{{ calcD }}%</b></span>
              <input type="range" v-model.number="calcD" min="0" max="60" step="1" />
            </label>
          </div>
          <div class="calc-side">
            <div class="stat-grid calc-stats">
              <div class="stat"><div class="stat-name">总钱数(总资产)</div><div class="stat-val">{{ calcA.toFixed(0) }}<span class="small">万</span></div><div class="stat-formula">(自有{{ calcE0 }}+借{{ calcB.toFixed(0) }})×(1−跌幅{{ calcD }}%)</div></div>
              <div class="stat"><div class="stat-name">借的钱数(负债)</div><div class="stat-val">{{ calcB.toFixed(0) }}<span class="small">万</span></div><div class="stat-formula">融资买入金额,不追加就不变</div></div>
              <div class="stat"><div class="stat-name">你的钱数(净资产)</div><div class="stat-val" :class="calcE < 0 ? 'danger' : ''">{{ calcE.toFixed(0) }}<span class="small">万</span></div><div class="stat-formula">总钱数 − 借的钱</div></div>
              <div class="stat"><div class="stat-name">担保比例</div><div class="stat-val brown">{{ calcR0.toFixed(0) }}% → {{ calcRd.toFixed(1) }}%</div><div class="stat-formula">总钱数 ÷ 借的钱</div></div>
              <div class="stat"><div class="stat-name">保证金比例(自有占比)</div><div class="stat-val green">{{ calcEA0.toFixed(1) }}% → {{ calcEA.toFixed(1) }}%</div><div class="stat-formula">开仓m={{ calcM }}% ↔ 自有占比=m/(100+m)</div></div>
              <div class="stat"><div class="stat-name">杠杆率</div><div class="stat-val blue">{{ calcLev0.toFixed(2) }}x → {{ calcLevText(calcLev) }}</div><div class="stat-formula">总钱数 ÷ 你的钱</div></div>
            </div>
            <div class="stat-grid calc-stats">
              <div class="stat"><div class="stat-name">距平仓线</div><div class="stat-val" :class="calcGap <= 0 ? 'danger' : 'warn'">{{ calcStatus }}</div><div class="stat-formula">{{ calcRd.toFixed(1) }}% vs 线{{ calcR }}%</div></div>
              <div class="stat"><div class="stat-name">跌幅放大倍数</div><div class="stat-val">{{ calcK.toFixed(2) }}<span class="small">x</span></div><div class="stat-formula">担保比例÷(担保比例−100)</div></div>
              <div class="stat"><div class="stat-name">本金剩余</div><div class="stat-val" :class="calcRemain < 0 ? 'danger' : ''">{{ calcRemainText }}</div><div class="stat-formula">你的钱数 ÷ 自有资金</div></div>
            </div>
          </div>
        </div>
        <div class="calc-legend">
          <span class="lg brown">— 担保比例(左轴)</span>
          <span class="lg green">— 保证金比例=自有占比(左轴)</span>
          <span class="lg blue">— 杠杆率(右轴)</span>
          <span class="lg red">- - 平仓线</span>
        </div>
        <svg class="dual-chart" :viewBox="`0 0 ${CCW2} ${CCH2}`" preserveAspectRatio="xMidYMid meet">
          <!-- 强平区/穿仓区底色 -->
          <rect v-if="calcDStar <= 60" :x="cx(calcDStar)" :y="cpadT" :width="cx(60) - cx(calcDStar)" :height="CCH2 - cpadT - cpadB" fill="rgba(220,38,38,0.06)" />
          <rect v-if="calcDZero <= 60" :x="cx(calcDZero)" :y="cpadT" :width="cx(60) - cx(calcDZero)" :height="CCH2 - cpadT - cpadB" fill="rgba(127,29,29,0.10)" />
          <!-- 网格 + 双轴刻度 -->
          <g v-for="(t, i) in cYTicks" :key="'cy'+i">
            <line :x1="cpadL" :x2="CCW2-cpadR" :y1="t.y" :y2="t.y" stroke="rgba(148,163,184,0.12)" stroke-width="1" />
            <text :x="cpadL-6" :y="t.y+3" class="axis-label" text-anchor="end">{{ t.leftLabel }}</text>
            <text :x="CCW2-cpadR+6" :y="t.y+3" class="axis-label" text-anchor="start">{{ t.rightLabel }}</text>
          </g>
          <!-- 轴框 -->
          <line :x1="cpadL" :x2="cpadL" :y1="cpadT" :y2="CCH2-cpadB" stroke="#334155" stroke-width="1" />
          <line :x1="cpadL" :x2="CCW2-cpadR" :y1="CCH2-cpadB" :y2="CCH2-cpadB" stroke="#334155" stroke-width="1" />
          <!-- 平仓线 / 归零线 -->
          <line :x1="cpadL" :x2="CCW2-cpadR" :y1="cyL(calcR)" :y2="cyL(calcR)" stroke="#dc2626" stroke-dasharray="5 4" stroke-width="1" />
          <text :x="CCW2-cpadR-5" :y="cyL(calcR)-3" class="axis-label danger" text-anchor="end">平仓线 {{ calcR }}%</text>
          <line :x1="cpadL" :x2="CCW2-cpadR" :y1="cyL(100)" :y2="cyL(100)" stroke="#475569" stroke-width="1" />
          <text :x="cpadL+5" :y="cyL(100)-4" class="axis-label" text-anchor="start">担保比例100%=本金归零线</text>
          <!-- 三条比例线: 颜色与上方块一致 -->
          <polyline :points="calcRatioLine" fill="none" stroke="#b45309" stroke-width="1.8" />
          <polyline :points="calcOwnLine" fill="none" stroke="#22c55e" stroke-width="1.8" />
          <polyline :points="calcLevLine" fill="none" stroke="#60a5fa" stroke-width="1.8" />
          <!-- 触线点 / 归零点 -->
          <g v-if="calcDStar <= 60 && calcDStar > 0">
            <circle :cx="cx(calcDStar)" :cy="cyL(calcR)" r="3" fill="#dc2626" />
            <text :x="cx(calcDStar)" :y="cyL(calcR) + 14" class="event-label" text-anchor="middle">强平触发 -{{ calcDStar.toFixed(1) }}%</text>
          </g>
          <g v-if="calcDZero <= 60 && calcDZero > 0">
            <circle :cx="cx(calcDZero)" :cy="cyL(100)" r="3" fill="#94a3b8" />
            <text :x="cx(calcDZero)" :y="cyL(100) - 6" class="event-label" text-anchor="middle">本金归零 -{{ calcDZero.toFixed(1) }}%</text>
          </g>
          <!-- 当前位置竖线 + 三个线上的点 -->
          <line :x1="cx(calcD)" :x2="cx(calcD)" :y1="cpadT" :y2="CCH2-cpadB" stroke="#93c5fd" stroke-dasharray="2 3" stroke-width="1" />
          <circle :cx="cx(calcD)" :cy="cyL(Math.max(calcRd, 0))" r="3.5" fill="#b45309" />
          <circle :cx="cx(calcD)" :cy="cyL(Math.min(Math.max(calcEA, 0), 100))" r="3.5" fill="#22c55e" />
          <circle v-if="calcLev !== Infinity" :cx="cx(calcD)" :cy="cyR(Math.min(calcLev, cYMaxR))" r="3.5" fill="#60a5fa" />
          <!-- X 轴刻度 -->
          <text v-for="t in cXTicks" :key="t.label" :x="t.x" :y="CCH2-8" class="axis-label" text-anchor="middle">{{ t.label }}</text>
        </svg>
        <p class="calc-note muted">读数速查：自有占比 = 1 − 100 ÷ 担保比例；杠杆率 = 担保比例 ÷ (担保比例 − 100)；开仓保证金比例 m 换算自有占比 = m ÷ (100+m)。m 大于100%是部分杠杆：m=200% 即100万自有只买50万股票、借50万，自有占比66.7%；m=300% 借三分之一。m=30% 的初始担保比例正好130%，开完仓就站在强平线上，2015年配资盘的起始状态。图上担保比例(棕)和自有占比(绿)随跌幅线性下降，杠杆率(蓝)是双曲线向上翘——越接近本金归零杠杆越重，这就是"越亏越危险"的数学形状。触线之后三线的读法：担保比例跌破130%进入强平区，跌破100%进入穿仓区(倒欠券商)。</p>
      </div>

      <!-- ③ 质押总览 -->
      <div class="card" v-if="pledgeLatest">
        <h3>股票质押（周频）
          <span class="muted">{{ pledgeLatest.date }} · 全市场口径，来源东方财富/中证登</span>
        </h3>
        <div class="stat-grid">
          <div class="stat"><div class="stat-name">质押总比例</div><div class="stat-val">{{ pledgeLatest.total_ratio }}%</div></div>
          <div class="stat"><div class="stat-name">质押公司</div><div class="stat-val">{{ pledgeLatest.company_cnt }}</div></div>
          <div class="stat"><div class="stat-name">质押笔数</div><div class="stat-val">{{ fmt(pledgeLatest.pledge_cnt) }}</div></div>
          <div class="stat"><div class="stat-name">质押总市值</div><div class="stat-val">{{ (pledgeLatest.total_mv / 10000).toFixed(2) }}亿</div></div>
          <div class="stat"><div class="stat-name">质押比例≥50%</div><div class="stat-val warn">{{ pledgeStocks.over_50_cnt }}<span class="small">家</span></div></div>
          <div class="stat"><div class="stat-name">质押比例≥70%</div><div class="stat-val danger">{{ pledgeStocks.over_70_cnt }}<span class="small">家</span></div></div>
        </div>
      </div>

      <!-- ④ 质押高危名单 -->
      <div class="card" v-if="pledgeStocks.top_risk?.length">
        <h3>质押高危名单 <span class="muted">{{ pledgeStocks.date }} · 按质押比例降序 · 前 {{ Math.min(50, pledgeStocks.top_risk.length) }} 家（共 {{ pledgeStocks.over_50_cnt }} 家 ≥50%）</span></h3>
        <div class="table-wrap">
          <table class="risk-table">
            <thead><tr><th class="num">#</th><th>代码</th><th>名称</th><th>行业</th><th class="num">质押比例%</th><th class="num">质押市值(万)</th><th class="num">质押笔数</th><th class="num">近一年%</th></tr></thead>
            <tbody>
              <tr v-for="(s, i) in pledgeStocks.top_risk.slice(0, showAllRisk ? 50 : 15)" :key="s.code" :class="{ severe: s.pledge_ratio >= 70 }">
                <td class="num">{{ i+1 }}</td>
                <td class="mono">{{ s.code }}</td>
                <td>{{ s.name }}</td>
                <td class="muted">{{ s.industry }}</td>
                <td class="num" :class="s.pledge_ratio >= 70 ? 'danger' : 'warn'"><b>{{ s.pledge_ratio }}</b></td>
                <td class="num">{{ fmt(s.pledge_mv) }}</td>
                <td class="num">{{ s.pledge_cnt ?? '—' }}</td>
                <td class="num" :class="(s.chg_1y ?? 0) < 0 ? 'down' : 'up'">{{ signed(s.chg_1y) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <button class="ghost" v-if="pledgeStocks.top_risk.length > 15" @click="showAllRisk = !showAllRisk">
          {{ showAllRisk ? '收起' : `展开全部 ${Math.min(50, pledgeStocks.top_risk.length)} 家` }}
        </button>
      </div>

      <!-- ⑤ 政策事件 -->
      <div class="card" v-if="events.length">
        <h3>杠杆政策时间轴 <span class="muted">保证金比例 / 平仓线规则 · 手工维护</span></h3>
        <div class="event-list">
          <div v-for="e in events" :key="e.date + e.title" class="event-item" :class="e.level">
            <span class="event-date">{{ e.date }}</span>
            <span class="event-title">{{ e.title }}</span>
            <span class="event-detail">{{ e.detail }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import api from '../../../api.js'
import auth from '../../../composables/useAuth.js'

const loading = ref(true)
const error = ref('')
const data = ref(null)
const scanning = ref(false)
const scanMsg = ref('')
const chartSince = ref('2024-01')
const showAllRisk = ref(false)
const canWrite = auth.canWrite

const CW = 960, CH = 320, padL = 56, padR = 54, padT = 24, padB = 30

const pressure = computed(() => data.value?.margin?.pressure || {})
const marginUpdatedAt = computed(() => data.value?.margin?.updated_at)
const events = computed(() => data.value?.events || [])
const pledgeLatest = computed(() => data.value?.pledge_weekly?.latest)
const pledgeStocks = computed(() => data.value?.pledge_stocks || {})

const chartRows = computed(() => {
  const rows = (data.value?.margin?.rows || []).filter(r => r.date >= chartSince.value && r.rz_ye != null && r.guarantee_ratio != null)
  return rows
})
const lastRow = computed(() => chartRows.value[chartRows.value.length - 1] || {})
const marginChartRange = computed(() => {
  const r = chartRows.value
  return r.length ? `${r[0].date} ~ ${r[r.length-1].date}` : ''
})

// 右轴范围: 动态取整到 5 的倍数, 保底 235-275
const ratioMin = computed(() => {
  const vals = chartRows.value.map(r => r.guarantee_ratio)
  return Math.max(200, Math.floor((Math.min(...vals, 250) - 3) / 5) * 5)
})
const ratioMax = computed(() => {
  const vals = chartRows.value.map(r => r.guarantee_ratio)
  return Math.min(320, Math.ceil((Math.max(...vals, 265) + 3) / 5) * 5)
})
const rzMax = computed(() => {
  const vals = chartRows.value.map(r => r.rz_ye)
  return Math.ceil(Math.max(...vals, 1) / 1000) * 1000
})

const xPos = (i) => padL + (i / Math.max(1, chartRows.value.length - 1)) * (CW - padL - padR)
const xDate = (d) => {
  const rows = chartRows.value
  if (!rows.length) return padL
  // 二分找 >= d 的第一个位置
  let lo = 0, hi = rows.length - 1
  if (d <= rows[0].date) return padL
  if (d >= rows[hi].date) return CW - padR
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (rows[mid].date < d) lo = mid + 1; else hi = mid
  }
  return xPos(lo)
}
const yRatio = (v) => padT + (1 - (v - ratioMin.value) / (ratioMax.value - ratioMin.value)) * (CH - padT - padB)
const yBar = (v) => CH - padB - (v / rzMax.value) * (CH - padT - padB)
const barW = computed(() => Math.max(1.2, (CW - padL - padR) / chartRows.value.length * 0.6))

// 双轴刻度: 5 条网格线, 左侧=融资余额(万亿), 右侧=担保比例%
const yTicks = computed(() => {
  const n = 5
  const out = []
  for (let k = 0; k < n; k++) {
    const frac = k / (n - 1)
    const y = CH - padB - frac * (CH - padT - padB)
    const rzVal = rzMax.value * frac
    const ratioVal = ratioMin.value + frac * (ratioMax.value - ratioMin.value)
    out.push({
      y,
      leftLabel: rzVal >= 10000 ? (rzVal / 10000).toFixed(2) + '万亿' : Math.round(rzVal) + '亿',
      rightLabel: Math.round(ratioVal) + '%',
    })
  }
  return out
})

const xTicks = computed(() => {
  const rows = chartRows.value
  if (!rows.length) return []
  const n = 6
  const ticks = []
  for (let k = 0; k < n; k++) {
    const i = Math.round((rows.length - 1) * k / (n - 1))
    ticks.push({ x: xPos(i), label: rows[i].date.slice(0, 7) })
  }
  return ticks
})

const visibleEvents = computed(() => {
  const rows = chartRows.value
  if (!rows.length) return []
  const from = rows[0].date, to = rows[rows.length-1].date
  return events.value.filter(e => e.date >= from && e.date <= to)
})

// 杠杆计算器
const calcE0 = ref(100)
const calcM = ref(80)
const calcR = ref(130)
const calcD = ref(0)
const CCW2 = 960, CCH2 = 300, cpadL = 44, cpadR = 44, cpadT = 18, cpadB = 30
const calcB = computed(() => calcE0.value / calcM.value * 100)         // 借的钱 = 自有/保证金比例(不变)
const calcA0 = computed(() => calcE0.value + calcB.value)
const calcA = computed(() => calcA0.value * (1 - calcD.value / 100))  // 总钱数(当前)
const calcE = computed(() => calcA.value - calcB.value)               // 你的钱(可负=穿仓)
const calcR0 = computed(() => calcA0.value / calcB.value * 100)       // 初始担保比例
const calcRd = computed(() => calcR0.value * (1 - calcD.value / 100)) // 当前担保比例
const calcEA0 = computed(() => calcM.value / (calcM.value + 100) * 100)             // 开仓保证金比例m等价的初始自有占比
const calcEA = computed(() => calcE.value > 0 ? calcE.value / calcA.value * 100 : 0) // 自有占比(保证金比例的持仓口径)
const calcLev0 = computed(() => calcA0.value / calcE0.value)
const calcLev = computed(() => calcE.value > 0 ? calcA.value / calcE.value : Infinity)
const calcLevText = (v) => v === Infinity ? '∞穿仓' : v.toFixed(2) + 'x'
const calcK = computed(() => calcR0.value / (calcR0.value - 100))     // 跌幅放大: 股票跌1%本金亏k%
const calcRemain = computed(() => calcE.value / calcE0.value * 100)
const calcRemainText = computed(() => {
  const v = calcRemain.value
  return v < 0 ? '穿仓 ' + v.toFixed(0) + '%' : v.toFixed(0) + '%'
})
const calcDStar = computed(() => Math.max(0, (1 - calcR.value / calcR0.value) * 100)) // 强平触发跌幅
const calcDZero = computed(() => (calcR0.value - 100) / calcR0.value * 100)          // 本金归零跌幅
const calcGap = computed(() => calcDStar.value - calcD.value)
const calcStatus = computed(() => calcGap.value <= 0 ? '已触线,强制平仓' : '还差 ' + calcGap.value.toFixed(1) + '% 跌幅')

const cYMaxL = computed(() => Math.max(200, Math.ceil((calcR0.value + 20) / 20) * 20)) // 左轴0-200+%
const cYMaxR = 8                                                                          // 右轴杠杆率0-8x
const cx = (d) => cpadL + (Math.min(d, 60) / 60) * (CCW2 - cpadL - cpadR)
const cyL = (v) => cpadT + (1 - v / cYMaxL.value) * (CCH2 - cpadT - cpadB)
const cyR = (v) => cpadT + (1 - v / cYMaxR) * (CCH2 - cpadT - cpadB)

const calcRatioLine = computed(() => {
  const pts = []
  for (let d = 0; d <= 60; d++) {
    const v = calcR0.value * (1 - d / 100)
    if (v < 100) break
    pts.push(cx(d) + ',' + cyL(v))
  }
  return pts.join(' ')
})
const calcOwnLine = computed(() => {
  const pts = []
  for (let d = 0; d <= 60; d++) {
    const R = calcR0.value * (1 - d / 100)
    if (R <= 100) break
    pts.push(cx(d) + ',' + cyL((R - 100) / R * 100))
  }
  return pts.join(' ')
})
const calcLevLine = computed(() => {
  const pts = []
  for (let d = 0; d <= 60; d++) {
    const R = calcR0.value * (1 - d / 100)
    if (R <= 100) break
    const v = R / (R - 100)
    if (v > cYMaxR) break
    pts.push(cx(d) + ',' + cyR(v))
  }
  return pts.join(' ')
})
const cYTicks = computed(() => {
  const out = []
  for (let k = 0; k < 5; k++) {
    const frac = k / 4
    const y = CCH2 - cpadB - frac * (CCH2 - cpadT - cpadB)
    out.push({
      y,
      leftLabel: Math.round(frac * cYMaxL.value) + '%',
      rightLabel: (frac * cYMaxR).toFixed(0) + 'x',
    })
  }
  return out
})
const cXTicks = computed(() => {
  const out = []
  for (let d = 0; d <= 60; d += 10) out.push({ x: cx(d), label: '-' + d + '%' })
  return out
})

function shortTitle(t) {
  return t.replace(/融资保证金比例\s*/, '保证金 ').replace(/\(.*\)/, '')
}
function levelText(l) {
  return { normal: '杠杆压力正常', watch: '杠杆压力观察区', danger: '杠杆压力危险区' }[l] || '—'
}
function fmt(v) {
  if (v == null) return '—'
  return Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}
function signed(v) {
  if (v == null) return '—'
  return (v > 0 ? '+' : '') + v
}
function fmtTime(iso) {
  if (!iso) return '—'
  return iso.slice(5, 16).replace('T', ' ')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api.leverage.overview()
  } catch (e) {
    error.value = '加载失败: ' + (e.message || e)
  } finally {
    loading.value = false
  }
}

async function scanNow() {
  scanning.value = true
  scanMsg.value = ''
  try {
    const r = await api.leverage.scan()
    scanMsg.value = '完成: ' + ['两融', '质押'].map(k => r[k]?.total ?? '').filter(Boolean).join(' / ') + ' 条'
    await load()
  } catch (e) {
    scanMsg.value = '采集失败: ' + (e.message || e)
  } finally {
    scanning.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.leverage { max-width: 1080px; margin: 0 auto; padding: 0 16px 60px; color: #e2e8f0; }
.nav { padding: 10px 0 0; }
.logo { color: #94a3b8; text-decoration: none; font-size: 13px; }
.page-title { font-size: 22px; margin: 12px 0 4px; }
.page-subtitle { color: #94a3b8; font-size: 13px; margin: 0 0 16px; line-height: 1.6; }
.card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px 16px; margin-bottom: 14px; }
.card h3 { margin: 0 0 10px; font-size: 15px; }
.muted { color: #64748b; font-size: 12px; font-weight: normal; }
.error { color: #f87171; }

.verdict-card.watch { border-color: #d97706; }
.verdict-card.danger { border-color: #dc2626; }
.verdict-headline { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.level-badge { padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }
.level-badge.normal { background: #14532d; color: #86efac; }
.level-badge.watch { background: #78350f; color: #fdba74; }
.level-badge.danger { background: #7f1d1d; color: #fca5a5; }
.verdict-detail { margin-top: 10px; display: flex; gap: 18px; flex-wrap: wrap; font-size: 13px; color: #94a3b8; }
.v-item b { color: #e2e8f0; }
.controls-row { margin-top: 10px; display: flex; gap: 12px; align-items: center; }
button.primary { background: #2563eb; color: white; border: none; border-radius: 6px; padding: 6px 14px; cursor: pointer; }
button.primary:disabled { opacity: 0.5; }
button.ghost { background: none; border: 1px solid #334155; color: #94a3b8; border-radius: 6px; padding: 4px 10px; margin-top: 8px; cursor: pointer; }
.scan-msg { color: #86efac; font-size: 12px; }

.chart-range { margin-bottom: 8px; display: flex; gap: 6px; }
.chip-btn { background: none; border: 1px solid #334155; color: #94a3b8; border-radius: 12px; padding: 2px 10px; font-size: 12px; cursor: pointer; }
.chip-btn.on { border-color: #2563eb; color: #93c5fd; }
.dual-chart { width: 100%; height: auto; background: #0f172a; border-radius: 8px; }
.axis-label { fill: #64748b; font-size: 10px; }
.axis-label.warn { fill: #d97706; }
.axis-label.danger { fill: #dc2626; }
.latest-label { fill: #fdba74; font-size: 11px; font-weight: 600; }
.event-label { fill: #94a3b8; font-size: 9px; }

.stat-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }
.stat { background: #0f172a; border-radius: 8px; padding: 10px 12px; }
.stat-name { color: #64748b; font-size: 12px; }
.stat-val { font-size: 18px; font-weight: 700; margin-top: 2px; }
.stat-val.warn { color: #d97706; }
.stat-val.danger { color: #dc2626; }
.stat-val .small { font-size: 12px; font-weight: normal; margin-left: 2px; }

.table-wrap { overflow-x: auto; }
.risk-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.risk-table th, .risk-table td { padding: 5px 8px; text-align: left; border-bottom: 1px solid #1e293b; }
.risk-table th { color: #64748b; font-weight: 500; font-size: 12px; }
.risk-table .num { text-align: right; font-variant-numeric: tabular-nums; }
.risk-table .mono { font-family: ui-monospace, monospace; }
.risk-table tr.severe { background: rgba(220,38,38,0.06); }
.risk-table .warn { color: #d97706; }
.risk-table .danger { color: #dc2626; }
.risk-table .down { color: #f87171; }
.risk-table .up { color: #86efac; }

.event-list { display: flex; flex-direction: column; gap: 8px; }
.event-item { display: grid; grid-template-columns: 92px 200px 1fr; gap: 10px; font-size: 12px; padding: 7px 10px; background: #0f172a; border-radius: 6px; align-items: baseline; }
.event-item.alert { border-left: 3px solid #dc2626; }
.event-item.watch { border-left: 3px solid #d97706; }
.event-item.info { border-left: 3px solid #334155; }
.event-date { color: #64748b; font-family: ui-monospace, monospace; }
.event-title { color: #e2e8f0; font-weight: 600; }
.event-detail { color: #94a3b8; line-height: 1.5; }

.calc-grid { display: grid; grid-template-columns: minmax(230px, 320px) 1fr; gap: 16px; margin-bottom: 10px; }
.calc-controls { display: flex; flex-direction: column; gap: 12px; }
.calc-field { display: block; font-size: 13px; color: #94a3b8; }
.calc-field > span { display: flex; align-items: center; gap: 6px; }
.calc-field b { color: #e2e8f0; min-width: 52px; }
.calc-field input[type="range"] { width: 100%; accent-color: #2563eb; margin-top: 4px; }
.calc-chip { background: none; border: 1px solid #334155; color: #94a3b8; border-radius: 10px; padding: 0 8px; font-size: 11px; cursor: pointer; }
.calc-chip:hover { border-color: #2563eb; color: #93c5fd; }
.calc-note { margin: 10px 0 0; font-size: 12px; line-height: 1.7; }
@media (max-width: 860px) { .calc-grid { grid-template-columns: 1fr; } }

.calc-side { display: flex; flex-direction: column; gap: 10px; }
.stat-formula { color: #64748b; font-size: 11px; margin-top: 3px; line-height: 1.4; }
.stat-val.brown { color: #b45309; }
.stat-val.green { color: #22c55e; }
.stat-val.blue { color: #60a5fa; }
.calc-legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; margin: 2px 0 8px; }
.lg.brown { color: #b45309; }
.lg.green { color: #22c55e; }
.lg.blue { color: #60a5fa; }
.lg.red { color: #dc2626; }

@media (max-width: 720px) {
  .event-item { grid-template-columns: 1fr; gap: 2px; }
  .verdict-detail { gap: 8px; }
}
</style>
