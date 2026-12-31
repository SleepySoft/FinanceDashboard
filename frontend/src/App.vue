<template>
  <div class="app-shell">
    <!-- 全局错误提示 -->
    <div class="toast-container">
      <TransitionGroup name="toast">
        <div v-for="t in toasts" :key="t.id" class="toast" :class="t.type">
          {{ t.message }}
        </div>
      </TransitionGroup>
    </div>

    <!-- 全局顶部栏：登录状态 / 设置入口 -->
    <div v-if="$route.path !== '/login'" class="topbar">
      <router-link to="/" class="topbar-logo">FinanceDashboard</router-link>
      <div class="topbar-right">
        <span v-if="isAuthenticated" class="topbar-user">{{ user }}<span v-if="!isAdmin" class="topbar-role">只读</span></span>
        <span v-else-if="config.allow_anonymous_read" class="topbar-readonly" title="当前为只读模式，登录后可修改">只读浏览</span>
        <router-link v-if="isAuthenticated" to="/messages" class="topbar-link">消息</router-link>
        <router-link v-if="isAuthenticated" to="/settings" class="topbar-link">设置</router-link>
        <button v-if="isAuthenticated" class="topbar-btn" @click="doLogout">退出</button>
        <router-link v-else to="/login" class="topbar-link primary">登录</router-link>
      </div>
      <nav class="topbar-nav" aria-label="主要功能">
        <div v-for="group in navigation" :key="group.label" class="nav-group">
          <span class="nav-title">{{ group.label }}</span>
          <router-link v-for="[path, label] in group.links" :key="path" :to="path"
            class="nav-link" :class="{ 'section-active': $route.meta.section === path }">
            {{ label }}
            <template v-if="path === '/reminders'">
              <span v-if="reminderCounts.due" class="nav-count due" title="已到期">{{ reminderCounts.due }}</span>
              <span v-if="reminderCounts.proposed" class="nav-count proposed" title="待确认">{{ reminderCounts.proposed }}</span>
            </template>
          </router-link>
        </div>
      </nav>
    </div>
    <main>
      <!-- 按 path 复用组件，避免切换股票时复用旧组件导致参数/状态错乱 -->
      <router-view :key="$route.path" />
    </main>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import auth from './composables/useAuth.js'
import api from './api.js'
import { ref, watch, onMounted, onUnmounted } from 'vue'

const navigation = [
  { label: '日常', links: [['/', '看板'], ['/holdings', '持仓'], ['/reminders', '提醒']] },
  { label: '市场', links: [['/anomalies', '异动观察'], ['/trends', '趋势初现'], ['/signals', '指数信号'], ['/leverage', '杠杆监测']] },
  { label: '研究', links: [['/articles', '文章'], ['/insights', '对话录'], ['/strategies', '策略库'], ['/backtest', '回测']] },
]

const router = useRouter()
const isAuthenticated = auth.isAuthenticated
const isAdmin = auth.isAdmin
const user = auth.user
const config = auth.config
const reminderCounts = ref({ due: 0, proposed: 0 })
let reminderTimer = null

async function loadReminderCounts() {
  if (!isAuthenticated.value && !config.value.allow_anonymous_read) {
    reminderCounts.value = { due: 0, proposed: 0 }
    return
  }
  try {
    const result = await api.reminders.list('all')
    reminderCounts.value = result.counts || { due: 0, proposed: 0 }
  } catch {
    reminderCounts.value = { due: 0, proposed: 0 }
  }
}

watch([user, () => config.value.allow_anonymous_read], loadReminderCounts, { immediate: true })

// ─── Toast State ──────────────────────────────────────────────
const toasts = ref([])
let toastId = 0

function addToast(message, type = 'info', duration = 4000) {
  const id = ++toastId
  toasts.value.push({ id, message, type, duration })
  setTimeout(() => {
    toasts.value = toasts.value.filter(t => t.id !== id)
  }, duration)
}

let toastHandler = null
onMounted(() => {
  toastHandler = (e) => {
    const d = e.detail || {}
    addToast(d.message, d.type || 'info', d.duration || 4000)
  }
  window.addEventListener('fd:toast', toastHandler)
  window.addEventListener('fd:reminders-changed', loadReminderCounts)
  reminderTimer = window.setInterval(loadReminderCounts, 30000)
})
onUnmounted(() => {
  if (toastHandler) window.removeEventListener('fd:toast', toastHandler)
  window.removeEventListener('fd:reminders-changed', loadReminderCounts)
  if (reminderTimer) window.clearInterval(reminderTimer)
})

async function doLogout() {
  await auth.logout()
  if (router.currentRoute.value.path !== '/login') {
    router.push('/login')
  }
}
</script>

<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0b1120; color: #e2e8f0; min-height: 100vh; }
body.stock-modal-open { overflow: hidden; }
#app { max-width: 1200px; margin: 0 auto; padding: 8px 16px 16px; }

.topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 4px;
  margin-bottom: 14px;
}
.topbar-logo {
  color: #e2e8f0;
  text-decoration: none;
  font-weight: 700;
  letter-spacing: -.4px;
}
.topbar-logo::before {
  content: '';
  display: inline-block;
  width: 4px;
  height: 15px;
  margin-right: 8px;
  vertical-align: -1px;
  border-radius: 2px;
  background: #60a5fa;
}
.topbar-right, .topbar-nav, .nav-group, .nav-link {
  display: flex;
  align-items: center;
  font-size: 13px;
}
.topbar-right { gap: 8px; flex-wrap: wrap; min-width: 0; }
.topbar-nav {
  width: 100%;
  background: #111c30;
  border: 1px solid #26364e;
  border-radius: 10px;
  padding: 7px 0;
}
.nav-group { flex: auto; justify-content: space-evenly; gap: 2px; padding: 0 8px; }
.nav-group + .nav-group { border-left: 1px solid #334155; }
.nav-title { font-size: 12px; color: #94a3b8; padding: 0 6px; }
.nav-link {
  justify-content: center;
  gap: 3px;
  text-decoration: none;
  white-space: nowrap;
  color: #d0dbea;
  padding: 7px 10px;
  border-radius: 6px;
}
.nav-link:hover { background: #24324a; }
.nav-link.router-link-active, .nav-link.section-active {
  color: #93c5fd;
  background: #1e3a5f;
  font-weight: 600;
}
.nav-count { min-width: 17px; height: 17px; padding: 0 4px; border-radius: 9px; color: white; font-size: 10px; line-height: 17px; text-align: center; }
.nav-count.due { background: #dc2626; }
.nav-count.proposed { background: #d97706; }
.topbar-user {
  overflow-wrap: anywhere;
  color: #94a3b8;
}
.topbar-role {
  margin-left: 6px;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.15);
  color: #94a3b8;
}
.topbar-readonly {
  color: #fbbf24;
  font-size: 12px;
  padding: 2px 8px;
  border: 1px solid rgba(251, 191, 36, 0.35);
  border-radius: 999px;
}
.topbar-link {
  color: #94a3b8;
  text-decoration: none;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #334155;
}
.topbar-link:hover {
  color: #e2e8f0;
  border-color: #475569;
}
.topbar-link.primary {
  color: #60a5fa;
  border-color: #1e3a5f;
  background: #1e3a5f;
}
.topbar-btn {
  background: transparent;
  border: 1px solid #334155;
  color: #94a3b8;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 13px;
}
.topbar-btn:hover {
  color: #f87171;
  border-color: #7f1d1d;
}

@media (max-width: 960px) {
  .topbar-nav { flex-direction: column; padding: 3px 8px; }
  .nav-group { width: 100%; padding: 2px 0; }
  .nav-group + .nav-group { border-left: 0; border-top: 1px solid #26364e; }
  .nav-link { flex: 1; padding: 8px 2px; }
  .nav-title { padding: 0 5px; }
}
@media (max-width: 768px) {
  #app { overflow-x: hidden; padding: 8px 10px 12px; }
  .topbar { flex-wrap: wrap; gap: 6px; }
  .topbar-right { margin-left: auto; gap: 5px; font-size: 12px; }
  .topbar-link, .topbar-btn { padding: 5px 7px; font-size: 12px; }
  .topbar-logo { font-size: 14px; }
}

.nav { padding: 8px 0 4px; margin-bottom: 8px; border-bottom: 1px solid #334155; }
.logo { font-size: 16px; font-weight: 700; color: #60a5fa; text-decoration: none; }

.card { background: #151e2e; border: 1px solid #334155; border-radius: 10px; padding: 20px; margin-bottom: 16px; }
h3 { font-size: 15px; font-weight: 600; margin-bottom: 12px; }
input, textarea, select { background: #0f172a; border: 1px solid #475569; color: #e2e8f0; padding: 8px 12px; border-radius: 6px; font-size: 14px; outline: none; }
input:focus, textarea:focus, select:focus { border-color: #3b82f6; }
button { cursor: pointer; border: none; border-radius: 6px; font-size: 13px; padding: 8px 16px; transition: opacity 0.15s; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
button.primary { background: #3b82f6; color: white; }
button.ghost { background: transparent; color: #94a3b8; border: 1px solid #475569; }
button.danger { background: #dc2626; color: white; }

.tag { display: inline-block; padding: 2px 10px; border-radius: 4px; font-size: 12px; font-weight: 500; }
.tag-green { background: #064e3b; color: #34d399; }
.tag-yellow { background: #713f12; color: #fbbf24; }
.tag-red { background: #7f1d1d; color: #f87171; }
.tag-none { background: #334155; color: #94a3b8; }

/* ─── Toast Notifications ────────────────────────────────────── */
.toast-container {
  position: fixed;
  top: 16px;
  right: 16px;
  z-index: 9999;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 360px;
  pointer-events: none;
}
.toast {
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 500;
  color: white;
  box-shadow: 0 4px 12px rgba(0,0,0,0.4);
  pointer-events: auto;
  word-break: break-word;
}
.toast.error {
  background: #7f1d1d;
  border: 1px solid #dc2626;
}
.toast.info {
  background: #1e3a5f;
  border: 1px solid #3b82f6;
}
.toast.success {
  background: #064e3b;
  border: 1px solid #34d399;
}

/* Toast enter/leave transitions */
.toast-enter-active,
.toast-leave-active {
  transition: all 0.3s ease;
}
.toast-enter-from {
  opacity: 0;
  transform: translateX(100%);
}
.toast-leave-to {
  opacity: 0;
  transform: translateX(100%);
}

@media (max-width: 640px) {
  #app { padding: 6px 10px 10px; }
  .card { padding: 14px; margin-bottom: 10px; }
  .nav { padding: 6px 0 2px; margin-bottom: 6px; }
  .logo { font-size: 14px; }
  .toast-container {
    right: 10px;
    left: 10px;
    max-width: none;
  }
}
</style>
