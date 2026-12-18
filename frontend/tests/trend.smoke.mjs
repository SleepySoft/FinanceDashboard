import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const server = await createServer({ server: { host: '127.0.0.1', port: 0, proxy: {} } })
let browser
try {
  await server.listen()
  const url = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({ executablePath: process.env.SMOKE_CHROMIUM, args: ['--no-sandbox'] })
  const stock = { code: '123456.SH', name: '慢启样本', sector: '测试行业', direction: 'up', score: 72,
    start: '20261215', quiet_start: '20261201', quiet_end: '20261214',
    return3: 1.21, return5: 0.84, return10: -0.12, quiet_return: -0.28,
    quiet_ratio: 0.48, aligned: 3, efficiency: 1, concentration: 0.4, amount_ratio: 1.12,
    daily: [{ date: '20261215', change: 0.34 }, { date: '20261216', change: 0.39 }, { date: '20261217', change: 0.48 }] }
  const errors = []
  for (const viewport of [{ width: 1280, height: 900 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport })
    page.on('pageerror', error => errors.push(error.message))
    let added = 0
    let emptyArchive = false
    await page.route('**/*', async route => {
      const target = new URL(route.request().url())
      if (target.origin !== url) return route.abort()
      if (!target.pathname.startsWith('/api/')) return route.continue()
      const data = json => route.fulfill({ json })
      switch (target.pathname) {
        case '/api/auth/me': return data({ authenticated: true, user: 'test', role: 'admin' })
        case '/api/dashboard': return data({ stocks: [] })
        case '/api/holdings': return data([])
        case '/api/anomalies/dates': return data({ current: emptyArchive ? [] : ['2026-12-17','2026-12-16','2026-12-15'],
            legacy: emptyArchive ? [] : ['2026-12-14'] })
        case '/api/anomalies/scan/status': return data({ running: false, message: '' })
        case '/api/anomalies/2026-12-17':
          return data({ ...snapshot('2026-12-17'), trend: { version: 1, eligible: 100, rows: [stock] } })
        case '/api/anomalies/2026-12-14': return data({ ...snapshot('2026-12-14'), version: 1 })
        case '/api/anomalies/2026-12-16': return data(snapshot('2026-12-16'))
        case '/api/anomalies/2026-12-15':
          return data({ ...snapshot('2026-12-15'), trend: { version: 1, eligible: 100, rows: [] } })
        case '/api/anomalies/123456.SH/add-to-dashboard':
          assert.equal(route.request().method(), 'POST')
          assert.equal(target.searchParams.get('date'), '2026-12-17')
          added++
          return data({ status: 'ok' })
        default: return data({})
      }
    })
    await page.goto(url + '/#/anomalies')
    await page.getByRole('link', { name: '趋势初现', exact: true }).click()
    await page.waitForURL('**/#/trends')
    await page.getByRole('heading', { name: '趋势初现', exact: true }).waitFor()
    const row = page.getByLabel('慢启样本 · 向上初现')
    await row.click()
    await page.getByText('之前较平静').waitFor()
    await page.getByText('最近在形成方向').waitFor()
    assert.match(await row.innerText(), /\+0.84%/)
    assert.match(await row.innerText(), /-0.12%/)
    await page.getByRole('button', { name: '加入看板' }).click()
    await page.getByRole('link', { name: '查看个股' }).waitFor()
    assert.equal(added, 1)
    await page.getByLabel('趋势方向').selectOption('down')
    await page.getByText('没有符合筛选的股票').waitFor()
    await page.getByRole('button', { name: '单日异动' }).click()
    await page.getByText('本次扫描未发现个股事件').waitFor()
    await page.getByRole('button', { name: '趋势初现' }).click()
    await page.getByRole('heading', { name: '趋势初现' }).waitFor()
    assert.equal(await page.locator('.trend-panel').evaluate(el => el.scrollWidth <= el.clientWidth + 1), true)
    await page.getByLabel('扫描记录').selectOption('day:2026-12-16')
    await page.getByText('本档案没有「趋势初现」结果', { exact: false }).waitFor()
    await page.getByLabel('扫描记录').selectOption('day:2026-12-15')
    await page.getByText('本次没有符合条件的趋势初现').waitFor()
    await page.getByLabel('扫描记录').selectOption('old:2026-12-14')
    await page.getByText('本档案没有「趋势初现」结果', { exact: false }).waitFor()
    assert.equal(await page.getByRole('button', { name: '趋势初现' }).isVisible(), true)
    emptyArchive = true
    await page.reload()
    await page.getByText('还没有生成「趋势初现」记录', { exact: false }).waitFor()
    assert.equal(await page.getByRole('button', { name: '扫描最新' }).isVisible(), true)
    assert.equal(await page.getByRole('link', { name: '趋势初现', exact: true }).isVisible(), true)
    await page.close()
  }
  assert.deepEqual(errors, [])
  console.log('Trend observation works in desktop and mobile viewports')
} finally {
  await browser?.close()
  await server.close()
}

function snapshot(date) {
  return { date, version: 2, total: 100, valid: 100, comparable: 0, stocks: [], sectors: [], study_days: 0 }
}
