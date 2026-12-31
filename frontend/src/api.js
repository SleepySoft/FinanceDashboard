const API_BASE = '/api'
const DEFAULT_TIMEOUT_MS = 20000 // 网络层停顿保护：连接 Stall 时最多等 20s 即失败，避免永久转圈

// ─── Global Toast System ───────────────────────────────────────
// Emit toast events anywhere: window.dispatchEvent(new CustomEvent('fd:toast', { detail: { message, type, duration } }))

async function api(path, opts = {}) {
  const timeoutMs = opts.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const headers = { 'Content-Type': 'application/json', ...opts.headers }
    const res = await fetch(API_BASE + path, {
      headers,
      ...opts,
      signal: ctrl.signal,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      // 会话过期/未登录：交由全局处理（main.js 根据配置决定跳登录页还是提示）
      if (res.status === 401 && !path.startsWith('/auth/')) {
        window.dispatchEvent(new CustomEvent('fd:unauthorized', { detail: { path } }))
      }
      const msg = err.detail || `HTTP ${res.status}`
      window.dispatchEvent(new CustomEvent('fd:toast', { detail: { message: `请求失败: ${msg}`, type: 'error', duration: 5000 } }))
      throw new Error(msg)
    }
    return res.json()
  } catch (networkErr) {
    // 超时（AbortError）也归为网络层失败，给用户可感知的提示而不是永久等待
    if (networkErr.name === 'AbortError') {
      window.dispatchEvent(new CustomEvent('fd:toast', {
        detail: { message: '请求超时，请检查网络后重试', type: 'error', duration: 6000 }
      }))
    } else if (networkErr.name === 'TypeError' || !networkErr.message?.includes('HTTP')) {
      window.dispatchEvent(new CustomEvent('fd:toast', {
        detail: { message: '网络错误或后端未响应，请稍后重试', type: 'error', duration: 6000 }
      }))
    }
    throw networkErr
  } finally {
    clearTimeout(timer)
  }
}

export default {
  auth: {
    me: () => api('/auth/me'),
    config: () => api('/auth/config'),
    login: (username, password) => api('/auth/login', { method: 'POST', body: { username, password } }),
    logout: () => api('/auth/logout', { method: 'POST' }),
    changePassword: (oldPassword, newPassword) => api('/auth/change-password', { method: 'POST', body: { old_password: oldPassword, new_password: newPassword } }),
    updateConfig: (patch) => api('/auth/config', { method: 'PATCH', body: patch }),
    regenerateToken: () => api('/auth/token/regenerate', { method: 'POST' }),
    listUsers: () => api('/auth/users'),
    createUser: (username, password, role) => api('/auth/users', { method: 'POST', body: { username, password, role } }),
    deleteUser: (username) => api(`/auth/users/${encodeURIComponent(username)}`, { method: 'DELETE' }),
    resetUserPassword: (username, newPassword) => api(`/auth/users/${encodeURIComponent(username)}/password`, { method: 'POST', body: { new_password: newPassword } }),
  },
  scheduler: {
    status: () => api('/scheduler/status'),
  },
  arachne: {
    resolveStock: (code, name = '') => {
      const query = name ? `?name=${encodeURIComponent(name)}` : ''
      return api(`/integrations/arachne/stocks/${encodeURIComponent(code)}${query}`)
    },
  },
  tushare: {
    test: (token) => api('/tushare/test', { method: 'POST', body: { token } }),
  },
  requests: {
    list: () => api('/requests'),
    submit: (code, name, sector, note, type = 'full') => api('/requests', { method: 'POST', body: { code, name, sector, note, type } }),
    delete: (id) => api(`/requests/${id}`, { method: 'DELETE' }),
  },
  stocks: {
    list: () => api('/stocks'),
    get: (code) => api(`/stocks/${code}`),
    updateTags: (code, tags) => api(`/stocks/${code}/tags`, { method: 'PATCH', body: tags }),
    updateStatus: (code, status) => api(`/stocks/${code}/status`, { method: 'PATCH', body: { status } }),
    updateHoldings: (code, holdings) => api(`/stocks/${code}/holdings`, { method: 'PATCH', body: holdings }),
    addPriceMark: (code, mark) => api(`/stocks/${code}/price-marks`, { method: 'POST', body: mark }),
    deletePriceMark: (code, id) => api(`/stocks/${code}/price-marks/${id}`, { method: 'DELETE' }),
    listReports: (code) => api(`/stocks/${code}/reports`),
    getReport: (code, id) => api(`/stocks/${code}/reports/${id}`),
    deleteReport: (code, id) => api(`/stocks/${code}/reports/${id}`, { method: 'DELETE' }),
    getNotes: (code) => api(`/stocks/${code}/notes`),
    addNote: (code, content) => api(`/stocks/${code}/notes`, { method: 'POST', body: { content } }),
    deleteNote: (code, time) => api(`/stocks/${code}/notes/${encodeURIComponent(time)}`, { method: 'DELETE' }),
    markViewed: (code) => api(`/stocks/${code}/viewed`, { method: 'POST' }),
    listPriceLevels: (code) => api(`/stocks/${code}/price-levels`),
    createPriceLevel: (code, level) => api(`/stocks/${code}/price-levels`, { method: 'POST', body: level }),
    updatePriceLevel: (code, id, patch) => api(`/stocks/${code}/price-levels/${encodeURIComponent(id)}`, { method: 'PATCH', body: patch }),
    deletePriceLevel: (code, id) => api(`/stocks/${code}/price-levels/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  },
  agent: {
    tasks: () => api('/agent/tasks'),
    get: (id) => api(`/agent/tasks/${id}`),
    claim: (id) => api(`/agent/tasks/${id}/claim`, { method: 'POST' }),
    complete: (id, data) => api(`/agent/tasks/${id}/complete`, { method: 'POST', body: data }),
    fail: (id, reason) => api(`/agent/tasks/${id}/fail`, { method: 'POST', body: { reason } }),
  },
  dashboard: {
    get: () => api('/dashboard'),
    refresh: () => api('/dashboard/refresh'),
    saveOrder: (order) => api('/dashboard/order', { method: 'PUT', body: { order } }),
  },
  prices: {
    refresh: () => api('/prices/refresh'),
  },
  anomalies: {
    listDates: () => api('/anomalies/dates'),
    getByDate: (date, legacy = false) => api(`/anomalies/${date}?legacy=${legacy}`),
    getWeekly: (date) => api(`/anomalies/weekly/${date}`),
    getLatest: () => api('/anomalies/latest'),
    scan: (date) => api('/anomalies/scan', { method: 'POST', body: { date, background: true } }),
    status: () => api('/anomalies/scan/status'),
    addToDashboard: (code, date, legacy) => api(`/anomalies/${code}/add-to-dashboard?date=${date}&legacy=${legacy}`, { method: 'POST' }),
  },
  providers: {
    list: () => api('/providers'),
    links: (code) => api(`/providers/links/${encodeURIComponent(code)}`),
    setDefault: (provider) => api('/providers/default', { method: 'PATCH', body: { provider } }),
  },
  health: () => api('/health'),
  messages: {
    list: () => api('/messages'),
    send: (content, pow) => api('/messages', { method: 'POST', body: { content, pow } }),
    delete: (id) => api(`/messages/${id}`, { method: 'DELETE' }),
  },
  reminders: {
    list: (scope = 'all') => api(`/reminders?scope=${encodeURIComponent(scope)}`),
    listStock: (code, includeHistory = true) => api(`/stocks/${code}/reminders?include_history=${includeHistory}`),
    create: (code, body) => api(`/stocks/${code}/reminders`, { method: 'POST', body }),
    update: (code, id, patch) => api(`/stocks/${code}/reminders/${encodeURIComponent(id)}`, { method: 'PATCH', body: patch }),
    delete: (code, id) => api(`/stocks/${code}/reminders/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  },
  feedback: {
    get: (code) => api(`/stocks/${code}/feedback`),
    submit: (code, vote, comment, pow) => api(`/stocks/${code}/feedback`, { method: 'POST', body: { vote, comment, pow } }),
    withdraw: (code) => api(`/stocks/${code}/feedback`, { method: 'DELETE' }),
    clearAll: (code) => api(`/stocks/${code}/feedback/all`, { method: 'DELETE' }),
    remove: (code, username) => api(`/stocks/${code}/feedback/${encodeURIComponent(username)}`, { method: 'DELETE' }),
  },
  indexSignals: {
    list: () => api('/index-signals'),
    scan: () => api('/index-signals/scan', { method: 'POST', timeoutMs: 120000 }),
  },
  sentiment: {
    list: () => api('/sentiment'),
    scan: () => api('/sentiment/scan', { method: 'POST' }),
  },
  leverage: {
    overview: () => api('/leverage/overview'),
    scan: () => api('/leverage/scan', { method: 'POST' }),
  },
  articles: {
    list: () => api('/articles'),
    content: (path) => api(`/articles/content?path=${encodeURIComponent(path)}`),
  },
  insights: {
    list: (q) => api(`/insights${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    content: (path) => api(`/insights/content?path=${encodeURIComponent(path)}`),
  },
  holdings: {
    list: () => api('/holdings'),
    get: (code) => api(`/holdings/${code}`),
    getTrades: (code) => api(`/holdings/${code}/trades`),
    addTrade: (code, trade) => api(`/holdings/${code}/trades`, { method: 'POST', body: trade }),
    deleteTrade: (code, tradeId) => api(`/holdings/${code}/trades/${tradeId}`, { method: 'DELETE' }),
    addAdjust: (code, adj) => api(`/holdings/${code}/adjust`, { method: 'POST', body: adj }),
  },
  ladder: {
    get: (code) => api(`/stocks/${code}/ladder`),
    put: (code, body) => api(`/stocks/${code}/ladder`, { method: 'PUT', body }),
    addLevel: (code, level) => api(`/stocks/${code}/ladder/levels`, { method: 'POST', body: level }),
    updateLevel: (code, id, patch) => api(`/stocks/${code}/ladder/levels/${id}`, { method: 'PATCH', body: patch }),
    deleteLevel: (code, id) => api(`/stocks/${code}/ladder/levels/${id}`, { method: 'DELETE' }),
    applyStrategy: (code, type, params) => api(`/stocks/${code}/ladder/strategy`, { method: 'POST', body: { type, params } }),
    clearStrategy: (code) => api(`/stocks/${code}/ladder/strategy`, { method: 'DELETE' }),
    clearAgent: (code) => api(`/agent/stocks/${code}/ladder`, { method: 'DELETE' }),
  },
}
