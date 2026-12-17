import test from 'node:test'
import assert from 'node:assert/strict'
import { signedMoney, summarizeHoldings } from '../src/features/holdings/summary.js'

const positions = [
  { code: 'A', quantity: 100, avg_cost: 10, realized_pnl: 20 },
  { code: 'B', quantity: 0, avg_cost: 0, realized_pnl: -50 },
]

test('清仓盈亏计入已实现，清仓证券无需行情', () => {
  const result = summarizeHoldings(positions, { A: { last_price: 12 } })
  assert.deepEqual(result, {
    count: 1, missing: 0, cost: 1000, marketValue: 1200, pnl: 200, pnlPct: 20, realized: -30,
  })
  assert.equal(signedMoney(result.realized), '-¥30')
})

test('报价缺失不产生虚假亏损', () => {
  for (const price of [undefined, null, 0, -1, NaN]) {
    const result = summarizeHoldings(positions, { A: { last_price: price } })
    assert.equal(result.missing, 1)
    assert.equal(result.marketValue, null)
    assert.equal(result.pnl, null)
    assert.equal(result.pnlPct, null)
    assert.equal(result.cost, 1000)
    assert.equal(result.realized, -30)
  }
})
