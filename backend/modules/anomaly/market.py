"""按交易日读取全市场日线。复用已核对的历史截面，不缓存未完成的扫描日。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

import numpy as np
import pandas as pd
import requests

from .events import WINDOW
from .core import REPORTS_DIR
from tushare_config import get_tushare_token, rotated_local_token

SHANGHAI = timezone(timedelta(hours=8))
CACHE = Path(REPORTS_DIR) / "_anomaly_cache"
FIELDS = ["ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "pct_chg", "amount"]
PAGE = 5000


class ScanError(Exception):
    """Safe to show in the browser."""


class Market:
    def __init__(self):
        self.token = get_tushare_token()
        if not self.token:
            raise ScanError("请在设置中配置 Tushare Token")
        self.session = requests.Session()
        self.last = 0

    def query(self, api, fields, **params):
        for attempt in range(3):
            time.sleep(max(0, self.last + .22 - time.monotonic()))
            self.last = time.monotonic()
            try:
                res = self.session.post("https://api.tushare.pro", timeout=(5, 25),
                                        json=dict(api_name=api, token=self.token, params=params,
                                                  fields=",".join(fields)))
                res.raise_for_status()
                payload = res.json()
                if payload.get("code") == 40101:
                    replacement = rotated_local_token(self.token)
                    if replacement and attempt < 2:
                        self.token = replacement
                        continue
                    raise ScanError("Tushare Token 无效，请在设置中更新")
                if payload.get("code") != 0:
                    if "分钟" in str(payload.get("msg")) and attempt < 2:
                        time.sleep(61)
                        continue
                    raise ScanError(f"Tushare {api} 请求失败，请检查权限或频率限制")
                data = payload["data"]
                if not data["items"]:
                    return pd.DataFrame(columns=fields)
                return pd.DataFrame(data["items"], columns=data["fields"])[fields]
            except (requests.RequestException, KeyError, TypeError, ValueError):
                if attempt == 2:
                    raise ScanError(f"Tushare {api} 暂不可用或响应格式异常") from None
                time.sleep(2 ** attempt)

    def pages(self, api, fields, **params):
        chunks = []
        for offset in range(0, 50000, PAGE):
            page = self.query(api, fields, limit=PAGE, offset=offset, **params)
            if not page.empty:
                chunks.append(page)
            if len(page) < PAGE:
                break
        else:
            raise ScanError(f"{api} 分页异常")
        if not chunks:
            raise ScanError(f"{params.get('trade_date', '')} {api} 暂无数据，请稍后重试")
        data = pd.concat(chunks, ignore_index=True)
        if data.ts_code.duplicated().any() or data.ts_code.isna().any():
            raise ScanError(f"{api} 分页存在重复或缺失代码")
        return data

    def calendar(self, selected=None):
        now = datetime.now(SHANGHAI)
        cutoff = now.date() if (now.hour, now.minute) >= (16, 10) else now.date() - timedelta(days=1)
        try:
            end = datetime.strptime(selected.replace("-", ""), "%Y%m%d").date() if selected else cutoff
        except ValueError:
            raise ScanError("日期应为 YYYY-MM-DD") from None
        if end > cutoff:
            raise ScanError("请在交易日北京时间 16:10 后扫描当日行情")
        cal = self.query("trade_cal", ["cal_date", "is_open"], exchange="SSE",
                         start_date=(end - timedelta(days=250)).strftime("%Y%m%d"),
                         end_date=end.strftime("%Y%m%d"))
        days = sorted(set(cal.loc[cal.is_open.astype(str) == "1", "cal_date"].astype(str)))
        if (len(days) <= WINDOW or not all(d.isdigit() and len(d) == 8 for d in days)
                or cal.cal_date.astype(str).max() != end.strftime("%Y%m%d")):
            raise ScanError("交易日历不完整，无法构建历史基准")
        if selected and days[-1] != end.strftime("%Y%m%d"):
            raise ScanError("所选日期不是可用交易日")
        return days[-WINDOW-1:]

    def day(self, day, minimum, fresh=False):
        path = CACHE / f"{day}.csv"
        if not fresh and path.exists():
            try:
                return validate_day(pd.read_csv(path, dtype={"trade_date": str}), day, minimum)
            except (OSError, KeyError, TypeError, ValueError, ScanError):
                pass
        df = validate_day(self.pages("daily", FIELDS, trade_date=day), day, minimum)
        CACHE.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        df.to_csv(temp, index=False)
        temp.replace(path)
        return df

    def history(self, days, update):
        info = self.pages("stock_basic", ["ts_code", "name", "industry", "list_date"],
                          exchange="", list_status="L")
        if len(info) < 4000:
            raise ScanError("股票基础信息覆盖不足，未生成结果")
        info["name"] = info.name.fillna(info.ts_code)
        listed = info.list_date.fillna("").astype(str)
        frames = []
        for n, day in enumerate(reversed(days)):
            update(f"核对日线 {n+1}/{len(days)} · {day}")
            minimum = max(1, int((listed <= day).sum() * .95))
            df = self.day(day, minimum, fresh=n == 0)
            if n == 0 and df.ts_code.isin(info.ts_code).mean() < .95:
                raise ScanError("行业名录与当日行情匹配不足 95%")
            frames.append(df)
        return pd.concat(frames, ignore_index=True), info


def validate_day(df, day, minimum):
    df = df[FIELDS].copy()
    if not df.trade_date.eq(day).all() or df.ts_code.duplicated().any():
        raise ScanError(f"{day} 行情日期或代码重复异常")
    for col in FIELDS[2:]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    valid = (df.ts_code.astype(str).str.fullmatch(r"\d{6}\.(SH|SZ|BJ)", na=False)
             & np.isfinite(df[FIELDS[2:]]).all(axis=1)
             & (df[["low", "pre_close", "amount"]] > 0).all(axis=1)
             & (df.low <= df[["open", "close"]].min(axis=1))
             & (df.high >= df[["open", "close"]].max(axis=1)))
    if valid.sum() < minimum:
        raise ScanError(f"{day} 有效行情仅 {valid.sum()} 条，低于覆盖要求 {minimum} 条")
    return df.loc[valid]
