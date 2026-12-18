"""日频事件。所有基准只使用观察日前的数据，行业横截面包含全部有效报价。"""
import numpy as np
import pandas as pd

from . import trend

WINDOW = 120
MIN_HISTORY = 100
MIN_PEERS = 5


def peer_median(frame):
    """每个行业、每日一次排序，求去掉本人的中位数。"""
    peers = frame.loc[frame.industry.notna(), ["trade_date", "industry", "pct_chg"]]
    peers = peers.sort_values(["trade_date", "industry", "pct_chg"])
    groups = peers.groupby(["trade_date", "industry"], sort=False)
    rank = groups.cumcount().to_numpy()
    size = groups.pct_chg.transform("size").to_numpy()
    start = np.arange(len(peers)) - rank
    values = peers.pct_chg.to_numpy()

    def without_self(pos):
        return values[np.where(size > MIN_PEERS, start + pos + (rank <= pos), 0)]

    # Mask groups lacking enough peers before looking up their middle ranks.
    lo = np.maximum(0, (size - 2) // 2)
    hi = (size - 1) // 2
    if not len(peers):
        return pd.Series(np.nan, index=frame.index)
    result = (without_self(lo) + without_self(hi)) / 2
    result[size <= MIN_PEERS] = np.nan
    return pd.Series(result, index=peers.index).reindex(frame.index)


def describe(data, absolute=False):
    """Columns are sessions. Never include today's observation in the reference."""
    history = pd.DataFrame(data[:, :-1])
    n = history.count(axis=1).to_numpy()
    middle = history.median(axis=1).to_numpy()
    scale = history.sub(middle, axis=0).abs().median(axis=1).to_numpy() * 1.4826
    today = data[:, -1]
    valid = (n >= MIN_HISTORY) & np.isfinite(today)
    z = np.divide(today - middle, scale, out=np.full_like(today, np.nan),
                  where=valid & (scale > 1e-8))
    ref = np.abs(data) if absolute else data
    lower = (ref[:, :-1] < ref[:, -1:]).sum(axis=1)
    pct = np.divide(100.0 * lower, n, out=np.full_like(today, np.nan), where=valid)
    return dict(value=today, median=middle, scale=scale, z=z, percentile=pct, n=n)


def number(value, digits=4):
    return round(float(value), digits) if np.isfinite(value) else None


def sector_events(today, history):
    events = []
    for sector, group in today.groupby("industry"):
        count = len(group)
        if count < 10:
            continue
        baseline = history.loc[sector].dropna()
        if len(baseline) < MIN_HISTORY:
            continue
        move = group.pct_chg.median()
        breadth = ((group.pct_chg * np.sign(move)) > 0).sum()
        pct = (baseline.abs() < abs(move)).mean() * 100
        if breadth / count >= .75 and pct >= 97.5 and abs(move) >= 1:
            events.append(dict(sector=sector, count=count, aligned=int(breadth),
                               median=number(move), percentile=number(pct, 2)))
    return sorted(events, key=lambda row: -abs(row["median"]))


def detect(frame, dates, basic, study=None):
    """Input: validated daily bars, amount in thousands of CNY, returns in percent."""
    if len(dates) != WINDOW + 1 or dates != sorted(set(dates)):
        raise ValueError("交易日序列不完整")
    info = basic.set_index("ts_code")
    frame = frame.loc[frame.trade_date.isin(dates)].copy().reset_index(drop=True)
    frame["industry"] = frame.ts_code.map(info.industry).replace("", np.nan)
    frame["peer"] = peer_median(frame)
    frame["excess"] = frame.pct_chg - frame.peer
    frame["amplitude"] = (frame.high - frame.low) / frame.pre_close * 100
    today = frame.loc[frame.trade_date == dates[-1]].set_index("ts_code").sort_index()
    sector_groups = frame.groupby(["industry", "trade_date"]).pct_chg
    history = sector_groups.median().where(sector_groups.size() >= 10).unstack()
    sectors = sector_events(today, history.reindex(columns=dates[:-1]))
    codes = today.index
    indexed = frame.set_index(["ts_code", "trade_date"])

    def matrix(key):
        return indexed[key].unstack().reindex(index=codes, columns=dates).to_numpy(dtype=float)

    returns = matrix("pct_chg")
    amounts = matrix("amount") / 100000  # 千元 → 亿元
    metrics = {
        "price": describe(returns, True),
        "excess": describe(matrix("excess"), True),
        "amount": describe(amounts),
        "range": describe(matrix("amplitude")),
    }
    valid = metrics["price"]["n"] >= MIN_HISTORY
    # Link bars using the exchange-adjusted previous close to avoid ex-rights gaps.
    close = matrix("close")
    pre = matrix("pre_close")
    ratio = np.where(np.isfinite(close), pre / close, 1)
    path = np.ones_like(close)
    path[:, :-1] = np.cumprod(ratio[:, :0:-1], axis=1)[:, ::-1]
    path *= close[:, -1:]
    factor = path / close
    high = matrix("high") * factor
    low = matrix("low") * factor
    opening = matrix("open") * factor
    path[~np.isfinite(close)] = np.nan
    rows = []
    for i in np.flatnonzero(valid):
        code = codes[i]
        tags = []
        change = returns[i, -1]
        activity = metrics["amount"]
        multiple = activity["value"][i] / activity["median"][i]
        active = activity["percentile"][i] >= 99 and multiple >= 2

        def extreme(key):
            m = metrics[key]
            return m["percentile"][i] >= 99 and abs(m["z"][i]) >= 3.5

        excess = metrics["excess"]["value"][i]
        if extreme("excess") and abs(excess) >= 2:
            tags.append("独立走强" if excess > 0 else "独立走弱")
        if extreme("price") and abs(change) >= 2:
            tags.append("异常上涨" if change > 0 else "异常下跌")
        if extreme("range") and metrics["range"]["z"][i] > 0:
            tags.append("波动扩张")
        prior = np.flatnonzero(np.isfinite(close[i, :-1]))[-20:]
        ceiling, floor = high[i, prior].max(), low[i, prior].min()
        if active:
            tags.append("异常放量")
            if close[i, -1] > ceiling:
                tags.append("放量突破")
            elif close[i, -1] < floor:
                tags.append("放量跌破")
            elif abs(change) <= 1:
                tags.append("放量滞涨")
        if not tags:
            continue
        row = today.loc[code]
        evidence = {key: {k: number(v[i], 6) for k, v in m.items()} for key, m in metrics.items()}
        rows.append(dict(
            code=code, name=info.at[code, "name"] if code in info.index else code,
            sector=row.industry if pd.notna(row.industry) else "",
            change_pct=number(change), close=number(row.close), peer=number(row.peer),
            excess=number(excess), amount_ratio=number(multiple), tags=tags,
            high20=number(ceiling), low20=number(floor), metrics=evidence,
            bars=[[dates[j], number(opening[i, j]), number(high[i, j]), number(low[i, j]),
                   number(path[i, j]), number(amounts[i, j], 6)] for j in range(len(dates)-60, len(dates))
                  if np.isfinite(close[i, j])],
        ))
    rows.sort(key=lambda x: -abs(x["excess"] or 0))
    result = dict(version=2, total=len(today), valid=int(valid.sum()),
                comparable=int((np.isfinite(metrics["excess"]["z"]) & valid).sum()),
                stocks=rows, sectors=sectors, stock_count=len(rows), sector_count=len(sectors))

    trends = trend.evaluate(returns, amounts, dates, codes)
    for row in trends["rows"]:
        code = row["code"]
        name = info.at[code, "name"] if code in info.index else None
        sector = today.at[code, "industry"]
        row.update(name=name if isinstance(name, str) and name else code,
                   sector=sector if isinstance(sector, str) else "")
    result["trend"] = trends

    if study:
        moves = indexed["pct_chg"].unstack().reindex(columns=dates)
        benchmarks = indexed["peer"].unstack().reindex(columns=dates)
        study(result, dates, moves, benchmarks)
    return result
