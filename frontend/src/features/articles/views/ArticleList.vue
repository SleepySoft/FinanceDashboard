<template>
  <div class="articles">
    <div class="nav">
      <router-link to="/" class="logo">← 返回看板</router-link>
    </div>

    <h1 class="page-title">文章</h1>
    <p class="page-subtitle">AI 写的研究报告与随笔，Markdown 文件直接落在仓库 articles/ 目录即自动发布，支持多级子目录。</p>

    <div v-if="loading" class="loading">扫描目录中…</div>

    <div v-else-if="error" class="card error">
      <p>目录扫描失败：{{ error }}</p>
      <button class="retry-btn" @click="load">重试</button>
    </div>

    <template v-else-if="articles.length">
      <!-- 平铺时间线（含目录路径） -->
      <div v-if="viewMode === 'timeline'" class="card article-timeline">
        <div
          v-for="a in articles"
          :key="a.path"
          class="article-row"
          @click="open(a)"
        >
          <div class="article-date">{{ a.date }}</div>
          <div class="article-main">
            <div class="article-title">{{ a.title }}</div>
            <div v-if="a.summary" class="article-summary">{{ a.summary }}</div>
            <div class="article-tags" v-if="a.tags?.length">
              <span v-for="t in a.tags" :key="t" class="tag">{{ t }}</span>
            </div>
          </div>
          <div class="article-folder" v-if="a.folder" :title="a.folder">{{ a.folder }}</div>
        </div>
      </div>

      <!-- 目录树 -->
      <div v-else class="tree">
        <div v-for="node in tree" :key="node.path" class="tree-group card">
          <template v-if="node.type === 'dir'">
            <div class="tree-dir-title">📁 {{ node.path }}</div>
            <div
              v-for="child in node.children.filter(c => c.type === 'file')"
              :key="child.path"
              class="article-row"
              @click="open(child)"
            >
              <div class="article-date">{{ child.date }}</div>
              <div class="article-main">
                <div class="article-title">{{ child.title }}</div>
                <div v-if="child.summary" class="article-summary">{{ child.summary }}</div>
                <div class="article-tags" v-if="child.tags?.length">
                  <span v-for="t in child.tags" :key="t" class="tag">{{ t }}</span>
                </div>
              </div>
            </div>
          </template>
          <template v-else>
            <div
              class="article-row"
              @click="open(node)"
            >
              <div class="article-date">{{ node.date }}</div>
              <div class="article-main">
                <div class="article-title">{{ node.title }}</div>
                <div v-if="node.summary" class="article-summary">{{ node.summary }}</div>
                <div class="article-tags" v-if="node.tags?.length">
                  <span v-for="t in node.tags" :key="t" class="tag">{{ t }}</span>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>
    </template>

    <div v-else class="card empty">
      <p>articles/ 目录下还没有文章。</p>
      <p class="muted">把 .md 文件放进 {{ rootHint }} 即可发布，支持子目录与 frontmatter（title/date/tags/summary）。</p>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../../../api.js'

const router = useRouter()
const loading = ref(true)
const articles = ref([])
const tree = ref([])
const rootHint = ref('articles/')
const viewMode = ref('timeline') // timeline | tree
const error = ref('')

function open(a) {
  router.push({ path: '/article', query: { p: a.path } })
}

onMounted(load)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api.articles.list()
    articles.value = data.articles || []
    tree.value = data.tree || []
    rootHint.value = data.root || 'articles/'
    // 有目录时用树形，全平铺时用时间线
    viewMode.value = tree.value.some(n => n.type === 'dir') ? 'tree' : 'timeline'
  } catch (e) {
    error.value = e?.message || '网络错误'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.articles { max-width: 900px; margin: 0 auto; }
.nav { padding: 8px 0; }
.logo { color: #60a5fa; text-decoration: none; font-size: 14px; }
.page-title { font-size: 24px; margin: 8px 0 4px; }
.page-subtitle { color: #94a3b8; font-size: 13px; margin-bottom: 16px; }
.loading { color: #94a3b8; padding: 40px 0; text-align: center; }

.card { background: #111827; border: 1px solid #1f2937; border-radius: 10px; padding: 8px 0; margin-bottom: 16px; }
.tree-group { overflow: hidden; }
.tree-dir-title { padding: 10px 16px 6px; font-size: 13px; color: #93c5fd; font-weight: 600; border-bottom: 1px dashed #1f2937; margin-bottom: 4px; }

.article-row {
  display: flex; gap: 14px; align-items: flex-start;
  padding: 12px 16px; cursor: pointer;
  border-bottom: 1px solid #172033;
  transition: background .15s;
}
.article-row:last-child { border-bottom: none; }
.article-row:hover { background: #162032; }

.article-date { color: #64748b; font-size: 12px; white-space: nowrap; padding-top: 2px; min-width: 76px; }
.article-main { flex: 1; min-width: 0; }
.article-title { color: #e2e8f0; font-size: 15px; font-weight: 600; }
.article-row:hover .article-title { color: #93c5fd; }
.article-summary { color: #94a3b8; font-size: 13px; margin-top: 4px; line-height: 1.5; }
.article-tags { margin-top: 6px; display: flex; gap: 6px; flex-wrap: wrap; }
.tag { font-size: 11px; color: #7dd3fc; background: #0c4a6e33; border: 1px solid #155e75; padding: 1px 8px; border-radius: 10px; }
.article-folder { color: #475569; font-size: 11px; white-space: nowrap; padding-top: 4px; }

.empty { padding: 40px 24px; text-align: center; color: #cbd5e1; }
.error { padding: 32px 24px; text-align: center; color: #f87171; }
.retry-btn { margin-top: 12px; padding: 6px 20px; background: #1d4ed8; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 13px; }
.retry-btn:hover { background: #2563eb; }
.empty .muted { color: #64748b; font-size: 13px; margin-top: 8px; }
</style>
