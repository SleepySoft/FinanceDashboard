import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const server = await createServer({ server: { host: '127.0.0.1', port: 0, proxy: {} } })
let browser
try {
  await server.listen()
  const url = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({ executablePath: process.env.SMOKE_CHROMIUM, args: ['--no-sandbox'] })
  const page = await browser.newPage()
  const pageErrors = []
  page.on('pageerror', error => pageErrors.push(error.message))
  let releaseOldStatus
  let initialRequested
  const initialStatus = new Promise(resolve => { initialRequested = resolve })
  const release = new Promise(resolve => { releaseOldStatus = resolve })
  let scanCount = 0
  await page.route('**/*', async route => {
    const target = new URL(route.request().url())
    if (target.origin !== url) return route.abort()
    if (!target.pathname.startsWith('/api/')) return route.continue()
    if (target.pathname === '/api/auth/me') {
      return route.fulfill({ json: { authenticated: true, user: 'dummy', role: 'admin' } })
    }
    if (target.pathname === '/api/dashboard') return route.fulfill({ json: { stocks: [] } })
    if (target.pathname === '/api/holdings') return route.fulfill({ json: [] })
    if (target.pathname === '/api/anomalies/dates') return route.fulfill({ json: { current: [], legacy: [] } })
    if (target.pathname === '/api/anomalies/scan/status') {
      initialRequested()
      await release
      return route.fulfill({ json: { running: true, message: 'stale scan state' } })
    }
    if (target.pathname === '/api/anomalies/scan') {
      scanCount++
      return route.fulfill({ status: 503, json: { detail: 'mock scan unavailable' } })
    }
    return route.fulfill({ json: {} })
  })
  await page.goto(url + '/#/anomalies')
  let deadline
  try {
    await Promise.race([initialStatus, new Promise((_, reject) => {
      deadline = setTimeout(() => reject(new Error('initial scan state was not requested')), 6000)
    })])
  } finally {
    clearTimeout(deadline)
  }
  const scan = page.locator('.board header button.primary')
  assert.equal(await scan.isEnabled(), true)
  await scan.click()
  await page.getByRole('alert').filter({ hasText: 'mock scan unavailable' }).waitFor()
  const statusResponse = page.waitForResponse(response => response.url().endsWith('/api/anomalies/scan/status'))
  releaseOldStatus()
  await statusResponse
  await page.evaluate(() => new Promise(resolve => globalThis.requestAnimationFrame(() => globalThis.requestAnimationFrame(resolve))))
  assert.equal(await scan.isEnabled(), true, 'an outdated status response must not re-disable retry')
  assert.equal(await page.getByText('stale scan state').count(), 0)
  assert.equal(scanCount, 1)
  assert.deepEqual(pageErrors, [])
  console.log('Anomaly page offline browser regression passed')
} finally {
  await browser?.close()
  await server.close()
}
