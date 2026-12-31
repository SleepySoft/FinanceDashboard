<template>
  <div class="insights">
    <div class="nav">
      <router-link to="/" class="logo">← 返回看板</router-link>
    </div>

    <h1 class="page-title">对话录</h1>
    <p class="page-subtitle">对话中沉淀的碎片记录：不够写成文章、但值得留档。按日期与主题归档，支持全文搜索。写 .md 进 data/insights/ 即自动收录。</p>

    <div class="search-bar">
      <input
        v-model="query"
        type="search"
        class="search-input"
        placeholder="搜索标题 / 标签 / 正文…"
        @input="onInput"
      />
      <span v-if="searching" class="search-hint">搜索中…</span>
      <button v-if="query" class="clear-btn" @click="clear">清除</button>
    </div>

    <div v-if="loading" class="loading">扫描目录中…</div>

    <div v-else-if="error" class="card error">
      <p>加载失败：{{ error }}</p>
      <button class="retry-btn" @click="load">重试</button>
    </div>

    <template v-else-if="groups.length">
      <div class="result-meta">
        共 {{ total }} 条<template v-if="q">，关键词「{{ q }}」命中 {{ total }} 条</template>
      </div>

      <div v-for="g in groups" :key="g.month" class="card month-group">
        <div class="month-title">{{ g.month }}</div>
        <div
          v-for="it in g.items"
          :key="it.path"
          class="insight-row"
          @click="open(it)"
        >
          <div class="insight-date">{{ it.date.slice(5) }}</div>
          <div class="insight-main">
            <div class="insight-title">{{ it.title }}</div>
            <div v-if="it.snippet" class="insight-snippet" v-html="highlight(it.snippet)"></div>
            <div v-else-if="it.summary" class="insight-summary">{{ it.summary }}</div>
            <div class="insight-tags" v-if="it.tags?.length">
              <span
                v-for="t in it.tags"
                :key="t"
                class="tag"
                :class="{ 'tag-hit': q && t.toLowerCase().includes(q.toLowerCase()) }"
                @click.stop="searchTag(t)"
              >{{ t }}</span>
              <span v-if="it.matches" class="match-count" title="正文命中次数">✓ {{ it.matches }} 处</span>
            </div>
          </div>
        </div>
      </div>
    </template>

    <div v-else class="card empty">
      <p>{{ q ? `没有匹配「${q}」的记录。` : '对话录还是空的。' }}</p>
      <p class="muted">把 .md 文件放进 data/insights/（支持子目录）即可收录，frontmatter 支持 date / tags / summary。</p>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../../api.js'

const router = useRouter()
const loading = ref(true)
const searching = ref(false)
const error = ref('')
const query = ref('')
const q = ref('')
const items = ref([])
const total = ref(0)
let debounceTimer = null

const groups = computed(() => {
  const map = new Map()
  for (const it of items.value) {
    const month = (it.date || '未知').slice(0, 7)
    if (!map.has(month)) map.set(month, [])
    map.get(month).push(it)
  }
  return [...map.entries()].map(([month, gitems]) => ({ month, items: gitems }))
})

function open(it) {
  router.push({ path: '/insight', query: { p: it.path } })
}

function highlight(text) {
  if (!q.value) return escapeHtml(text || '')
  const safe = escapeHtml(text || '')
  const ql = escapeHtml(q.value)
  return safe.replace(new RegExp(ql.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'), m => `<mark>${m}</mark>`)
}

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

function onInput() {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    q.value = query.value.trim()
    load()
  }, 300)
}

function searchTag(t) {
  query.value = t
  q.value = t
  load()
}

function clear() {
  query.value = ''
  q.value = ''
  load()
}

onMounted(load)

async function load() {
  if (q.value) searching.value = true
  else loading.value = true
  error.value = ''
  try {
    const data = await api.insights.list(q.value)
    items.value = data.insights || []
    total.value = data.total || 0
  } catch (e) {
    error.value = e?.message || '网络错误'
  } finally {
    loading.value = false
    searching.value = false
  }
}
</script>

<style scoped>
.insights { max-width: 900px; margin: 0 auto; }
.nav { padding: 8px 0; }
.logo { color: #60a5fa; text-decoration: none; font-size: 14px; }
.page-title { font-size: 24px; margin: 8px 0 4px; }
.page-subtitle { color: #94a3b8; font-size: 13px; margin-bottom: 16px; line-height: 1.6; }

.search-bar { display: flex; gap: 10px; align-items: center; margin-bottom: 14px; }
.search-input {
  flex: 1; padding: 10px 14px; font-size: 14px;
  background: #111827; color: #e2e8f0;
  border: 1px solid #1f2937; border-radius: 8px; outline: none;
}
.search-input:focus { border-color: #3b82f6; }
.search-hint { color: #64748b; font-size: 12px; white-space: nowrap; }
.clear-btn {
  padding: 8px 14px; font-size: 13px; cursor: pointer;
  background: #1f2937; color: #94a3b8; border: 1px solid #334155; border-radius: 8px;
}
.clear-btn:hover { background: #334155; color: #e2e8f0; }

.loading { color: #94a3b8; padding: 40px 0; text-align: center; }
.result-meta { color: #64748b; font-size: 12px; margin-bottom: 10px; }

.card { background: #111827; border: 1px solid #1f2937; border-radius: 10px; padding: 8px 0; margin-bottom: 16px; }
.month-group { overflow: hidden; }
.month-title {
  padding: 10px 16px 6px; font-size: 13px; color: #93c5fd; font-weight: 600;
  border-bottom: 1px dashed #1f2937; margin-bottom: 4px; letter-spacing: 0.5px;
}

.insight-row {
  display: flex; gap: 14px; align-items: flex-start;
  padding: 12px 16px; cursor: pointer;
  border-bottom: 1px solid #172033;
  transition: background .15s;
}
.insight-row:last-child { border-bottom: none; }
.insight-row:hover { background: #162032; }

.insight-date { color: #64748b; font-size: 12px; white-space: nowrap; padding-top: 2px; min-width: 40px; }
.insight-main { flex: 1; min-width: 0; }
.insight-title { color: #e2e8f0; font-size: 15px; font-weight: 600; }
.insight-row:hover .insight-title { color: #93c5fd; }
.insight-summary { color: #94a3b8; font-size: 13px; margin-top: 4px; line-height: 1.5; }
.insight-snippet { color: #a5b4fc; font-size: 13px; margin-top: 4px; line-height: 1.5; }
.insight-snippet :deep(mark) { background: #713f12; color: #fde68a; padding: 0 2px; border-radius: 3px; }
.insight-tags { margin-top: 6px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.tag {
  font-size: 11px; color: #7dd3fc; background: #0c4a6e33;
  border: 1px solid #155e75; padding: 1px 8px; border-radius: 10px; cursor: pointer;
}
.tag:hover { background: #0c4a6e66; }
.tag-hit { border-color: #f59e0b; color: #fbbf24; }
.match-count { font-size: 11px; color: #34d399; }

.empty { padding: 40px 24px; text-align: center; color: #cbd5e1; }
.error { padding: 32px 24px; text-align: center; color: #f87171; }
.retry-btn { margin-top: 12px; padding: 6px 20px; background: #1d4ed8; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 13px; }
.empty .muted { color: #64748b; font-size: 13px; margin-top: 8px; }
</style>
