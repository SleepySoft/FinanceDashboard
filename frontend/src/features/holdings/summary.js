const money = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 0 })
export function signedMoney(value) {
  return (value > 0 ? '+' : value < 0 ? '-' : '') + '¥' + money.format(Math.abs(value))
}

export function validQuote(price) {
  return Number.isFinite(price) && price > 0
}

// 已实现盈亏包含清仓记录，市值与浮动盈亏需要所有在持股票的报价。
export function summarizeHoldings(positions, quotes) {
  let count = 0
  let missing = 0
  let cost = 0
  let marketValue = 0
  let realized = 0
  for (const h of positions) {
    realized += h.realized_pnl || 0
    if (h.quantity <= 0) continue
    count++
    cost += h.quantity * h.avg_cost
    const price = quotes[h.code]?.last_price
    if (validQuote(price)) marketValue += h.quantity * price
    else missing++
  }
  if (missing) return { count, missing, cost, realized, marketValue: null, pnl: null, pnlPct: null }
  const pnl = marketValue - cost
  return { count, missing, cost, realized, marketValue, pnl, pnlPct: cost > 0 ? pnl / cost * 100 : 0 }
}
