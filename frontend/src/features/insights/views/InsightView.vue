<template>
  <div class="insight-view">
    <div class="nav">
      <router-link to="/insights" class="back">← 对话录</router-link>
    </div>

    <div v-if="loading" class="loading">加载中…</div>
    <div v-else-if="error" class="error">{{ error }}</div>

    <article v-else class="paper">
      <header class="paper-head">
        <h1 class="paper-title">{{ title }}</h1>
        <div class="paper-meta">
          <span v-if="meta.date" class="meta-item">{{ meta.date }}</span>
          <span v-if="meta.author" class="meta-item">{{ meta.author }}</span>
          <span v-for="t in meta.tags || []" :key="t" class="tag">{{ t }}</span>
        </div>
      </header>
      <div class="markdown-body" v-html="html"></div>
      <footer class="paper-foot">
        <span class="muted">来源: data/insights/{{ path }}</span>
      </footer>
    </article>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../../api.js'
import { renderMarkdown } from '../../articles/lib/markdown.js'

const route = useRoute()
const loading = ref(true)
const error = ref('')
const title = ref('')
const meta = ref({})
const markdown = ref('')
const path = ref('')

const html = computed(() => renderMarkdown(markdown.value))

async function load(p) {
  if (!p) {
    error.value = '缺少记录路径'
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await api.insights.content(p)
    path.value = data.path
    title.value = data.title
    meta.value = { ...data.meta, tags: data.meta?.tags || [] }
    markdown.value = data.markdown
    document.title = `${data.title} · 对话录`
  } catch (e) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => load(route.query.p))
watch(() => route.query.p, (p) => load(p))
</script>

<style scoped>
.insight-view { max-width: 860px; margin: 0 auto; }
.nav { padding: 8px 0; }
.back { color: #60a5fa; text-decoration: none; font-size: 14px; }
.loading { color: #94a3b8; padding: 40px 0; text-align: center; }
.error { color: #f87171; padding: 40px 0; text-align: center; }

.paper { background: #111827; border: 1px solid #1f2937; border-radius: 10px; padding: 28px 32px; }
.paper-head { border-bottom: 1px solid #1f2937; padding-bottom: 14px; margin-bottom: 18px; }
.paper-title { font-size: 22px; color: #f1f5f9; line-height: 1.4; }
.paper-meta { margin-top: 10px; display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
.meta-item { color: #64748b; font-size: 13px; }
.tag { font-size: 11px; color: #7dd3fc; background: #0c4a6e33; border: 1px solid #155e75; padding: 1px 8px; border-radius: 10px; }
.paper-foot { margin-top: 24px; padding-top: 12px; border-top: 1px dashed #1f2937; }
.muted { color: #475569; font-size: 12px; }
</style>
