<template>
  <div class="dashboard" ref="dashboardRef">
    <!-- Controls row: view tabs + filters + refresh -->
    <div class="dash-header">
      <div class="view-tabs mini">
        <button
          v-for="v in views"
          :key="v.key"
          :class="['tab', { active: viewMode === v.key }]"
          @click="viewMode = v.key"
        >
          {{ v.label }}
        </button>
      </div>
      <div class="toolbar-inline">
        <div class="search-box">
          <span class="search-icon">🔍</span>
          <input v-model="searchQuery" type="search" placeholder="搜索名称 / 代码" />
          <button v-if="searchQuery" class="search-clear" @click="searchQuery = ''" title="清除搜索">×</button>
        </div>
        <router-link to="/anomalies" class="anomaly-link">📡 异动雷达</router-link>
        <div class="group-tabs" v-if="viewMode === 'grouped'">
          <button
            v-for="gm in groupModes"
            :key="gm.key"
            :class="['group-tab', { active: groupMode === gm.key }]"
            @click="groupMode = gm.key"
          >
            {{ gm.label }}
          </button>
        </div>
        <div class="group-tabs" title="按交易所过滤">
          <button
            v-for="ex in exchanges"
            :key="ex.key"
            :class="['group-tab', { active: filterExchange === ex.key }]"
            @click="filterExchange = ex.key"
          >
            {{ ex.label }}
          </button>
        </div>
        <label class="filter-check">
          <input type="checkbox" v-model="filterWatchlist" />
          仅关注
        </label>
        <label class="filter-check">
          <input type="checkbox" v-model="filterHoldings" />
          只看持仓
        </label>
        <button v-if="canWrite" class="ghost" @click="refreshPrices" :disabled="loading">
          {{ loading ? '...' : '🔄' }}
        </button>
      </div>
    </div>

    <!-- Holdings Summary Bar -->
    <div v-if="holdingsSummary.count > 0" class="holdings-summary-bar">
      <span class="hs-label">📊 持仓</span>
      <span class="hs-item">{{ holdingsSummary.count }} 只</span>
      <span class="hs-item">市值 ¥{{ holdingsSummary.marketValue.toLocaleString('zh-CN', {minimumFractionDigits: 0, maximumFractionDigits: 0}) }}</span>
      <span class="hs-item">成本 ¥{{ holdingsSummary.cost.toLocaleString('zh-CN', {minimumFractionDigits: 0, maximumFractionDigits: 0}) }}</span>
      <span :class="['hs-item', 'hs-pnl', holdingsSummary.pnl >= 0 ? 'up' : 'down']">
        浮动 {{ holdingsSummary.pnl >= 0 ? '+' : '' }}¥{{ holdingsSummary.pnl.toLocaleString('zh-CN', {minimumFractionDigits: 0, maximumFractionDigits: 0}) }}
        ({{ holdingsSummary.pnlPct >= 0 ? '+' : '' }}{{ holdingsSummary.pnlPct.toFixed(2) }}%)
      </span>
      <span class="hs-item" style="color: #94a3b8;">|</span>
      <span class="hs-item t-profit">
        已落袋 +¥{{ holdingsSummary.realized.toLocaleString('zh-CN', {minimumFractionDigits: 0, maximumFractionDigits: 0}) }}
      </span>
      <span class="hs-item" style="color: #94a3b8;">|</span>
      <span :class="['hs-item', (holdingsSummary.pnl + holdingsSummary.realized) >= 0 ? 'up' : 'down']">
        合计 {{ (holdingsSummary.pnl + holdingsSummary.realized) >= 0 ? '+' : '' }}¥{{ (holdingsSummary.pnl + holdingsSummary.realized).toLocaleString('zh-CN', {minimumFractionDigits: 0, maximumFractionDigits: 0}) }}
      </span>
      <router-link to="/holdings" class="hs-link">📦 持仓管理 →</router-link>
    </div>

    <!-- 市场情绪温度计 -->
    <SentimentPanel />

    <!-- Loading -->
    <div v-if="loading && stocks.length === 0" class="card empty">加载中...</div>

    <!-- 加载失败提示（接口异常时不白屏） -->
    <div v-if="loadError" class="card empty load-error">
      ⚠️ 数据加载失败：{{ loadError }}
      <button class="retry-btn" @click="load">重试</button>
    </div>

    <!-- VIEW 1: Grouped -->
    <template v-if="viewMode === 'grouped'">
      <div v-if="!loading && !loadError && filteredStocks.length === 0" class="card empty">
        未找到匹配的股票
      </div>
      <!-- By Status -->
      <template v-if="groupMode === 'status'">
        <div v-for="group in statusGroups" :key="group.key" class="sector-group">
          <div class="sector-header" @click="toggleGroup('status-' + group.key)">
            <span :class="['tag-badge', 'tag-' + group.key]" :title="statusDesc(group.key)">{{ group.label }}</span>
            <span class="sector-count">{{ group.stocks.length }} 只</span>
            <span class="collapse-icon">{{ collapsedGroups.has('status-' + group.key) ? '▸' : '▾' }}</span>
          </div>
          <div v-show="!collapsedGroups.has('status-' + group.key)" class="stock-grid">
            <div
              v-for="s in group.stocks"
              :key="s.code"
              class="stock-card card"
              :class="cardDragClass(s, group, 'status', statusMenuCode === s.code)"
              :draggable="canWrite"
              @dragstart="onDragStart($event, s, group, 'status')"
              @dragover="onDragOver($event, s, group, 'status')"
              @drop="onDrop($event, s, group, 'status')"
              @dragend="onDragEnd"
              @click="openStock(s.code)"
            >
              <div class="stock-main">
                <div class="stock-title-row" :class="{ 'status-dropdown-open': statusMenuCode === s.code }">
                  <span class="stock-code">{{ s.code }}</span>
                  <span class="stock-name">{{ s.name }}</span>
                  <span class="stock-sector">{{ s.sector }}</span>
                  <span v-if="s.watchlist" class="tag-badge tag-watch">关注</span>
                  <span v-if="s.tags?.unread" class="tag-badge tag-unread">未读</span>
                  <span :class="['status-badge', statusBadgeClass(s.status || 'unassessed')]" :title="statusDesc(s.status || 'unassessed')" @click.stop="canWrite && toggleStatusMenu(s.code)">{{ statusLabel(s.status || 'unassessed') }}</span>
                  <button v-if="canWrite" class="trade-btn" @click.stop="openTradeModal(s)" title="录入成交">记</button>
                  <div v-show="statusMenuCode === s.code" class="status-dropdown" @click.stop>
                    <div v-for="st in statusOptions" :key="st.key" :class="['status-option', { active: (s.status || 'unassessed') === st.key }]" :title="st.desc" @click.stop="setStatus(s, st.key)">{{ st.label }}</div>
                  </div>
                </div>
                <div class="stock-price-row">
                  <span class="price-current" :class="priceClass(s.change_pct)">
                    {{ s.last_price != null ? '¥' + s.last_price.toFixed(2) : '--' }}
                  </span>
                  <span v-if="s.change_pct != null" class="price-change" :class="priceClass(s.change_pct)">
                    {{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(2) }}%
                  </span>
                  <!-- 价格阶梯迷你仪表：左端最近买档、右端最近卖档，圆点为现价位置（不占额外行高） -->
                  <div v-if="ladderGauge(s)" class="ladder-gauge" :title="ladderGauge(s).tooltip">
                    <template v-if="!ladderGauge(s).single">
                      <span class="lg-bound lg-buy">{{ ladderGauge(s).buyText }}</span>
                      <span class="lg-track"><span :class="['lg-dot', 'lg-dot-' + ladderGauge(s).state]" :style="{ left: ladderGauge(s).pos + '%' }"></span></span>
                      <span class="lg-bound lg-sell">{{ ladderGauge(s).sellText }}</span>
                    </template>
                    <span v-else :class="['lg-single', 'lg-dot-' + ladderGauge(s).state]">{{ ladderGauge(s).text }}</span>
                  </div>
                </div>
                <div class="stock-dims">
                  <span :class="['dim-badge', 'dim-' + dim(s, 'quality')]">质</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'valuation')]">估</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'timing')]">时</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'risk')]">险</span>
                </div>
              </div>
              <!-- 最新笔记预览：固定高度，点击弹出最近笔记小框 -->
              <div v-if="s.latest_note" class="note-preview" @click.stop="toggleNotePopover(s)">
                <span class="note-preview-icon">💭</span>
                <span class="note-preview-text">{{ s.latest_note.content }}</span>
                <span class="note-preview-time">{{ s.latest_note.time }}</span>
              </div>
              <div v-if="notePopoverCode === s.code" class="note-popover" @click.stop>
                <div class="note-popover-header">
                  <span>💭 最近笔记</span>
                  <button class="note-popover-close" @click.stop="notePopoverCode = null">×</button>
                </div>
                <div class="note-popover-body">
                  <div v-if="notePopoverLoading" class="note-popover-empty">加载中…</div>
                  <template v-else>
                    <div v-if="!(notePopoverCache[s.code] || []).length" class="note-popover-empty">暂无笔记</div>
                    <div v-for="n in (notePopoverCache[s.code] || [])" :key="n.time" class="note-popover-item">
                      <div class="note-popover-item-time">{{ n.time }}</div>
                      <div class="note-popover-item-content">{{ n.content }}</div>
                    </div>
                  </template>
                </div>
              </div>
              <div v-if="s.price_marks?.length > 0" class="marks-section">
                <div v-for="m in s.price_marks" :key="m.id" class="mark-row">
                  <span class="mark-label">{{ m.label }}</span>
                  <span class="mark-target">¥{{ m.price.toFixed(2) }}</span>
                  <span v-if="m.created_at" class="mark-time" :title="m.created_at">{{ fmtDate(m.created_at) }} {{ fmtTime(m.created_at) }}</span>
                  <span v-if="m.diff != null" :class="['mark-diff', m.diff >= 0 ? 'up' : 'down']">
                    {{ m.diff > 0 ? '+' : '' }}{{ m.diff.toFixed(2) }} ({{ m.diff_pct > 0 ? '+' : '' }}{{ m.diff_pct.toFixed(1) }}%)
                  </span>
                </div>
              </div>
              <!-- Holdings Summary -->
              <div v-if="holdingsMap[s.code]?.quantity > 0" class="holdings-section">
                <div class="holdings-row">
                  <span class="holdings-label">持仓</span>
                  <span class="holdings-value">{{ holdingsMap[s.code].quantity }}股 @ ¥{{ holdingsMap[s.code].avg_cost.toFixed(2) }}</span>
                  <span v-if="s.last_price" :class="['holdings-pnl', holdingsMap[s.code].avg_cost < s.last_price ? 'up' : 'down']">
                    {{ holdingsMap[s.code].avg_cost < s.last_price ? '+' : '' }}{{ ((s.last_price - holdingsMap[s.code].avg_cost) * holdingsMap[s.code].quantity).toFixed(0) }}
                  </span>
                </div>
                <div v-if="holdingsMap[s.code].realized_pnl > 0" class="holdings-row">
                  <span class="holdings-label">已落袋</span>
                  <span class="holdings-value t-profit">+{{ holdingsMap[s.code].realized_pnl.toFixed(0) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_buy_price != null" class="holdings-row">
                  <span class="holdings-label">最后买</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'buy', holdingsMap[s.code].last_buy_price)">¥{{ holdingsMap[s.code].last_buy_price.toFixed(2) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_sell_price != null" class="holdings-row">
                  <span class="holdings-label">最后卖</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'sell', holdingsMap[s.code].last_sell_price)">¥{{ holdingsMap[s.code].last_sell_price.toFixed(2) }}</span>
                </div>
              </div>
              <div class="stock-footer">
                <span>报告: {{ s.report_count }}</span>
                <span v-if="s.last_analysis" :class="{ expired: isExpired(s.last_analysis) }">
                  分析: {{ fmtDate(s.last_analysis) }}
                </span>
                <span v-if="lastViewedInfo(s)" :class="['last-viewed', { stale: lastViewedInfo(s).stale }]"
                      :title="lastViewedInfo(s).full">👁 {{ lastViewedInfo(s).text }}</span>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- By Rating -->
      <template v-if="groupMode === 'rating'">
        <div v-for="group in ratingGroups" :key="group.key" class="sector-group">
          <div class="sector-header" @click="toggleGroup('rating-' + group.key)">
            <span :class="['tag-badge', 'tag-' + group.key]">{{ group.label }}</span>
            <span class="sector-count">{{ group.stocks.length }} 只</span>
            <span class="collapse-icon">{{ collapsedGroups.has('rating-' + group.key) ? '▸' : '▾' }}</span>
          </div>
          <div v-show="!collapsedGroups.has('rating-' + group.key)" class="stock-grid">
            <div
              v-for="s in group.stocks"
              :key="s.code"
              class="stock-card card"
              :class="cardDragClass(s, group, 'rating', statusMenuCode === s.code)"
              :draggable="canWrite"
              @dragstart="onDragStart($event, s, group, 'rating')"
              @dragover="onDragOver($event, s, group, 'rating')"
              @drop="onDrop($event, s, group, 'rating')"
              @dragend="onDragEnd"
              @click="openStock(s.code)"
            >
              <div class="stock-main">
                <div class="stock-title-row" :class="{ 'status-dropdown-open': statusMenuCode === s.code }">
                  <span class="stock-code">{{ s.code }}</span>
                  <span class="stock-name">{{ s.name }}</span>
                  <span class="stock-sector">{{ s.sector }}</span>
                  <span v-if="s.watchlist" class="tag-badge tag-watch">关注</span>
                  <span v-if="s.tags?.unread" class="tag-badge tag-unread">未读</span>
                  <span :class="['status-badge', statusBadgeClass(s.status || 'unassessed')]" :title="statusDesc(s.status || 'unassessed')" @click.stop="canWrite && toggleStatusMenu(s.code)">{{ statusLabel(s.status || 'unassessed') }}</span>
                  <button v-if="canWrite" class="trade-btn" @click.stop="openTradeModal(s)" title="录入成交">记</button>
                  <div v-show="statusMenuCode === s.code" class="status-dropdown" @click.stop>
                    <div v-for="st in statusOptions" :key="st.key" :class="['status-option', { active: (s.status || 'unassessed') === st.key }]" :title="st.desc" @click.stop="setStatus(s, st.key)">{{ st.label }}</div>
                  </div>
                </div>
                <div class="stock-price-row">
                  <span class="price-current" :class="priceClass(s.change_pct)">
                    {{ s.last_price != null ? '¥' + s.last_price.toFixed(2) : '--' }}
                  </span>
                  <span v-if="s.change_pct != null" class="price-change" :class="priceClass(s.change_pct)">
                    {{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(2) }}%
                  </span>
                  <!-- 价格阶梯迷你仪表：左端最近买档、右端最近卖档，圆点为现价位置（不占额外行高） -->
                  <div v-if="ladderGauge(s)" class="ladder-gauge" :title="ladderGauge(s).tooltip">
                    <template v-if="!ladderGauge(s).single">
                      <span class="lg-bound lg-buy">{{ ladderGauge(s).buyText }}</span>
                      <span class="lg-track"><span :class="['lg-dot', 'lg-dot-' + ladderGauge(s).state]" :style="{ left: ladderGauge(s).pos + '%' }"></span></span>
                      <span class="lg-bound lg-sell">{{ ladderGauge(s).sellText }}</span>
                    </template>
                    <span v-else :class="['lg-single', 'lg-dot-' + ladderGauge(s).state]">{{ ladderGauge(s).text }}</span>
                  </div>
                </div>
                <div class="stock-dims">
                  <span :class="['dim-badge', 'dim-' + dim(s, 'quality')]">质</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'valuation')]">估</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'timing')]">时</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'risk')]">险</span>
                </div>
              </div>
              <!-- 最新笔记预览：固定高度，点击弹出最近笔记小框 -->
              <div v-if="s.latest_note" class="note-preview" @click.stop="toggleNotePopover(s)">
                <span class="note-preview-icon">💭</span>
                <span class="note-preview-text">{{ s.latest_note.content }}</span>
                <span class="note-preview-time">{{ s.latest_note.time }}</span>
              </div>
              <div v-if="notePopoverCode === s.code" class="note-popover" @click.stop>
                <div class="note-popover-header">
                  <span>💭 最近笔记</span>
                  <button class="note-popover-close" @click.stop="notePopoverCode = null">×</button>
                </div>
                <div class="note-popover-body">
                  <div v-if="notePopoverLoading" class="note-popover-empty">加载中…</div>
                  <template v-else>
                    <div v-if="!(notePopoverCache[s.code] || []).length" class="note-popover-empty">暂无笔记</div>
                    <div v-for="n in (notePopoverCache[s.code] || [])" :key="n.time" class="note-popover-item">
                      <div class="note-popover-item-time">{{ n.time }}</div>
                      <div class="note-popover-item-content">{{ n.content }}</div>
                    </div>
                  </template>
                </div>
              </div>
              <div v-if="s.price_marks?.length > 0" class="marks-section">
                <div v-for="m in s.price_marks" :key="m.id" class="mark-row">
                  <span class="mark-label">{{ m.label }}</span>
                  <span class="mark-target">¥{{ m.price.toFixed(2) }}</span>
                  <span v-if="m.created_at" class="mark-time" :title="m.created_at">{{ fmtDate(m.created_at) }} {{ fmtTime(m.created_at) }}</span>
                  <span v-if="m.diff != null" :class="['mark-diff', m.diff >= 0 ? 'up' : 'down']">
                    {{ m.diff > 0 ? '+' : '' }}{{ m.diff.toFixed(2) }} ({{ m.diff_pct > 0 ? '+' : '' }}{{ m.diff_pct.toFixed(1) }}%)
                  </span>
                </div>
              </div>
              <!-- Holdings Summary -->
              <div v-if="holdingsMap[s.code]?.quantity > 0" class="holdings-section">
                <div class="holdings-row">
                  <span class="holdings-label">持仓</span>
                  <span class="holdings-value">{{ holdingsMap[s.code].quantity }}股 @ ¥{{ holdingsMap[s.code].avg_cost.toFixed(2) }}</span>
                  <span v-if="s.last_price" :class="['holdings-pnl', holdingsMap[s.code].avg_cost < s.last_price ? 'up' : 'down']">
                    {{ holdingsMap[s.code].avg_cost < s.last_price ? '+' : '' }}{{ ((s.last_price - holdingsMap[s.code].avg_cost) * holdingsMap[s.code].quantity).toFixed(0) }}
                  </span>
                </div>
                <div v-if="holdingsMap[s.code].realized_pnl > 0" class="holdings-row">
                  <span class="holdings-label">已落袋</span>
                  <span class="holdings-value t-profit">+{{ holdingsMap[s.code].realized_pnl.toFixed(0) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_buy_price != null" class="holdings-row">
                  <span class="holdings-label">最后买</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'buy', holdingsMap[s.code].last_buy_price)">¥{{ holdingsMap[s.code].last_buy_price.toFixed(2) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_sell_price != null" class="holdings-row">
                  <span class="holdings-label">最后卖</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'sell', holdingsMap[s.code].last_sell_price)">¥{{ holdingsMap[s.code].last_sell_price.toFixed(2) }}</span>
                </div>
              </div>
              <div class="stock-footer">
                <span>报告: {{ s.report_count }}</span>
                <span v-if="s.last_analysis" :class="{ expired: isExpired(s.last_analysis) }">
                  分析: {{ fmtDate(s.last_analysis) }}
                </span>
                <span v-if="lastViewedInfo(s)" :class="['last-viewed', { stale: lastViewedInfo(s).stale }]"
                      :title="lastViewedInfo(s).full">👁 {{ lastViewedInfo(s).text }}</span>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- By Sector -->
      <template v-if="groupMode === 'sector'">
        <div v-for="group in sectorGroups" :key="group.sector" class="sector-group">
          <div class="sector-header" @click="toggleGroup('sector-' + group.sector)">
            <span class="sector-name">{{ group.sector || '未分类' }}</span>
            <span class="sector-count">{{ group.stocks.length }} 只</span>
            <span class="collapse-icon">{{ collapsedGroups.has('sector-' + group.sector) ? '▸' : '▾' }}</span>
          </div>
          <div v-show="!collapsedGroups.has('sector-' + group.sector)" class="stock-grid">
            <div
              v-for="s in group.stocks"
              :key="s.code"
              class="stock-card card"
              :class="cardDragClass(s, group, 'sector', statusMenuCode === s.code)"
              :draggable="canWrite"
              @dragstart="onDragStart($event, s, group, 'sector')"
              @dragover="onDragOver($event, s, group, 'sector')"
              @drop="onDrop($event, s, group, 'sector')"
              @dragend="onDragEnd"
              @click="openStock(s.code)"
            >
              <div class="stock-main">
                <div class="stock-title-row" :class="{ 'status-dropdown-open': statusMenuCode === s.code }">
                  <span class="stock-code">{{ s.code }}</span>
                  <span class="stock-name">{{ s.name }}</span>
                  <span v-if="s.watchlist" class="tag-badge tag-watch">关注</span>
                  <span v-if="s.tags?.unread" class="tag-badge tag-unread">未读</span>
                  <span :class="['status-badge', statusBadgeClass(s.status || 'unassessed')]" :title="statusDesc(s.status || 'unassessed')" @click.stop="canWrite && toggleStatusMenu(s.code)">{{ statusLabel(s.status || 'unassessed') }}</span>
                  <button v-if="canWrite" class="trade-btn" @click.stop="openTradeModal(s)" title="录入成交">记</button>
                  <div v-show="statusMenuCode === s.code" class="status-dropdown" @click.stop>
                    <div v-for="st in statusOptions" :key="st.key" :class="['status-option', { active: (s.status || 'unassessed') === st.key }]" :title="st.desc" @click.stop="setStatus(s, st.key)">{{ st.label }}</div>
                  </div>
                </div>
                <div class="stock-price-row">
                  <span class="price-current" :class="priceClass(s.change_pct)">
                    {{ s.last_price != null ? '¥' + s.last_price.toFixed(2) : '--' }}
                  </span>
                  <span v-if="s.change_pct != null" class="price-change" :class="priceClass(s.change_pct)">
                    {{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(2) }}%
                  </span>
                  <!-- 价格阶梯迷你仪表：左端最近买档、右端最近卖档，圆点为现价位置（不占额外行高） -->
                  <div v-if="ladderGauge(s)" class="ladder-gauge" :title="ladderGauge(s).tooltip">
                    <template v-if="!ladderGauge(s).single">
                      <span class="lg-bound lg-buy">{{ ladderGauge(s).buyText }}</span>
                      <span class="lg-track"><span :class="['lg-dot', 'lg-dot-' + ladderGauge(s).state]" :style="{ left: ladderGauge(s).pos + '%' }"></span></span>
                      <span class="lg-bound lg-sell">{{ ladderGauge(s).sellText }}</span>
                    </template>
                    <span v-else :class="['lg-single', 'lg-dot-' + ladderGauge(s).state]">{{ ladderGauge(s).text }}</span>
                  </div>
                </div>
                <div class="stock-dims">
                  <span :class="['dim-badge', 'dim-' + dim(s, 'quality')]">质</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'valuation')]">估</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'timing')]">时</span>
                  <span :class="['dim-badge', 'dim-' + dim(s, 'risk')]">险</span>
                  <span :class="['verdict-badge', 'verdict-' + (s.dimensions?.verdict || s.overall)]">{{ verdictLabel(s) }}</span>
                </div>
              </div>
              <!-- 最新笔记预览：固定高度，点击弹出最近笔记小框 -->
              <div v-if="s.latest_note" class="note-preview" @click.stop="toggleNotePopover(s)">
                <span class="note-preview-icon">💭</span>
                <span class="note-preview-text">{{ s.latest_note.content }}</span>
                <span class="note-preview-time">{{ s.latest_note.time }}</span>
              </div>
              <div v-if="notePopoverCode === s.code" class="note-popover" @click.stop>
                <div class="note-popover-header">
                  <span>💭 最近笔记</span>
                  <button class="note-popover-close" @click.stop="notePopoverCode = null">×</button>
                </div>
                <div class="note-popover-body">
                  <div v-if="notePopoverLoading" class="note-popover-empty">加载中…</div>
                  <template v-else>
                    <div v-if="!(notePopoverCache[s.code] || []).length" class="note-popover-empty">暂无笔记</div>
                    <div v-for="n in (notePopoverCache[s.code] || [])" :key="n.time" class="note-popover-item">
                      <div class="note-popover-item-time">{{ n.time }}</div>
                      <div class="note-popover-item-content">{{ n.content }}</div>
                    </div>
                  </template>
                </div>
              </div>
              <div v-if="s.price_marks?.length > 0" class="marks-section">
                <div v-for="m in s.price_marks" :key="m.id" class="mark-row">
                  <span class="mark-label">{{ m.label }}</span>
                  <span class="mark-target">¥{{ m.price.toFixed(2) }}</span>
                  <span v-if="m.created_at" class="mark-time" :title="m.created_at">{{ fmtDate(m.created_at) }} {{ fmtTime(m.created_at) }}</span>
                  <span v-if="m.diff != null" :class="['mark-diff', m.diff >= 0 ? 'up' : 'down']">
                    {{ m.diff > 0 ? '+' : '' }}{{ m.diff.toFixed(2) }} ({{ m.diff_pct > 0 ? '+' : '' }}{{ m.diff_pct.toFixed(1) }}%)
                  </span>
                </div>
              </div>
              <!-- Holdings Summary -->
              <div v-if="holdingsMap[s.code]?.quantity > 0" class="holdings-section">
                <div class="holdings-row">
                  <span class="holdings-label">持仓</span>
                  <span class="holdings-value">{{ holdingsMap[s.code].quantity }}股 @ ¥{{ holdingsMap[s.code].avg_cost.toFixed(2) }}</span>
                  <span v-if="s.last_price" :class="['holdings-pnl', holdingsMap[s.code].avg_cost < s.last_price ? 'up' : 'down']">
                    {{ holdingsMap[s.code].avg_cost < s.last_price ? '+' : '' }}{{ ((s.last_price - holdingsMap[s.code].avg_cost) * holdingsMap[s.code].quantity).toFixed(0) }}
                  </span>
                </div>
                <div v-if="holdingsMap[s.code].realized_pnl > 0" class="holdings-row">
                  <span class="holdings-label">已落袋</span>
                  <span class="holdings-value t-profit">+{{ holdingsMap[s.code].realized_pnl.toFixed(0) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_buy_price != null" class="holdings-row">
                  <span class="holdings-label">最后买</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'buy', holdingsMap[s.code].last_buy_price)">¥{{ holdingsMap[s.code].last_buy_price.toFixed(2) }}</span>
                </div>
                <div v-if="holdingsMap[s.code].last_sell_price != null" class="holdings-row">
                  <span class="holdings-label">最后卖</span>
                  <span class="holdings-value price-tag" @click.stop="canWrite && openTradeModal(s, 'sell', holdingsMap[s.code].last_sell_price)">¥{{ holdingsMap[s.code].last_sell_price.toFixed(2) }}</span>
                </div>
              </div>
              <div class="stock-footer">
                <span>报告: {{ s.report_count }}</span>
                <span v-if="s.last_analysis" :class="{ expired: isExpired(s.last_analysis) }">
                  分析: {{ fmtDate(s.last_analysis) }}
                </span>
                <span v-if="lastViewedInfo(s)" :class="['last-viewed', { stale: lastViewedInfo(s).stale }]"
                      :title="lastViewedInfo(s).full">👁 {{ lastViewedInfo(s).text }}</span>
              </div>
            </div>
          </div>
        </div>
      </template>
    </template>

    <!-- VIEW 2: Matrix (Quality × Valuation) -->
    <template v-if="viewMode === 'matrix'">
      <!-- Unassessed stocks -->
      <div v-if="unassessedStocks.length > 0" class="unassessed-banner card">
        <div class="ua-title">⚪ 未评估（{{ unassessedStocks.length }} 只）— 建议补充分析</div>
        <div class="ua-stocks">
          <div
            v-for="s in unassessedStocks"
            :key="s.code"
            class="matrix-stock"
            @click="openStock(s.code)"
          >
            <div class="ms-code">{{ s.code }}</div>
            <div class="ms-name">{{ s.name }}</div>
            <div class="ms-price" :class="priceClass(s.change_pct)">
              {{ s.last_price != null ? '¥' + s.last_price.toFixed(1) : '--' }}
              <span v-if="s.change_pct != null">{{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(1) }}%</span>
            </div>
          </div>
        </div>
      </div>

      <div class="matrix-container">
        <div class="matrix-labels">
          <div class="matrix-y-label">质量好 ↑</div>
          <div class="matrix-y-label-bottom">质量差 ↓</div>
        </div>
        <div class="matrix-grid">
          <div class="matrix-x-labels">
            <span>估值便宜 ←</span>
            <span>→ 估值贵</span>
          </div>
          <div class="matrix-quadrant q-accumulate">
            <div class="q-title">🟢 重仓区</div>
            <div class="q-sub">质量好 + 估值便宜</div>
            <div class="q-stocks">
              <div
                v-for="s in matrixQ1"
                :key="s.code"
                class="matrix-stock"
                @click="openStock(s.code)"
              >
                <div class="ms-code">{{ s.code }}</div>
                <div class="ms-name">{{ s.name }}</div>
                <div class="ms-price" :class="priceClass(s.change_pct)">
                  {{ s.last_price != null ? '¥' + s.last_price.toFixed(1) : '--' }}
                  <span v-if="s.change_pct != null">{{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(1) }}%</span>
                </div>
              </div>
              <div v-if="matrixQ1.length === 0" class="q-empty">暂无</div>
            </div>
          </div>
          <div class="matrix-quadrant q-hold">
            <div class="q-title">🔵 持有区</div>
            <div class="q-sub">质量好 + 估值合理/贵</div>
            <div class="q-stocks">
              <div
                v-for="s in matrixQ2"
                :key="s.code"
                class="matrix-stock"
                @click="openStock(s.code)"
              >
                <div class="ms-code">{{ s.code }}</div>
                <div class="ms-name">{{ s.name }}</div>
                <div class="ms-price" :class="priceClass(s.change_pct)">
                  {{ s.last_price != null ? '¥' + s.last_price.toFixed(1) : '--' }}
                  <span v-if="s.change_pct != null">{{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(1) }}%</span>
                </div>
              </div>
              <div v-if="matrixQ2.length === 0" class="q-empty">暂无</div>
            </div>
          </div>
          <div class="matrix-quadrant q-speculate">
            <div class="q-title">🟡 投机区</div>
            <div class="q-sub">质量一般 + 估值便宜</div>
            <div class="q-stocks">
              <div
                v-for="s in matrixQ3"
                :key="s.code"
                class="matrix-stock"
                @click="openStock(s.code)"
              >
                <div class="ms-code">{{ s.code }}</div>
                <div class="ms-name">{{ s.name }}</div>
                <div class="ms-price" :class="priceClass(s.change_pct)">
                  {{ s.last_price != null ? '¥' + s.last_price.toFixed(1) : '--' }}
                  <span v-if="s.change_pct != null">{{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(1) }}%</span>
                </div>
              </div>
              <div v-if="matrixQ3.length === 0" class="q-empty">暂无</div>
            </div>
          </div>
          <div class="matrix-quadrant q-avoid">
            <div class="q-title">🔴 回避区</div>
            <div class="q-sub">质量差 或 估值离谱</div>
            <div class="q-stocks">
              <div
                v-for="s in matrixQ4"
                :key="s.code"
                class="matrix-stock"
                @click="openStock(s.code)"
              >
                <div class="ms-code">{{ s.code }}</div>
                <div class="ms-name">{{ s.name }}</div>
                <div class="ms-price" :class="priceClass(s.change_pct)">
                  {{ s.last_price != null ? '¥' + s.last_price.toFixed(1) : '--' }}
                  <span v-if="s.change_pct != null">{{ s.change_pct > 0 ? '+' : '' }}{{ s.change_pct.toFixed(1) }}%</span>
                </div>
              </div>
              <div v-if="matrixQ4.length === 0" class="q-empty">暂无</div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- VIEW 3: Compact List -->
    <template v-if="viewMode === 'list'">
      <div class="list-table card">
        <table>
          <thead>
            <tr>
              <th @click="sortBy('code')">代码 {{ sortIcon('code') }}</th>
              <th @click="sortBy('name')">名称 {{ sortIcon('name') }}</th>
              <th @click="sortBy('sector')">行业 {{ sortIcon('sector') }}</th>
              <th @click="sortBy('last_price')">价格 {{ sortIcon('last_price') }}</th>
              <th @click="sortBy('change_pct')">涨跌 {{ sortIcon('change_pct') }}</th>
              <th @click="sortByDim('quality')">质量 {{ sortIconDim('quality') }}</th>
              <th @click="sortByDim('valuation')">估值 {{ sortIconDim('valuation') }}</th>
              <th @click="sortByDim('timing')">时机 {{ sortIconDim('timing') }}</th>
              <th @click="sortByDim('risk')">风险 {{ sortIconDim('risk') }}</th>
              <th @click="sortByDim('verdict')">综合 {{ sortIconDim('verdict') }}</th>
              <th @click="sortBy('report_count')">报告 {{ sortIcon('report_count') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="s in sortedStocks"
              :key="s.code"
              class="list-row"
              @click="openStock(s.code)"
            >
              <td class="cell-code">{{ s.code }}</td>
              <td class="cell-name">{{ s.name }}<span v-if="s.tags?.unread" class="tag-badge tag-unread" style="margin-left:6px">未读</span></td>
              <td class="cell-sector">{{ s.sector }}</td>
              <td :class="['cell-price', priceClass(s.change_pct)]">
                {{ s.last_price != null ? '¥' + s.last_price.toFixed(2) : '--' }}
              </td>
              <td :class="['cell-pct', priceClass(s.change_pct)]">
                {{ s.change_pct != null ? (s.change_pct > 0 ? '+' : '') + s.change_pct.toFixed(2) + '%' : '--' }}
              </td>
              <td><span :class="['dim-dot', 'dim-' + dim(s, 'quality')]"></span></td>
              <td><span :class="['dim-dot', 'dim-' + dim(s, 'valuation')]"></span></td>
              <td><span :class="['dim-dot', 'dim-' + dim(s, 'timing')]"></span></td>
              <td><span :class="['dim-dot', 'dim-' + dim(s, 'risk')]"></span></td>
              <td><span :class="['verdict-badge', 'verdict-' + (s.dimensions?.verdict || s.overall)]">{{ verdictLabel(s) }}</span></td>
              <td class="cell-reports">{{ s.report_count }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <div v-if="filteredStocks.length === 0 && !loading" class="card empty">
      没有匹配的股票。调整筛选条件试试。
    </div>
    <StockModal :show="showModal" :stock="selectedStock" @close="closeModal" />

    <!-- Trade Entry Modal -->
    <div v-if="showTradeModal" class="modal-overlay" @click.self="closeTradeModal">
      <div class="modal-panel trade-modal">
        <div class="modal-header">
          <h3>录入成交 — {{ tradeStock?.code }}</h3>
          <button class="modal-close" @click="closeTradeModal">×</button>
        </div>
        <div class="modal-body">
          <div class="form-row">
            <label>日期</label>
            <input type="date" v-model="tradeForm.date" />
          </div>
          <div class="form-row">
            <label>时间</label>
            <input type="time" v-model="tradeForm.time" />
          </div>
          <div class="form-row">
            <label>方向</label>
            <div class="btn-group">
              <button :class="{active: tradeForm.type === 'buy'}" @click="tradeForm.type = 'buy'">买入</button>
              <button :class="{active: tradeForm.type === 'sell'}" @click="tradeForm.type = 'sell'">卖出</button>
            </div>
          </div>
          <div class="form-row">
            <label>价格</label>
            <input type="number" v-model.number="tradeForm.price" step="0.01" placeholder="¥" />
          </div>
          <div class="form-row">
            <label>数量</label>
            <input type="number" v-model.number="tradeForm.quantity" step="100" placeholder="股" />
          </div>
          <div class="form-row">
            <label>备注</label>
            <input type="text" v-model="tradeForm.note" placeholder="可选" />
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn-primary" @click="submitTrade" :disabled="tradeSubmitting">
            {{ tradeSubmitting ? '...' : '确认录入' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch, shallowRef, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../../api.js'
import StockModal from '../../../components/StockModal.vue'
import SentimentPanel from '../../../components/SentimentPanel.vue'
import { usePersistentSet, readState, writeState, removeState, useScrollRestore } from '../../../composables/useSession.js'
import auth from '../../../composables/useAuth.js'
import statusCats from '../../../composables/useStatusCategories.js'

const route = useRoute()
const router = useRouter()
const canWrite = auth.canWrite

const stocks = shallowRef([])
const stockOrder = ref([])
const loading = ref(false)
const loadError = ref('')
const searchQuery = ref('')
const lastRefresh = ref(null)
const viewMode = ref('grouped')
const filterSector = ref('')
const filterVerdict = ref('')
const filterWatchlist = ref(false)
const filterHoldings = ref(false)
const filterExchange = ref('')  // '' = 全部；否则 'SH' / 'SZ' / 'BJ'
const exchanges = [
  { key: '', label: '全部' },
  { key: 'SH', label: '沪' },
  { key: 'SZ', label: '深' },
  { key: 'BJ', label: '北' }
]
const sortKey = ref('code')
const sortAsc = ref(true)
const selectedStock = ref(null)
const showModal = ref(false)

const dragState = ref(null)
const dropTarget = ref(null)

function normalizeSearchText(value) {
  return String(value || '').trim().toLowerCase()
}

function isSubsequence(needle, haystack) {
  let index = 0
  for (const char of haystack) {
    if (char === needle[index]) index += 1
    if (index === needle.length) return true
  }
  return false
}

function matchesSearch(stock, query) {
  if (!query) return true
  const code = normalizeSearchText(stock.code)
  const codeDigits = code.replace(/[^0-9a-z]/g, '')
  const name = normalizeSearchText(stock.name)
  return [name, code, codeDigits].some(text =>
    text.includes(query) || (query.length > 1 && isSubsequence(query, text))
  )
}

function orderedStocks(list, order) {
  const items = Array.isArray(list) ? list : []
  const orderIndex = new Map((Array.isArray(order) ? order : []).map((code, index) => [code, index]))
  return [...items].sort((a, b) => {
    const left = orderIndex.has(a.code) ? orderIndex.get(a.code) : Number.MAX_SAFE_INTEGER
    const right = orderIndex.has(b.code) ? orderIndex.get(b.code) : Number.MAX_SAFE_INTEGER
    return left - right
  })
}

function dragGroupKey(group, mode) {
  const key = mode === 'sector' ? (group.sector || '未分类') : group.key
  return `${mode}:${key}`
}

function cardDragClass(stock, group, mode, statusOpen) {
  const groupKey = dragGroupKey(group, mode)
  const inGroup = dropTarget.value?.groupKey === groupKey
  return {
    'status-card-open': statusOpen,
    dragging: dragState.value?.groupKey === groupKey && dragState.value?.code === stock.code,
    'drop-before': inGroup && dropTarget.value?.code === stock.code && dropTarget.value?.after === false,
    'drop-after': inGroup && dropTarget.value?.code === stock.code && dropTarget.value?.after === true,
  }
}

function dropAfter(event) {
  const rect = event.currentTarget.getBoundingClientRect()
  const offsetX = (event.clientX - rect.left) / rect.width
  const offsetY = (event.clientY - rect.top) / rect.height
  return Math.abs(offsetY - 0.5) > Math.abs(offsetX - 0.5)
    ? offsetY > 0.5
    : offsetX > 0.5
}

function onDragStart(event, stock, group, mode) {
  if (!canWrite.value) {
    event.preventDefault()
    return
  }
  const groupKey = dragGroupKey(group, mode)
  dragState.value = { code: stock.code, groupKey }
  dropTarget.value = null
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', stock.code)
}

function onDragOver(event, stock, group, mode) {
  if (!canWrite.value || !dragState.value) return
  const groupKey = dragGroupKey(group, mode)
  if (dragState.value.groupKey !== groupKey) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  dropTarget.value = { code: stock.code, groupKey, after: dropAfter(event) }
}

async function onDrop(event, stock, group, mode) {
  const drag = dragState.value
  if (!canWrite.value || !drag || drag.groupKey !== dragGroupKey(group, mode)) return
  event.preventDefault()
  const targetCode = stock.code
  if (drag.code === targetCode) {
    dragState.value = null
    dropTarget.value = null
    return
  }

  const visibleCodes = group.stocks.map(item => item.code)
  const withoutDragged = visibleCodes.filter(code => code !== drag.code)
  const targetIndex = withoutDragged.indexOf(targetCode)
  if (targetIndex === -1) return
  const after = dropTarget.value?.code === targetCode ? dropTarget.value.after : dropAfter(event)
  const nextVisible = [...withoutDragged]
  nextVisible.splice(targetIndex + (after ? 1 : 0), 0, drag.code)

  const visibleSet = new Set(visibleCodes)
  let visibleIndex = 0
  const previousStocks = stocks.value
  const previousOrder = [...stockOrder.value]
  const nextOrder = previousStocks.map(item => (
    visibleSet.has(item.code) ? nextVisible[visibleIndex++] : item.code
  ))
  nextOrder.push(...nextVisible.filter(code => !nextOrder.includes(code)))

  stocks.value = orderedStocks(previousStocks, nextOrder)
  stockOrder.value = nextOrder
  dragState.value = null
  dropTarget.value = null
  try {
    await api.dashboard.saveOrder(nextOrder)
  } catch (e) {
    console.error(e)
    stocks.value = previousStocks
    stockOrder.value = previousOrder
  }
}

function onDragEnd() {
  dragState.value = null
  dropTarget.value = null
}

// 滚动位置保存/恢复：手机切后台被刷新后回到上次浏览位置
const { restore: restoreScroll } = useScrollRestore('dash:scroll')
let restoredScroll = false

// Trade entry modal
const showTradeModal = ref(false)
const tradeStock = ref(null)
const tradeForm = ref({
  date: new Date().toISOString().slice(0, 10),
  time: '10:00',
  type: 'buy',
  price: 0,
  quantity: 0,
  note: '',
})
const tradeSubmitting = ref(false)

// 交易录入草稿：切后台被浏览器刷新后自动恢复正在填写的表单（6 小时内有效）
const savedTradeDraft = readState('dash:tradeDraft', null)
if (
  savedTradeDraft && savedTradeDraft.stockCode &&
  Date.now() - (savedTradeDraft.savedAt || 0) < 6 * 3600 * 1000
) {
  showTradeModal.value = true
  tradeStock.value = { code: savedTradeDraft.stockCode }
  tradeForm.value = { ...savedTradeDraft.form }
}
function persistTradeDraft() {
  if (!showTradeModal.value || !tradeStock.value?.code) return
  writeState('dash:tradeDraft', {
    stockCode: tradeStock.value.code,
    form: tradeForm.value,
    savedAt: Date.now(),
  })
}
watch([showTradeModal, tradeForm], persistTradeDraft, { deep: true })

// Status tag quick-edit（分类列表来自「设置」页配置，见 useStatusCategories）
const statusMenuCode = ref(null)
const statusOptions = statusCats.categories
const statusLabel = statusCats.statusLabel
const statusDesc = statusCats.statusDesc
const statusBadgeClass = statusCats.statusBadgeClass
function toggleStatusMenu(code) {
  statusMenuCode.value = statusMenuCode.value === code ? null : code
}
async function setStatus(stock, newStatus) {
  try {
    await api.stocks.updateStatus(stock.code, newStatus)
    stock.status = newStatus
    statusMenuCode.value = null
  } catch (e) {
    console.error(e)
    alert('更新失败')
  }
}

// Close status menu when clicking outside
const dashboardRef = ref(null)
function handleDocClick(e) {
  if (statusMenuCode.value && dashboardRef.value) {
    const openCard = dashboardRef.value.querySelector('.status-dropdown-open')
    if (openCard && !openCard.contains(e.target)) {
      statusMenuCode.value = null
    }
  }
}
onMounted(() => {
  document.addEventListener('click', handleDocClick)
})
onUnmounted(() => {
  document.removeEventListener('click', handleDocClick)
})

const groupMode = ref('status')
const views = [
  { key: 'grouped', label: '分组' },
  { key: 'matrix', label: '矩阵' },
  { key: 'list', label: '列表' }
]

const groupModes = [
  { key: 'status', label: '状态' },
  { key: 'sector', label: '行业' },
  { key: 'rating', label: '评级' }
]

// 页面上下文同步到 URL（?view= / ?group= / ?watchlist= / ?holdings=），
// 手机切后台被浏览器刷新后仍能恢复视图与筛选
if (route.query.view && views.some(v => v.key === route.query.view)) {
  viewMode.value = route.query.view
}
if (route.query.group && groupModes.some(g => g.key === route.query.group)) {
  groupMode.value = route.query.group
}
if (route.query.watchlist === '1') filterWatchlist.value = true
if (route.query.holdings === '1') filterHoldings.value = true
if (exchanges.some(e => e.key && e.key === route.query.exchange)) {
  filterExchange.value = route.query.exchange
}

// 若 URL 没有上下文（例如从详情页返回“/”），回退到最近一次的会话记录
const hasUrlContext = !!(route.query.view || route.query.group || route.query.watchlist || route.query.holdings || route.query.exchange)
if (!hasUrlContext) {
  const savedContext = readState('dash:context', null)
  if (savedContext) {
    if (views.some(v => v.key === savedContext.view)) viewMode.value = savedContext.view
    if (groupModes.some(g => g.key === savedContext.group)) groupMode.value = savedContext.group
    if (savedContext.watchlist) filterWatchlist.value = true
    if (savedContext.holdings) filterHoldings.value = true
    if (exchanges.some(e => e.key && e.key === savedContext.exchange)) filterExchange.value = savedContext.exchange
  }
}

function syncUrlState() {
  const q = { view: viewMode.value, group: groupMode.value }
  if (filterWatchlist.value) q.watchlist = '1'
  if (filterHoldings.value) q.holdings = '1'
  if (filterExchange.value) q.exchange = filterExchange.value
  if (showModal.value && selectedStock.value?.code) q.stock = selectedStock.value.code
  router.replace({ query: q })
  writeState('dash:context', {
    view: viewMode.value,
    group: groupMode.value,
    watchlist: filterWatchlist.value,
    holdings: filterHoldings.value,
    exchange: filterExchange.value,
  })
}
watch([viewMode, groupMode, filterWatchlist, filterHoldings, filterExchange], syncUrlState)

// 分组折叠状态保存到 sessionStorage，刷新后不重置
const collapsedGroups = usePersistentSet('dash:collapsed')
const hasSavedCollapse = readState('dash:collapsed', null) !== null
let firstLoadDone = false
let autoTimer = null
function toggleGroup(key) {
  if (collapsedGroups.value.has(key)) {
    collapsedGroups.value.delete(key)
  } else {
    collapsedGroups.value.add(key)
  }
}

const holdingsMap = ref({})

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    console.log('[Dashboard] Loading...')
    const [data, hList] = await Promise.all([
      api.dashboard.get(),
      api.holdings.list().catch(() => [])
    ])
    if (!data || !Array.isArray(data.stocks)) {
      throw new Error('看板响应格式错误')
    }
    console.log('[Dashboard] API returned', data.stocks?.length || 0, 'stocks')
    console.log('[Dashboard] data type:', typeof data, 'isArray:', Array.isArray(data), 'keys:', Object.keys(data || {}))
    console.log('[Dashboard] data.stocks type:', typeof data.stocks, 'isArray:', Array.isArray(data.stocks), 'length:', data.stocks?.length)
    stockOrder.value = Array.isArray(data.stock_order) ? data.stock_order : []
    stocks.value = orderedStocks(data.stocks, stockOrder.value)
    lastRefresh.value = data.price_data_time || data.last_update
    const requestedStock = typeof route.query.stock === 'string' ? route.query.stock : ''
    if (requestedStock) {
      const stock = stocks.value.find(s => s.code === requestedStock)
      if (stock) {
        selectedStock.value = stock
        showModal.value = true
      }
    }
    // Build holdings map
    const map = {}
    for (const h of Array.isArray(hList) ? hList : []) {
      map[h.code] = h
    }
    holdingsMap.value = map
    // 首次使用（无保存记录）时默认折叠所有分组；之后记住用户选择
    if (!firstLoadDone && !hasSavedCollapse) {
      firstLoadDone = true
      const statusSet = new Set(stocks.value.map(s => 'status-' + (s.status || 'neutral')))
      const sectorSet = new Set(stocks.value.map(s => 'sector-' + (s.sector || '未分类')))
      const ratingSet = new Set()
      for (const s of stocks.value) {
        const v = s.dimensions?.verdict || s.overall || 'none'
        ratingSet.add('rating-' + v)
      }
      for (const key of [...statusSet, ...sectorSet, ...ratingSet]) {
        collapsedGroups.value.add(key)
      }
    }
  } catch (e) {
    console.error(e)
    loadError.value = e?.response?.data?.detail || e?.message || '网络错误'
  } finally {
    loading.value = false
    if (!restoredScroll) {
      restoredScroll = true
      nextTick(() => restoreScroll())
    }
  }
}

async function refreshPrices() {
  loading.value = true
  try {
    await api.prices.refresh()
    await load()
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

function startAutoRefresh() {
  autoTimer = setInterval(() => load(), 30000)
}
function stopAutoRefresh() {
  if (autoTimer) { clearInterval(autoTimer); autoTimer = null }
}

function openStock(code) {
  notePopoverCode.value = null
  const stock = stocks.value.find(s => s.code === code)
  if (stock) {
    selectedStock.value = stock
    showModal.value = true
    syncUrlState()
  }
}

// ── 笔记预览弹层 ──
const notePopoverCode = ref(null)
const notePopoverCache = ref({})
const notePopoverLoading = ref(false)
async function toggleNotePopover(s) {
  if (notePopoverCode.value === s.code) { notePopoverCode.value = null; return }
  notePopoverCode.value = s.code
  if (!notePopoverCache.value[s.code]) {
    notePopoverLoading.value = true
    try {
      const r = await api.stocks.getNotes(s.code)
      notePopoverCache.value[s.code] = (r.notes || []).slice(0, 5)
    } catch {
      notePopoverCache.value[s.code] = []
    } finally {
      notePopoverLoading.value = false
    }
  }
}
function closeModal() {
  // StockPanel 打开时已向后端标记已读，这里同步清除本地未读角标
  if (selectedStock.value?.tags) selectedStock.value.tags.unread = false
  showModal.value = false
  selectedStock.value = null
  syncUrlState()
}

// ── Trade Entry ──
function openTradeModal(stock, presetType = 'buy', presetPrice = null) {
  tradeStock.value = stock
  tradeForm.value = {
    date: new Date().toISOString().slice(0, 10),
    time: new Date().toTimeString().slice(0, 5),
    type: presetType,
    price: presetPrice ?? stock?.last_price ?? 0,
    quantity: 100,
    note: '',
  }
  showTradeModal.value = true
}
function closeTradeModal() {
  showTradeModal.value = false
  tradeStock.value = null
  removeState('dash:tradeDraft')
}
async function submitTrade() {
  if (!tradeStock.value) return
  tradeSubmitting.value = true
  try {
    await api.holdings.addTrade(tradeStock.value.code, {
      ...tradeForm.value,
      time: tradeForm.value.time + ':00',
    })
    closeTradeModal()
    await load()  // Refresh holdings
  } catch (e) {
    alert('录入失败: ' + e.message)
  } finally {
    tradeSubmitting.value = false
  }
}

// ── Filtered stocks ──
const filteredStocks = computed(() => {
  const query = normalizeSearchText(searchQuery.value)
  const result = stocks.value.filter(s => {
    if (!matchesSearch(s, query)) return false
    if (filterExchange.value && !(s.code || '').endsWith('.' + filterExchange.value)) return false
    if (filterSector.value && s.sector !== filterSector.value) return false
    const verdict = s.dimensions?.verdict || s.overall
    if (filterVerdict.value && verdict !== filterVerdict.value) return false
    if (filterWatchlist.value && !s.watchlist) return false
    if (filterHoldings.value) {
      const h = holdingsMap.value[s.code]
      if (!h || h.quantity <= 0) return false
    }
    return true
  })
  console.log('[Dashboard] filteredStocks:', result.length, 'of', stocks.value.length,
    'exchange=', filterExchange.value, 'sector=', filterSector.value, 'verdict=', filterVerdict.value,
    'watchlist=', filterWatchlist.value, 'holdings=', filterHoldings.value)
  return result
})

// ── Holdings Summary ──
const holdingsSummary = computed(() => {
  let count = 0
  let marketValue = 0
  let cost = 0
  let realized = 0
  for (const s of stocks.value) {
    const h = holdingsMap.value[s.code]
    if (!h) continue
    realized += h.realized_pnl || 0
    if (h.quantity <= 0) continue
    count++
    const price = s.last_price || 0
    marketValue += h.quantity * price
    cost += h.quantity * h.avg_cost
  }
  const pnl = marketValue - cost
  const pnlPct = cost > 0 ? (pnl / cost) * 100 : 0
  return { count, marketValue, cost, pnl, pnlPct, realized }
})

const sectors = computed(() => {
  const set = new Set(stocks.value.map(s => s.sector).filter(Boolean))
  return Array.from(set).sort()
})

// ── Status groups ──
const statusGroups = computed(() => {
  const cats = statusCats.categories.value
  const known = new Set(cats.map(c => c.key))
  const groups = cats.map(c => ({
    key: c.key,
    label: c.label,
    stocks: filteredStocks.value.filter(s => (s.status || 'unassessed') === c.key)
  })).filter(g => g.stocks.length > 0)
  // 内置「无分类」组：收纳 status 不在配置列表中的股票（含被删分类迁入的 none
  // 和未知/残留状态），仅非空时显示，排在最后
  const rest = filteredStocks.value.filter(s => !known.has(s.status || 'unassessed'))
  if (rest.length > 0) {
    groups.push({ key: statusCats.NONE_KEY, label: statusCats.NONE_LABEL, stocks: rest })
  }
  return groups
})

// ── Rating groups (default) ──
const ratingGroups = computed(() => {
  const order = ['green', 'yellow', 'red', 'none']
  const labels = { green: '看好', yellow: '观望', red: '回避', none: '未评级' }
  return order.map(key => ({
    key,
    label: labels[key],
    stocks: filteredStocks.value.filter(s => {
      const v = s.dimensions?.verdict || s.overall
      return v === key
    })
  })).filter(g => g.stocks.length > 0)
})

// ── Sector groups ──
const sectorGroups = computed(() => {
  const map = {}
  for (const s of filteredStocks.value) {
    const sec = s.sector || '未分类'
    if (!map[sec]) map[sec] = []
    map[sec].push(s)
  }
  return Object.entries(map)
    .map(([sector, stocks]) => ({ sector, stocks }))
    .sort((a, b) => b.stocks.length - a.stocks.length)
})

// ── Matrix view ──
function isAssessed(s) {
  const q = s.dimensions?.quality || s.tags?.moat || s.tags?.fundamental || 'none'
  const v = s.dimensions?.valuation || s.tags?.valuation || 'none'
  return q !== 'none' && v !== 'none'
}
function isGoodQuality(s) {
  const q = s.dimensions?.quality || s.tags?.moat || s.tags?.fundamental || 'none'
  return q === 'green'
}
function isCheap(s) {
  const v = s.dimensions?.valuation || s.tags?.valuation || 'none'
  return v === 'green'
}
function isExpensive(s) {
  const v = s.dimensions?.valuation || s.tags?.valuation || 'none'
  return v === 'red'
}

const matrixQ1 = computed(() => filteredStocks.value.filter(s => isAssessed(s) && isGoodQuality(s) && isCheap(s)))
const matrixQ2 = computed(() => filteredStocks.value.filter(s => isAssessed(s) && isGoodQuality(s) && !isCheap(s)))
const matrixQ3 = computed(() => filteredStocks.value.filter(s => isAssessed(s) && !isGoodQuality(s) && isCheap(s)))
const matrixQ4 = computed(() => filteredStocks.value.filter(s => isAssessed(s) && !isGoodQuality(s) && !isCheap(s)))
const unassessedStocks = computed(() => filteredStocks.value.filter(s => !isAssessed(s)))

// ── List view ──
const dimOrder = { green: 3, yellow: 2, red: 1, none: 0 }

function sortBy(key) {
  if (sortKey.value === key) {
    sortAsc.value = !sortAsc.value
  } else {
    sortKey.value = key
    sortAsc.value = true
  }
}
function sortByDim(dimKey) {
  const key = 'dim:' + dimKey
  if (sortKey.value === key) {
    sortAsc.value = !sortAsc.value
  } else {
    sortKey.value = key
    sortAsc.value = true
  }
}
function sortIcon(key) {
  if (sortKey.value !== key) return ''
  return sortAsc.value ? '↑' : '↓'
}
function sortIconDim(dimKey) {
  if (sortKey.value !== 'dim:' + dimKey) return ''
  return sortAsc.value ? '↑' : '↓'
}
const sortedStocks = computed(() => {
  const arr = [...filteredStocks.value]
  const key = sortKey.value
  arr.sort((a, b) => {
    let av, bv
    if (key.startsWith('dim:')) {
      const dk = key.slice(4)
      av = dimOrder[dim(a, dk)] ?? 0
      bv = dimOrder[dim(b, dk)] ?? 0
    } else {
      av = a[key]
      bv = b[key]
      if (av == null) av = -Infinity
      if (bv == null) bv = -Infinity
    }
    return sortAsc.value ? (av > bv ? 1 : -1) : (av > bv ? -1 : 1)
  })
  return arr
})

// ── Helpers ──
function dim(s, key) {
  return s.dimensions?.[key] || s.tags?.[key] || 'none'
}
function verdictLabel(s) {
  const v = s.dimensions?.verdict || s.overall
  const labels = { green: '看好', yellow: '观望', red: '回避', none: '-' }
  return labels[v] || '-'
}
// 最后浏览时间：超过设置页 stale_view_days（0=关闭）未浏览时闪烁提醒；从未浏览不显示不闪烁
const staleViewDays = computed(() => auth.config.value?.stale_view_days ?? 7)
function lastViewedInfo(s) {
  if (!auth.isAdmin.value) return null
  const ts = s.last_viewed
  if (!ts) return null
  const t = new Date(ts)
  if (Number.isNaN(t.getTime())) return null
  const diffMs = Date.now() - t.getTime()
  const days = diffMs / 86400000
  let text
  if (days >= 1) text = `${Math.floor(days)}天前`
  else if (diffMs >= 3600000) text = `${Math.floor(diffMs / 3600000)}小时前`
  else text = '刚刚'
  const threshold = staleViewDays.value
  return { text, stale: threshold > 0 && days > threshold, full: t.toLocaleString() }
}

function priceClass(pct) {
  if (pct == null) return ''
  return pct >= 0 ? 'up' : 'down'
}

// 价格阶梯迷你仪表数据：左端最近买档、右端最近卖档，圆点 = 现价在两档间的位置。
// 单边只有一档时退化为文字小标签；触及任意档 → triggered（红点高亮），临近 → near（黄点）。
function ladderGauge(s) {
  const h = s.ladder_hint
  if (!h || s.last_price == null || s.last_price <= 0) return null
  const pctOf = (b) => `${b.diff_pct > 0 ? '+' : ''}${b.diff_pct.toFixed(1)}%`
  const stateOf = (states) => h.triggered > 0 ? 'triggered' : (states.includes('near') ? 'near' : 'ok')
  const buy = h.next_buy
  const sell = h.next_sell
  if (buy && sell) {
    const span = sell.price - buy.price
    const pos = span > 0 ? Math.min(100, Math.max(0, (s.last_price - buy.price) / span * 100)) : 50
    return {
      single: false,
      buyText: buy.price.toFixed(2),
      sellText: sell.price.toFixed(2),
      pos,
      state: stateOf([buy.state, sell.state]),
      tooltip: `买入 ¥${buy.price.toFixed(2)} (${pctOf(buy)}) · 卖出 ¥${sell.price.toFixed(2)} (${pctOf(sell)})${h.triggered > 0 ? ` · ⚡${h.triggered} 档已触及` : ''}`,
    }
  }
  const one = sell || buy
  if (!one) return null
  const side = sell ? '卖' : '买'
  return {
    single: true,
    text: `${side} ${one.price.toFixed(2)} (${pctOf(one)})`,
    state: stateOf([one.state]),
    tooltip: `${sell ? '卖出' : '买入'} ¥${one.price.toFixed(2)} (${pctOf(one)})${h.triggered > 0 ? ` · ⚡${h.triggered} 档已触及` : ''}`,
  }
}
function fmtDate(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  return `${d.getMonth() + 1}/${d.getDate()}`
}
function fmtTime(iso) {
  if (!iso) return '-'
  const d = new Date(iso)
  return `${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`
}
function isExpired(iso) {
  return iso && (Date.now() - new Date(iso).getTime()) > 7 * 86400000
}

onMounted(() => {
  load()
  startAutoRefresh()
})
onUnmounted(stopAutoRefresh)
</script>

<style scoped>
.dash-header { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; flex-wrap: wrap; }

.view-tabs { display: flex; gap: 2px; background: #0f172a; padding: 3px; border-radius: 6px; flex-shrink: 0; }
.view-tabs.mini .tab { padding: 3px 10px; border-radius: 4px; font-size: 12px; }
.tab { padding: 6px 14px; border-radius: 6px; font-size: 13px; cursor: pointer; background: transparent; color: #94a3b8; border: none; }
.tab.active { background: #1e3a5f; color: #60a5fa; font-weight: 600; }

.toolbar-inline { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.btn-holdings { display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; border-radius: 6px; background: #1e3a5f; color: #60a5fa; font-size: 12px; font-weight: 500; text-decoration: none; transition: background 0.15s; }
.btn-holdings:hover { background: #2563eb; color: white; }
.hs-link { margin-left: auto; padding: 3px 10px; border-radius: 5px; background: #1e293b; color: #60a5fa; font-size: 12px; font-weight: 500; text-decoration: none; transition: background 0.15s; white-space: nowrap; }
.hs-link:hover { background: #334155; color: #93c5fd; }

.anomaly-link {
  font-size: 12px;
  color: #fbbf24;
  text-decoration: none;
  padding: 4px 10px;
  background: #1e293b;
  border-radius: 4px;
  margin-right: 8px;
  transition: background 0.15s;
  white-space: nowrap;
}
.anomaly-link:hover {
  background: #334155;
}

.group-tabs { display: flex; gap: 2px; background: #0f172a; padding: 2px; border-radius: 5px; flex-shrink: 0; }
.group-tab { padding: 3px 8px; border-radius: 4px; font-size: 11px; cursor: pointer; background: transparent; color: #94a3b8; border: 1px solid #334155; white-space: nowrap; }
.group-tab.active { background: #1e3a5f; color: #60a5fa; border-color: #1e3a5f; font-weight: 600; }

.filter-check { display: flex; align-items: center; gap: 3px; font-size: 12px; color: #94a3b8; cursor: pointer; white-space: nowrap; }
.filter-check input { accent-color: #3b82f6; width: 14px; height: 14px; }

.search-box { display: flex; align-items: center; gap: 5px; min-width: 190px; background: #0f172a; border: 1px solid #334155; border-radius: 5px; padding: 0 6px; }
.search-box input { min-width: 0; flex: 1; border: 0; outline: none; background: transparent; color: #e2e8f0; font-size: 12px; padding: 5px 0; }
.search-box input::placeholder { color: #64748b; }
.search-icon { font-size: 11px; opacity: .75; }
.search-clear { border: 0; background: transparent; color: #94a3b8; cursor: pointer; padding: 0 2px; line-height: 1; }
.search-clear:hover { color: #e2e8f0; }

/* ── Grouped view ── */
.sector-group { margin-bottom: 20px; }
.sector-header { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; cursor: pointer; user-select: none; }
.collapse-icon { font-size: 12px; color: #64748b; margin-left: auto; }
.sector-name { font-size: 15px; font-weight: 600; color: #e2e8f0; }
.sector-count { font-size: 12px; color: #64748b; }

.stock-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); gap: 12px; }

.stock-card { cursor: pointer; transition: transform 0.12s, border-color 0.12s; padding: 14px; position: relative; min-width: 0; max-width: 100%; }
.stock-card:hover { transform: translateY(-1px); border-color: #3b82f6; }
.stock-card[draggable="true"] { cursor: grab; }
.stock-card.dragging { opacity: .5; }
.stock-card.drop-before, .stock-card.drop-after { outline: 2px dashed #60a5fa; outline-offset: -2px; }

.stock-main { margin-bottom: 10px; }
.stock-title-row { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }
.stock-code { font-size: 14px; font-weight: 600; color: #60a5fa; }
.stock-name { font-size: 15px; font-weight: 600; color: #e2e8f0; }
.stock-sector { font-size: 11px; color: #64748b; }

.stock-price-row { display: flex; align-items: baseline; gap: 8px; margin-bottom: 8px; }
.price-current { font-size: 22px; font-weight: 700; }
.price-change { font-size: 13px; font-weight: 500; }
.up { color: #f87171; }
.down { color: #34d399; }

.stock-dims { display: flex; gap: 6px; margin-bottom: 8px; }
.dim-badge { display: inline-block; padding: 1px 6px; border-radius: 3px; font-size: 11px; font-weight: 600; }
.dim-green { background: #064e3b; color: #34d399; }
.dim-yellow { background: #713f12; color: #fbbf24; }
.dim-red { background: #7f1d1d; color: #f87171; }
.dim-none { background: #334155; color: #64748b; }

.verdict-badge { display: inline-block; padding: 1px 8px; border-radius: 3px; font-size: 11px; font-weight: 600; }
.verdict-green { background: #064e3b; color: #34d399; }
.verdict-yellow { background: #713f12; color: #fbbf24; }
.verdict-red { background: #7f1d1d; color: #f87171; }
.verdict-none { background: #334155; color: #64748b; }

.tag-badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap; }
.tag-core_position { background: rgba(168, 85, 247, 0.15); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.3); }
.tag-tracking { background: rgba(6, 182, 212, 0.15); color: #22d3ee; border: 1px solid rgba(6, 182, 212, 0.25); }
.tag-bullish { background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.25); }
.tag-neutral { background: rgba(148, 163, 184, 0.15); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.25); }
.tag-waiting { background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.25); }
.tag-avoid { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.25); }
.tag-no_interest { background: rgba(100, 116, 139, 0.15); color: #64748b; border: 1px solid rgba(100, 116, 139, 0.25); }
.tag-blacklist { background: rgba(127, 29, 29, 0.25); color: #fca5a5; border: 1px solid rgba(127, 29, 29, 0.4); }
.tag-archive { background: rgba(71, 85, 105, 0.2); color: #64748b; border: 1px solid rgba(71, 85, 105, 0.3); }
.tag-green { background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.25); }
.tag-yellow { background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.25); }
.tag-red { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.25); }
.tag-none { background: rgba(100, 116, 139, 0.15); color: #64748b; border: 1px solid rgba(100, 116, 139, 0.25); }
.tag-watch { background: rgba(96, 165, 250, 0.15); color: #60a5fa; border: 1px solid rgba(96, 165, 250, 0.25); }
.tag-unread { background: rgba(248, 113, 113, 0.15); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.35); }

.marks-section { border-top: 1px solid #334155; padding-top: 8px; margin-bottom: 8px; }

/* 笔记预览（固定高度，不撑大卡片） */
.note-preview {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  margin-bottom: 8px;
  padding: 3px 8px;
  background: rgba(96, 165, 250, 0.06);
  border: 1px solid rgba(96, 165, 250, 0.15);
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
  overflow: hidden;
}
.note-preview:hover { background: rgba(96, 165, 250, 0.12); border-color: rgba(96, 165, 250, 0.35); }
.note-preview-icon { flex-shrink: 0; font-size: 11px; }
.note-preview-text {
  flex: 1;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.note-preview:hover .note-preview-text { color: #cbd5e1; }
.note-preview-time { flex-shrink: 0; color: #475569; font-size: 11px; }

/* 笔记弹出小框 */
.note-popover {
  position: absolute;
  left: 8px;
  right: 8px;
  top: 40px;
  z-index: 30;
  background: #1a2436;
  border: 1px solid #3b82f6;
  border-radius: 10px;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.5);
  cursor: default;
}
.note-popover-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px solid #334155;
  font-size: 13px;
  font-weight: 600;
}
.note-popover-close {
  background: transparent;
  border: none;
  color: #64748b;
  font-size: 16px;
  padding: 0 4px;
  line-height: 1;
}
.note-popover-close:hover { color: #e2e8f0; }
.note-popover-body { max-height: 220px; overflow-y: auto; padding: 6px 12px 10px; }
.note-popover-empty { color: #475569; font-size: 12px; text-align: center; padding: 14px 0; }
.note-popover-item { padding: 8px 0; border-bottom: 1px dashed #334155; }
.note-popover-item:last-child { border-bottom: none; }
.note-popover-item-time { font-size: 11px; color: #64748b; margin-bottom: 3px; }
.note-popover-item-content { font-size: 13px; color: #e2e8f0; line-height: 1.6; white-space: pre-wrap; word-break: break-word; }
.mark-row { display: flex; align-items: center; gap: 8px; padding: 3px 0; font-size: 12px; }
.mark-label { color: #94a3b8; min-width: 50px; }
.mark-target { font-weight: 600; color: #e2e8f0; }
.mark-time { color: #475569; font-size: 11px; font-variant-numeric: tabular-nums; }
.mark-diff { font-size: 11px; }
/* 价格阶梯迷你仪表：嵌在价格行右侧空白处，不增加卡片高度 */
.ladder-gauge { margin-left: auto; display: flex; align-items: center; align-self: center; gap: 4px; min-width: 0; }
.lg-bound { font-size: 10px; font-variant-numeric: tabular-nums; }
.lg-buy { color: #f87171; }
.lg-sell { color: #4ade80; }
.lg-track { position: relative; width: 72px; height: 4px; border-radius: 2px; background: #334155; flex: none; }
.lg-dot { position: absolute; top: 50%; width: 8px; height: 8px; border-radius: 50%; transform: translate(-50%, -50%); background: #60a5fa; transition: left 0.3s; }
.lg-dot-near { background: #fbbf24; }
.lg-dot-triggered { background: #f87171; box-shadow: 0 0 6px #f87171; }
.lg-single { margin-left: auto; font-size: 11px; color: #94a3b8; font-variant-numeric: tabular-nums; }
.lg-single.lg-dot-near { color: #fbbf24; }
.lg-single.lg-dot-triggered { color: #f87171; font-weight: 600; }

.stock-footer { display: flex; gap: 12px; font-size: 11px; color: #64748b; border-top: 1px solid #334155; padding-top: 8px; }
.stock-footer .expired { color: #f87171; }
.stock-footer .last-viewed { margin-left: auto; }
.stock-footer .last-viewed.stale { color: #fbbf24; animation: lv-blink 1.2s ease-in-out infinite; }
@keyframes lv-blink { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }

/* ── Holdings ── */
.holdings-section { margin-top: 8px; padding: 8px 0; border-top: 1px dashed #334155; }
.holdings-row { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.holdings-label { color: #64748b; min-width: 32px; }
.holdings-value { color: #e2e8f0; }
.holdings-value.t-profit { color: #22c55e; }
.holdings-value.price-tag { cursor: pointer; color: #60a5fa; text-decoration: underline; text-decoration-style: dotted; }
.holdings-value.price-tag:hover { color: #93c5fd; }
.holdings-pnl { font-size: 11px; margin-left: auto; }
.holdings-pnl.up { color: #22c55e; }
.holdings-pnl.down { color: #ef4444; }

.trade-btn {
  margin-left: auto;
  background: transparent;
  border: 1px solid #475569;
  color: #94a3b8;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  cursor: pointer;
}
.trade-btn:hover { border-color: #3b82f6; color: #3b82f6; }

/* ── Trade Modal ── */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 16px;
}
.trade-modal {
  background: #0f172a;
  border: 1px solid #334155;
  border-radius: 10px;
  width: 100%;
  max-width: 380px;
  max-height: 90vh;
  overflow-y: auto;
}
.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
  border-bottom: 1px solid #334155;
}
.modal-header h3 { margin: 0; font-size: 15px; color: #e2e8f0; }
.modal-close {
  background: transparent;
  border: none;
  color: #64748b;
  font-size: 20px;
  cursor: pointer;
}
.modal-body { padding: 16px; }
.form-row { margin-bottom: 14px; }
.form-row label { display: block; font-size: 12px; color: #94a3b8; margin-bottom: 4px; }
.form-row input {
  width: 100%;
  padding: 8px 10px;
  background: #1e293b;
  border: 1px solid #334155;
  border-radius: 6px;
  color: #e2e8f0;
  font-size: 14px;
  box-sizing: border-box;
}
.form-row input:focus { outline: none; border-color: #3b82f6; }
.btn-group { display: flex; gap: 8px; }
.btn-group button {
  flex: 1;
  padding: 8px;
  background: #1e293b;
  border: 1px solid #334155;
  color: #94a3b8;
  border-radius: 6px;
  cursor: pointer;
}
.btn-group button.active {
  background: #1e40af;
  border-color: #3b82f6;
  color: #fff;
}
.modal-footer {
  padding: 0 16px 16px;
  display: flex;
  justify-content: flex-end;
}
.btn-primary {
  padding: 10px 20px;
  background: #3b82f6;
  border: none;
  border-radius: 6px;
  color: #fff;
  font-size: 14px;
  cursor: pointer;
}
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }

.unassessed-banner { margin-bottom: 16px; padding: 12px 16px; border: 1px dashed #475569; }
.ua-title { font-size: 14px; font-weight: 600; color: #94a3b8; margin-bottom: 10px; }
.ua-stocks { display: flex; flex-wrap: wrap; gap: 6px; }

/* ── Matrix view ── */
.matrix-container { display: flex; gap: 12px; }
.matrix-labels { display: flex; flex-direction: column; justify-content: center; align-items: center; width: 30px; flex-shrink: 0; }
.matrix-y-label { writing-mode: vertical-rl; text-orientation: mixed; font-size: 13px; color: #94a3b8; font-weight: 600; }
.matrix-y-label-bottom { writing-mode: vertical-rl; text-orientation: mixed; font-size: 13px; color: #94a3b8; margin-top: auto; }

.matrix-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; flex: 1; }
.matrix-x-labels { grid-column: 1 / -1; display: flex; justify-content: space-between; font-size: 12px; color: #64748b; padding: 0 8px; }

.matrix-quadrant { border: 1px solid #334155; border-radius: 10px; padding: 12px; min-height: 160px; }
.matrix-quadrant.q-accumulate { background: rgba(6, 78, 59, 0.15); border-color: #064e3b; }
.matrix-quadrant.q-hold { background: rgba(30, 58, 95, 0.15); border-color: #1e3a5f; }
.matrix-quadrant.q-speculate { background: rgba(113, 63, 18, 0.15); border-color: #713f12; }
.matrix-quadrant.q-avoid { background: rgba(127, 29, 29, 0.15); border-color: #7f1d1d; }

.q-title { font-size: 14px; font-weight: 700; margin-bottom: 2px; }
.q-sub { font-size: 11px; color: #64748b; margin-bottom: 8px; }
.q-stocks { display: flex; flex-wrap: wrap; gap: 6px; }
.q-empty { font-size: 12px; color: #64748b; font-style: italic; }

.matrix-stock { background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 8px 10px; cursor: pointer; min-width: 100px; }
.matrix-stock:hover { border-color: #3b82f6; }
.ms-code { font-size: 12px; font-weight: 600; color: #60a5fa; }
.ms-name { font-size: 11px; color: #94a3b8; margin-bottom: 2px; }
.ms-price { font-size: 13px; font-weight: 600; }

/* ── List view ── */
.list-table { padding: 0; overflow-x: auto; }
.list-table table { width: 100%; border-collapse: collapse; font-size: 13px; }
.list-table th { text-align: left; padding: 10px 12px; color: #94a3b8; font-weight: 600; border-bottom: 1px solid #334155; cursor: pointer; user-select: none; white-space: nowrap; }
.list-table th:hover { color: #e2e8f0; }
.list-table td { padding: 8px 12px; border-bottom: 1px solid #1e293b; white-space: nowrap; }
.list-row { cursor: pointer; }
.list-row:hover { background: #1e293b; }

.cell-code { font-weight: 600; color: #60a5fa; }
.cell-name { color: #e2e8f0; }
.cell-sector { color: #94a3b8; font-size: 12px; }
.cell-price { font-weight: 600; }
.cell-pct { font-weight: 500; }
.cell-reports { color: #64748b; }

.dim-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; }

.empty { text-align: center; padding: 40px; color: #64748b; }
.load-error { color: #b91c1c; }
.retry-btn { margin-left: 12px; padding: 4px 14px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; cursor: pointer; }

/* Mobile */
@media (max-width: 768px) {
  .dash-header { gap: 6px; }
  .toolbar-inline { gap: 4px; width: 100%; justify-content: flex-end; }
  .view-tabs.mini .tab { padding: 3px 8px; font-size: 11px; }
  .group-tab { padding: 2px 6px; font-size: 10px; }
  .filter-check { font-size: 11px; }
  .search-box { flex: 1; width: 100%; min-width: 0; order: -1; }
  .search-box input { width: 100%; font-size: 16px; }
  .stock-grid { grid-template-columns: 1fr; gap: 10px; }
  .stock-card { padding: 14px; }
  .stock-title-row { gap: 6px; }
  .stock-code { font-size: 15px; }
  .stock-name { font-size: 16px; }
  .stock-sector { font-size: 11px; }
  .price-current { font-size: 24px; }
  .price-change { font-size: 14px; }
  .stock-dims { gap: 6px; }
  .dim-badge { padding: 2px 8px; font-size: 12px; }
  .matrix-container { flex-direction: column; }
  .matrix-labels { display: none; }
  .matrix-grid { grid-template-columns: 1fr; }
  .list-table { font-size: 13px; }
  .list-table th, .list-table td { padding: 8px 10px; }
  .holdings-summary-bar { font-size: 12px; gap: 8px; padding: 8px 10px; }
}

/* ── Holdings Summary Bar ── */
.holdings-summary-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 8px 14px;
  background: #0f172a;
  border: 1px solid #1e293b;
  border-radius: 8px;
  margin-bottom: 12px;
  font-size: 13px;
  flex-wrap: wrap;
}
.holdings-summary-bar .hs-label { font-weight: 600; color: #60a5fa; }
.holdings-summary-bar .hs-item { color: #94a3b8; white-space: nowrap; }
.holdings-summary-bar .hs-pnl { font-weight: 600; }
.holdings-summary-bar .t-profit { color: #fbbf24; font-weight: 600; }

/* ── Status badge & dropdown ── */
.status-badge {
  font-size: 11px;
  padding: 2px 10px;
  border-radius: 999px;
  cursor: pointer;
  user-select: none;
  transition: opacity 0.15s;
  white-space: nowrap;
  font-weight: 600;
}
.status-badge:hover { opacity: 0.8; }
.status-core_position { background: rgba(168, 85, 247, 0.2); color: #c084fc; border: 1px solid rgba(168, 85, 247, 0.3); }
.status-tracking { background: rgba(6, 182, 212, 0.15); color: #22d3ee; border: 1px solid rgba(6, 182, 212, 0.25); }
.status-bullish { background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.25); }
.status-neutral { background: rgba(148, 163, 184, 0.15); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.25); }
.status-waiting { background: rgba(251, 191, 36, 0.15); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.25); }
.status-avoid { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.25); }
.status-no_interest { background: rgba(100, 116, 139, 0.15); color: #64748b; border: 1px solid rgba(100, 116, 139, 0.25); }
.status-blacklist { background: rgba(127, 29, 29, 0.25); color: #fca5a5; border: 1px solid rgba(127, 29, 29, 0.4); }
.status-archive { background: rgba(71, 85, 105, 0.2); color: #64748b; border: 1px solid rgba(71, 85, 105, 0.3); }
.status-custom { background: rgba(148, 163, 184, 0.12); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.2); }

.stock-title-row { position: relative; }
.stock-title-row.status-dropdown-open { z-index: 10000; }

.stock-card.status-card-open {
  position: relative;
  z-index: 10000;
}

.status-dropdown {
  position: absolute;
  top: 28px;
  right: 0;
  background-color: #020617;
  border: 1px solid #475569;
  border-radius: 6px;
  padding: 2px;
  min-width: 120px;
  z-index: 10001;
  box-shadow: 0 8px 24px rgba(0,0,0,0.6);
  pointer-events: auto;
}
.status-option {
  padding: 7px 12px;
  font-size: 12px;
  color: #e2e8f0;
  cursor: pointer;
  border-radius: 4px;
  white-space: nowrap;
  pointer-events: auto;
}
.status-option:hover { background: #1e293b; }
.status-option.active { background: #1e3a5f; color: #60a5fa; font-weight: 600; }
</style>
