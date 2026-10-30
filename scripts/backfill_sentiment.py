#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""情绪指标历史回填（一次性）：
- 涨停家数/跌停家数/最高连板/昨日涨停今日表现：tushare daily + stk_limit 重建
  （东财 push2ex 只服务当日/昨日，无远期历史；炸板率/封板资金仅自采集日起有）
- 龙虎榜净买入：东财 datacenter-web RPT_DAILYBILLBOARD_DETAILS（剔除三日榜口径）

用法： backend/venv/bin/python scripts/backfill_sentiment.py [起始日 YYYYMMDD，默认 20250701]
"""
import os
import sys
import time
import json
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from modules.sentiment import core  # noqa: E402
from tushare_config import get_tushare_token  # noqa: E402

import tushare as ts  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}

START = (sys.argv[1] if len(sys.argv) > 1 else "20250701").replace("-", "")


def lhb_for(date_yyyymmdd: str) -> dict:
    """历史龙虎榜。空结果=当日无榜（0），非 None。"""
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?"
           "sortColumns=TRADE_DATE,SECURITY_CODE&sortTypes=-1,1&pageSize=500&pageNumber=1"
           "&reportName=RPT_DAILYBILLBOARD_DETAILS"
           "&columns=SECURITY_CODE,TRADE_DATE,BILLBOARD_NET_AMT,EXPLAIN"
           f"&filter=(TRADE_DATE%3D%27{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:]}%27)")
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            rows = ((payload.get("result") or {}).get("data")) or []
            net, codes = 0.0, set()
            for r in rows:
                explain = r.get("EXPLAIN") or ""
                if any(k in explain for k in ("三日", "三个交易日", "累计")):
                    continue
                if r.get("SECURITY_CODE"):
                    codes.add(r["SECURITY_CODE"])
                try:
                    net += float(r.get("BILLBOARD_NET_AMT") or 0)
                except (TypeError, ValueError):
                    pass
            return {"lhb_net": round(net / 1e8, 2), "lhb_count": len(codes)}
        except Exception as e:
            if attempt == 2:
                print(f"  LHB {date_yyyymmdd} 失败: {e}")
                return {"lhb_net": None, "lhb_count": None}
            time.sleep(1.5 * (attempt + 1))


def main():
    pro = ts.pro_api(get_tushare_token())
    trade_dates = [d.replace("-", "") for d in core.trading_dates(
        start=f"{START[:4]}-{START[4:6]}-{START[6:]}")]
    if not trade_dates:
        print("无交易日历")
        return
    today = time.strftime("%Y%m%d")
    trade_dates = [d for d in trade_dates if d < today]  # 今天由实时采集负责
    print(f"回填区间 {trade_dates[0]} ~ {trade_dates[-1]}，共 {len(trade_dates)} 个交易日")

    data = core.load_data()
    history = {r["date"]: r for r in data.get("history", []) if r.get("date")}

    streak = {}            # ts_code -> 当前连续涨停天数
    prev_zt_codes = None   # 昨日涨停代码集
    done = 0
    for i, d in enumerate(trade_dates):
        ds = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        row = history.get(ds) or {"date": ds, "zt": None, "zb": None, "dt": None,
                                  "max_streak": None, "prev_zt_perf": None, "prev_zt_n": None,
                                  "zt_fund": None, "lhb_net": None, "lhb_count": None}
        try:
            daily = pro.daily(trade_date=d, fields="ts_code,trade_date,pct_chg,close")
            limits = pro.stk_limit(trade_date=d, fields="ts_code,up_limit,down_limit")
        except Exception as e:
            print(f"  {ds} tushare 失败，跳过: {e}")
            time.sleep(2)
            continue
        if daily is None or daily.empty:
            time.sleep(0.35)
            continue
        m = daily.merge(limits, on="ts_code", how="left") if limits is not None else daily
        m["up_limit"] = m.get("up_limit")
        is_zt = (m["up_limit"].notna()) & (m["close"] >= m["up_limit"] - 1e-6)
        is_dt = (m["down_limit"].notna()) & (m["close"] <= m["down_limit"] + 1e-6)
        zt_codes = set(m.loc[is_zt, "ts_code"])
        dt_n = int(is_dt.sum())

        for c in m["ts_code"]:
            if c in zt_codes:
                streak[c] = streak.get(c, 0) + 1
            elif streak.get(c):
                del streak[c]
        max_streak = max((streak[c] for c in zt_codes), default=0)

        perf, perf_n = None, 0
        if prev_zt_codes:
            today_chg = m.loc[m["ts_code"].isin(prev_zt_codes), "pct_chg"]
            perf_n = int(len(today_chg))
            if perf_n:
                perf = round(float(today_chg.mean()), 2)

        # 只填空字段，不覆盖 push2ex 实时口径已有的值（如最近一日的 zb/zt_fund）
        fills = {"zt": int(len(zt_codes)), "dt": dt_n,
                 "max_streak": max_streak, "prev_zt_perf": perf, "prev_zt_n": perf_n}
        for k, v in fills.items():
            if row.get(k) is None:
                row[k] = v
        if row.get("lhb_net") is None:
            row.update(lhb_for(d))

        history[ds] = row
        prev_zt_codes = zt_codes
        done += 1
        if done % 20 == 0:
            data["history"] = [history[k] for k in sorted(history)]
            core.save_data(data)
            print(f"  进度 {done}/{len(trade_dates)} ({ds})，已存盘")
        time.sleep(0.35)

    data["history"] = [history[k] for k in sorted(history)]
    core.save_data(data)
    print(f"完成：{done} 天，共 {len(data['history'])} 行")


if __name__ == "__main__":
    main()
