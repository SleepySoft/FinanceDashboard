import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const server = await createServer({ server: { host: '127.0.0.1', port: 0, proxy: {} } })
let browser
try {
  await server.listen()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({ executablePath: process.env.SMOKE_CHROMIUM, args: ['--no-sandbox'] })
  const date = '2026-12-17'
  const code = '000001.SH'
  const names = { [code]: '上证指数', '399001.SZ': '深证成指', '399006.SZ': '创业板指',
    '000300.SH': '沪深300', '000688.SH': '科创50', '000016.SH': '上证50' }
  const ready = { status: 'ready', date, expected: 6, available: 6, direction: 'down',
    above: 1, below: 5, slope_up: 3, slope_down: 3, reason: '' }
  const observed = { id: 'today', date, code, detector: 'shrinking_rally', direction: 'bearish',
    source: 'confirmed_day', created_at: date + 'T08:15:00Z',
    regime: { close_vs_ma60: 'below', ma60_slope: 'down' }, detail: { ret5: 3.57, vol_ratio: .67 } }
  const indices = Object.fromEntries(Object.keys(names).map((key, i) => [key, {
    name: names[key], close: 3500 + i, date, pct: -0.15, freshness: 'confirmed',
    regime: { close_vs_ma60: i ? 'below' : 'above', ma60_slope: i > 2 ? 'down' : 'up' },
  }]))
  const oldDay = '2026-12-11'
  const oldIndices = { [code]: { ...indices[code], date: oldDay, freshness: 'stale', regime: {} } }
  const archive = {
    indices, market: ready, latest_signals: [observed], signals: [observed], active: [],
    stats: [{ detector: 'shrinking_rally', direction: 'bearish', regime: 'below', source: 'confirmed_day',
      n: 23, pending: 14, hit5: 80, hit10: 70, hit20: 67, ntot5: 12, ntot10: 10, ntot20: 9, nhit5: 10, nhit10: 7, nhit20: 6,
      avg5: -.4, avg10: -.31, avg20: -.21 }],
    events: [{ trough_date: date, worst_ret10: -6.1, indices: ['上证指数 -6.1%'],
      warnings: [{ code, name: names[code], date, detector: 'shrinking_rally', direction: 'bearish',
        source: 'retrospective', days_before: 0, move_to_trough: null, verdict: 'unknown' }], noise: [] }],
    last_scan: date + 'T08:15:00Z', total: 1, errors: [],
    scan_summary: { status: 'success', expected_date: date, available: 6, detectors_complete: true,
      attempted_at: date + 'T08:15:00Z', errors: [] },
  }
  for (const width of [1280, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 820 } })
    const errors = []
    let mode = 'error'
    let attempts = 0
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== origin) return route.abort()
      if (!url.pathname.startsWith('/api/')) return route.continue()
      const ok = json => route.fulfill({ json })
      if (url.pathname === '/api/auth/me') return ok({ authenticated: true, user: 'audit', role: 'admin' })
      if (url.pathname === '/api/index-signals/scan') {
        assert.equal(route.request().method(), 'POST')
        attempts++
        if (attempts === 1) return ok({ ok: false, status: 'failed', errors: ['所有指数行情暂不可用'] })
        if (attempts === 3) {
          mode = 'ready'
          return ok({ ok: true, status: 'up_to_date', expected_date: date, errors: [] })
        }
        mode = 'partial'
        return ok({ ok: false, status: 'partial', new_signals: 0, settled: 0, total: 1, errors: ['上证指数未更新'] })
      }
      if (url.pathname === '/api/index-signals') {
        if (mode === 'error') return route.fulfill({ status: 503, json: { detail: '无法读取快照' } })
        if (mode === 'legacy') return ok({ indices: oldIndices, active: [], signals: [], stats: [], total: 0 })
        if (mode === 'partial') return ok({ ...archive, latest_signals: [], indices: oldIndices,
          market: { ...ready, status: 'partial', available: 0, direction: 'unknown',
            reason: '最新交易日日线尚未确认' }, errors: ['上证指数未更新'],
          scan_summary: { status: 'partial', expected_date: date, available: 0, detectors_complete: false,
            attempted_at: date + 'T08:15:00Z', errors: ['上证指数未更新'] } })
        if (mode === 'empty') return ok({ ...archive, latest_signals: [] })
        return ok(archive)
      }
      return ok({})
    })
    await page.goto(origin + '/#/signals')
    await page.getByText('无法读取快照', { exact: false }).first().waitFor()
    mode = 'legacy'
    await page.getByRole('button', { name: /重试/ }).first().click()
    await page.getByText(oldDay, { exact: false }).first().waitFor()
    assert.equal(await page.getByText(/今日暂无新/).count(), 0)
    assert.equal(await page.getByRole('button', { name: /扫描/ }).first().isEnabled(), true)
    mode = 'ready'
    await page.reload()
    await page.getByText(/缩量反弹/).first().waitFor({ state: 'visible' })
    await page.getByText(/5 日涨跌 \+3\.57%.*成交量 \/ 20 日均量 0\.67/).first().waitFor()
    assert.equal(await page.getByText(/上涨趋势/).count(), 0)
    assert.equal(await page.locator('body').evaluate(body => body.scrollWidth <= globalThis.innerWidth + 1), true)
    const learning = page.locator('summary').filter({ hasText: '检测器评估与规则' }).first()
    await learning.focus()
    await page.keyboard.press('Enter')
    await page.getByText(/67%（6\/9/).first().waitFor()
    const review = page.locator('summary').filter({ hasText: '下跌区间复盘' })
    await review.focus()
    await page.keyboard.press('Enter')
    await page.locator('summary').filter({ hasText: '谷底 ·' }).first().click()
    await page.getByText(/谷底当日/).first().waitFor()
    assert.equal(await page.getByText(/事前预警|提前0天/).count(), 0)

    await page.getByRole('button', { name: /扫描/ }).first().click()
    await page.getByText(/扫描未成功/).first().waitFor()
    assert.equal(await page.getByText(/缩量反弹/).first().isVisible(), true, 'keep previous data on scan failure')
    await page.getByRole('button', { name: /扫描/ }).first().click()
    await page.getByText('最新交易日日线尚未确认', { exact: false }).first().waitFor()
    await page.getByText(oldDay, { exact: false }).first().waitFor()
    const warns = page.getByText('上证指数未更新', { exact: false })
    assert.ok(await warns.count(), 'partial refresh exposes provider failure')
    assert.equal(await page.getByText(/今日暂无新/).count(), 0)
    mode = 'empty'
    await page.reload()
    await page.getByText(/没有可展示的新信号|未触发|无新信号|暂无触发|暂无新信号/).first().waitFor()
    await page.getByRole('button', { name: /扫描/ }).first().click()
    await page.getByText(/已完整扫描，无需重复补扫/).waitFor()
    assert.equal(attempts, 3)
    assert.deepEqual(errors, [])
    await page.close()
  }
  console.log('Index Signals: real Chromium with mocked API at 1280, 390 and 320px')
} finally {
  await browser?.close()
  await server.close()
}
