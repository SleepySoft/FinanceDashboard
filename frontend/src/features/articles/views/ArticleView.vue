<template>
  <div class="article-view">
    <div class="nav">
      <router-link to="/articles" class="back">← 文章列表</router-link>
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
        <span class="muted">来源: articles/{{ path }}</span>
      </footer>
    </article>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '../../../api.js'
import { renderMarkdown } from '../lib/markdown.js'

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
    error.value = '缺少文章路径'
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await api.articles.content(p)
    path.value = data.path
    title.value = data.title
    meta.value = { ...data.meta, tags: data.meta?.tags || [] }
    markdown.value = data.markdown
    document.title = `${data.title} · FinanceDashboard`
  } catch (e) {
    error.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => load(route.query.p))
watch(() => route.query.p, (p) => p && load(p))
</script>

<style scoped>
.article-view { max-width: 860px; margin: 0 auto; }
.nav { padding: 8px 0; }
.back { color: #60a5fa; text-decoration: none; font-size: 14px; }
.loading, .error { padding: 40px 0; text-align: center; color: #94a3b8; }
.error { color: #f87171; }

.paper { background: #111827; border: 1px solid #1f2937; border-radius: 12px; padding: 32px 40px 24px; }
.paper-title { font-size: 26px; line-height: 1.35; margin: 0 0 10px; color: #f1f5f9; }
.paper-meta { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding-bottom: 16px; border-bottom: 1px solid #1f2937; margin-bottom: 20px; }
.meta-item { color: #64748b; font-size: 13px; }
.tag { font-size: 11px; color: #7dd3fc; background: #0c4a6e33; border: 1px solid #155e75; padding: 1px 8px; border-radius: 10px; }
.paper-foot { margin-top: 32px; padding-top: 12px; border-top: 1px dashed #1f2937; }
.muted { color: #475569; font-size: 12px; }

/* Markdown 排版 */
.markdown-body { color: #cbd5e1; font-size: 15px; line-height: 1.75; }
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3),
.markdown-body :deep(h4), .markdown-body :deep(h5), .markdown-body :deep(h6) {
  color: #f1f5f9; margin: 1.4em 0 0.6em; line-height: 1.4;
}
.markdown-body :deep(h1) { font-size: 22px; border-bottom: 1px solid #1f2937; padding-bottom: 6px; }
.markdown-body :deep(h2) { font-size: 19px; border-bottom: 1px solid #1f2937; padding-bottom: 5px; }
.markdown-body :deep(h3) { font-size: 16.5px; }
.markdown-body :deep(p) { margin: 0.8em 0; }
.markdown-body :deep(a) { color: #60a5fa; text-decoration: none; }
.markdown-body :deep(a:hover) { text-decoration: underline; }
.markdown-body :deep(strong) { color: #f1f5f9; }
.markdown-body :deep(code) {
  background: #0b1120; border: 1px solid #1f2937; border-radius: 4px;
  padding: 1px 6px; font-size: 13px; color: #fbbf24; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.markdown-body :deep(pre.code-block) {
  background: #0b1120; border: 1px solid #1f2937; border-radius: 8px;
  padding: 14px 16px; overflow-x: auto; margin: 1em 0; position: relative;
}
.markdown-body :deep(pre.code-block code) { background: none; border: none; padding: 0; color: #a5f3fc; font-size: 13px; line-height: 1.6; }
.markdown-body :deep(pre.code-block)::before {
  content: attr(data-lang); position: absolute; top: 6px; right: 10px;
  font-size: 11px; color: #475569; text-transform: uppercase;
}
.markdown-body :deep(blockquote) {
  border-left: 3px solid #334155; margin: 1em 0; padding: 2px 16px; color: #94a3b8; background: #0b112066;
}
.markdown-body :deep(ul), .markdown-body :deep(ol) { margin: 0.6em 0; padding-left: 1.6em; }
.markdown-body :deep(li) { margin: 0.3em 0; }
.markdown-body :deep(hr) { border: none; border-top: 1px solid #1f2937; margin: 1.6em 0; }
.markdown-body :deep(table) {
  border-collapse: collapse; width: 100%; margin: 1em 0; font-size: 13.5px; display: block; overflow-x: auto;
}
.markdown-body :deep(th), .markdown-body :deep(td) { border: 1px solid #1f2937; padding: 7px 12px; text-align: left; }
.markdown-body :deep(th) { background: #0b1120; color: #e2e8f0; font-weight: 600; white-space: nowrap; }
.markdown-body :deep(tr:nth-child(even) td) { background: #0b112055; }
.markdown-body :deep(img) { max-width: 100%; border-radius: 8px; }
.markdown-body :deep(del) { color: #64748b; }

@media (max-width: 640px) {
  .paper { padding: 20px 16px; }
  .paper-title { font-size: 21px; }
}
</style>
