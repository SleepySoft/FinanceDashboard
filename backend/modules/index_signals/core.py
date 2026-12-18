"""Six unchanged index triggers, evaluated on newly fetched China-close daily bars.

Operational scan/results do not read or write the legacy daily cache; the
default cache-enabled accessor is retained solely for compatibility.
Historical signal ratings are not operational outcome statistics.
"""

import os
import sys
import json
import time
import uuid
import urllib.request
from datetime import datetime, timezone, timedelta, time as civil_time
from threading import Lock
from typing import Optional

import pandas as pd
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR))), "data")
SIGNALS_FILE = os.path.join(REPORTS_DIR, "_index_signals.json")
DAILY_CACHE_FILE = os.path.join(REPORTS_DIR, "_index_daily_cache.json")

INDICES = {
    "000001.SH": {"secid": "1.000001", "name": "上证指数"},
    "399001.SZ": {"secid": "0.399001", "name": "深证成指"},
    "399006.SZ": {"secid": "0.399006", "name": "创业板指"},
    "000300.SH": {"secid": "1.000300", "name": "沪深300"},
    "000688.SH": {"secid": "1.000688", "name": "科创50"},
    "000016.SH": {"secid": "1.000016", "name": "上证50"},
}

HORIZONS = (5, 10, 20)
CHINA = timezone(timedelta(hours=8), name="Asia/Shanghai")
FINAL_AFTER = civil_time(16, 10)
_SCAN_LOCK = Lock()


def _china_now():
    return datetime.now(CHINA)


def _expected_date(now=None):
    now = (now or _china_now()).astimezone(CHINA)
    day = now.date()
    if now.time() < FINAL_AFTER:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def _parse_timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(CHINA) if parsed.tzinfo is not None else None
    except (AttributeError, ValueError, TypeError):
        return None


def signal_source(signal):
    source = signal.get("source")
    if source in ("confirmed_day", "retrospective"):
        return source
    if source == "backtest":
        return "legacy_backtest"
    if source == "live":
        created = _parse_timestamp(signal.get("created_at"))
        if created:
            return "legacy_same_day" if created.date().isoformat() == signal.get("date") else "legacy_retrospective"
    return "legacy_unknown"


def signal_key(signal):
    return "|".join(str(signal.get(key) or "") for key in ("code", "detector", "date", "direction"))


# ─── 数据防护（与 main.py 同模式，独立实现避免循环导入） ───

def _safe_json_load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if default is not None and not isinstance(data, type(default)):
            return default
        return data
    except Exception:
        return default


def _atomic_json_dump(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _now():
    return datetime.now(timezone.utc).isoformat()


# ─── 数据获取：东方财富指数日线 ────────────────────────

def fetch_index_daily(code: str, beg: str = "20240101") -> pd.DataFrame:
    """拉取指数日线（不复权）。返回 DataFrame[time, open, close, low, high, volume]。
    失败抛异常，由调用方决定降级。"""
    secid = INDICES[code]["secid"]
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6"
        f"&fields2=f51,f52,f53,f54,f55,f56&klt=101&fqt=0"
        f"&beg={beg}&end=20500101&lmt=10000"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    klines = (payload.get("data") or {}).get("klines") or []
    rows = []
    for line in klines:
        p = line.split(",")
        if len(p) < 6:
            continue
        rows.append({
            "time": p[0], "open": float(p[1]), "close": float(p[2]),
            "high": float(p[3]), "low": float(p[4]), "volume": float(p[5]),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError(f"指数 {code} 无K线数据")
    df["time"] = pd.to_datetime(df["time"])
    return df


def load_daily_cache() -> dict:
    """{code: [[date_str, open, close, low, high, volume], ...]} 按日期升序。"""
    cache = _safe_json_load(DAILY_CACHE_FILE, {})
    if not isinstance(cache, dict):
        return {}

    # 兼容 2026-10-13 之前 high/low 写反的历史缓存。统一在内存中修正，
    # 下次成功增量拉取时随正常缓存写入一并落盘。
    normalized = {}
    for code, rows in cache.items():
        if not isinstance(rows, list):
            continue
        clean_rows = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            item = list(row[:6])
            try:
                if float(item[3]) > float(item[4]):
                    item[3], item[4] = item[4], item[3]
            except (TypeError, ValueError):
                continue
            clean_rows.append(item)
        clean_rows.sort(key=lambda r: r[0])
        normalized[code] = clean_rows
    return normalized


def save_daily_cache(cache: dict):
    _atomic_json_dump(DAILY_CACHE_FILE, cache)


def get_index_frame(code: str, *, require_fresh=False, as_of=None) -> pd.DataFrame:
    """读缓存 → 增量拉取 → 更新缓存 → 返回完整 DataFrame。"""
    if require_fresh:
        # Pull the whole historical frame from the same source. A cache written
        # intraday (or a missing fetch masked by cache) cannot settle a result.
        limit = _expected_date(as_of)
        frame = fetch_index_daily(code).copy()
        dates = pd.to_datetime(frame["time"], errors="raise")
        data = frame.loc[dates.dt.strftime("%Y-%m-%d") <= limit].copy()
        data["time"] = dates.loc[data.index].dt.normalize()
        data = data[data["time"].dt.weekday < 5].sort_values("time")
        if data.empty or data["time"].duplicated().any():
            raise ValueError("invalid index session dates")
        prices = data[["open", "close", "low", "high", "volume"]].apply(pd.to_numeric, errors="raise")
        if (not np.isfinite(prices.to_numpy()).all() or
                not (prices[["open", "close", "low", "high"]] > 0).all().all() or
                not (prices["volume"] >= 0).all() or
                not (prices["high"] >= prices[["open", "close", "low"]].max(axis=1)).all() or
                not (prices["low"] <= prices[["open", "close", "high"]].min(axis=1)).all()):
            raise ValueError("invalid index daily OHLCV")
        return data.assign(**{col: prices[col] for col in prices}).reset_index(drop=True)

    cache = load_daily_cache()
    rows = cache.get(code, [])
    last_date = rows[-1][0].replace("-", "") if rows else "20240101"
    beg = (datetime.strptime(last_date, "%Y%m%d") - timedelta(days=10)).strftime("%Y%m%d") if rows else "20240101"
    try:
        fresh = fetch_index_daily(code, beg=beg)
        # 同一交易日的数据可能在盘中继续变化，必须用最新响应覆盖缓存，
        # 不能只追加从未出现过的日期。
        by_date = {r[0]: r for r in rows}
        for _, r in fresh.iterrows():
            ds = r["time"].strftime("%Y-%m-%d")
            by_date[ds] = [ds, r["open"], r["close"], r["low"], r["high"], r["volume"]]
        rows = sorted(by_date.values(), key=lambda r: r[0])
        cache[code] = rows
        save_daily_cache(cache)
    except Exception as e:
        print(f"[index-signals] {code} 增量拉取失败，使用缓存: {e}")
    df = pd.DataFrame(rows, columns=["time", "open", "close", "low", "high", "volume"])
    if df.empty:
        raise RuntimeError(f"指数 {code} 无可用缓存数据")
    df["time"] = pd.to_datetime(df["time"])
    for c in ["open", "close", "low", "high", "volume"]:
        df[c] = df[c].astype(float)
    return df.reset_index(drop=True)


# ─── 指标计算 ────────────────────────────────────────

def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def enrich(d: pd.DataFrame) -> pd.DataFrame:
    d = d.sort_values("time").reset_index(drop=True).copy()
    for n in [5, 10, 20, 60, 120, 250]:
        d[f"ma{n}"] = d["close"].rolling(n).mean()
    d["vma20"] = d["volume"].rolling(20).mean()
    d["dif"] = ema(d["close"], 12) - ema(d["close"], 26)
    d["dea"] = ema(d["dif"], 9)
    delta = d["close"].diff()
    for n in [6, 12, 24]:
        up = delta.clip(lower=0).rolling(n).mean()
        dn = (-delta.clip(upper=0)).rolling(n).mean()
        d[f"rsi{n}"] = 100 * up / (up + dn)
    low9 = d["low"].rolling(9).min()
    high9 = d["high"].rolling(9).max()
    rsv = (d["close"] - low9) / (high9 - low9) * 100
    K = rsv.ewm(com=2, adjust=False).mean()
    D = K.ewm(com=2, adjust=False).mean()
    d["j"] = 3 * K - 2 * D
    d["ret5"] = d["close"].pct_change(5)
    d["pct"] = d["close"].pct_change() * 100
    return d


def regime_at(d: pd.DataFrame, i: int) -> dict:
    """触发时刻的市场状态快照（regime filter 的输入）。"""
    close = d["close"][i]
    ma60 = d["ma60"][i]
    ma60_prev = d["ma60"][i - 5] if i >= 5 else ma60
    ma250 = d["ma250"][i] if not np.isnan(d["ma250"][i]) else None
    return {
        "close": round(float(close), 2),
        "ma60": round(float(ma60), 2) if not np.isnan(ma60) else None,
        "ma250": round(float(ma250), 2) if ma250 else None,
        "close_vs_ma60": ("above" if close > ma60 else "below" if close < ma60 else "equal") if np.isfinite(ma60) else "unknown",
        "ma60_slope": ("up" if ma60 > ma60_prev else "down" if ma60 < ma60_prev else "flat") if np.isfinite(ma60) and np.isfinite(ma60_prev) else "unknown",
        "close_vs_ma250": ("above" if close >= ma250 else "below") if ma250 else "unknown",
    }


# ─── 检测器（与回测同构，回测代码即本模块的单测） ────────

def _sig(code, date, detector, direction, strength, detail):
    return {
        "code": code, "date": date, "detector": detector,
        "direction": direction, "strength": round(float(strength), 3),
        "detail": detail,
    }


def detect_top_divergence(d, code):
    """价格创20日新高，DIF 与 RSI12 均低于前一高点 → 顶背离（回测：熊市段 T+20 均 -10.7%）"""
    out = []
    look = 20
    for i in range(look * 2, len(d)):
        if d["high"][i] >= d["high"][i - look:i].max():
            seg = d.iloc[i - look:i]
            j = seg["high"].idxmax()
            if d["high"][i] > d["high"][j] and d["dif"][i] < d["dif"][j] and d["rsi12"][i] < d["rsi12"][j]:
                strength = min(1.0, (d["dif"][j] - d["dif"][i]) / (abs(d["dif"][j]) + 1e-9))
                out.append(_sig(code, str(d.loc[i, "time"].date()), "top_divergence", "bearish",
                                max(0.3, strength),
                                {"high": round(d["high"][i], 2), "prev_high": round(d["high"][j], 2),
                                 "dif_now": round(d["dif"][i], 2), "dif_prev": round(d["dif"][j], 2),
                                 "rsi12_now": round(d["rsi12"][i], 1), "rsi12_prev": round(d["rsi12"][j], 1)}))
    return out


def detect_rally_fail(d, code):
    """下跌趋势中（收盘<MA20 超10日/10日窗口）5日反弹>1% 仍未收复 MA20 → 下跌中继
    （回测：熊市段 T+20 均 -3.1%；9/18-9/22 连续触发后一周创业板 -4.5%）"""
    out = []
    below = d["close"] < d["ma20"]
    below_days = below.rolling(10).sum()
    for i in range(20, len(d)):
        if below_days[i] >= 10 and d["ret5"][i] > 0.01 and d["close"][i] < d["ma20"][i]:
            win = d["close"][i - 2:i + 1]
            if all(w < d["ma20"][i] for w in win):
                out.append(_sig(code, str(d.loc[i, "time"].date()), "rally_fail_ma20", "bearish", 0.6,
                                {"ret5": round(d["ret5"][i] * 100, 2), "ma20": round(d["ma20"][i], 2)}))
    return out


def detect_shrinking_rally(d, code):
    """缩量反弹：5日涨>3% 且当日量<20日均量0.8 → 虚涨（回测：T+20 命中82%，中位 -7.5%，唯一跨牛熊稳健）"""
    out = []
    for i in range(25, len(d)):
        if d["ret5"][i] > 0.03 and d["volume"][i] < d["vma20"][i] * 0.8:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "shrinking_rally", "bearish", 0.4,
                            {"ret5": round(d["ret5"][i] * 100, 2),
                             "vol_ratio": round(d["volume"][i] / d["vma20"][i], 2)}))
    return out


def detect_bear_alignment(d, code):
    """空头排列形成：收盘<MA20<MA60 且3日前不成立（回测：熊市段 T+20 均 -3.1%）"""
    out = []
    for i in range(65, len(d)):
        now = d["close"][i] < d["ma20"][i] < d["ma60"][i]
        prev = d["close"][i - 3] < d["ma20"][i - 3] < d["ma60"][i - 3]
        if now and not prev:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "bear_alignment", "bearish", 0.7,
                            {"ma20": round(d["ma20"][i], 2), "ma60": round(d["ma60"][i], 2)}))
    return out


def detect_rsi6_extreme(d, code):
    """RSI6 极端：>90 且5日涨>4% → 高位超买（牛市反指，熊市有效，记录 regime）；
    <10 且5日跌>4% → 极端超卖（回测 T+5 命中88%，但熊市段失效，记录 regime）"""
    out = []
    for i in range(25, len(d)):
        if d["rsi6"][i] > 90 and d["ret5"][i] > 0.04:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "rsi6_extreme", "bearish",
                            (d["rsi6"][i] - 90) / 10 * 0.5 + 0.5, {"rsi6": round(d["rsi6"][i], 1)}))
        if d["rsi6"][i] < 10 and d["ret5"][i] < -0.04:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "rsi6_extreme", "bullish",
                            (10 - d["rsi6"][i]) / 10 * 0.5 + 0.5, {"rsi6": round(d["rsi6"][i], 1)}))
    return out


def detect_macd_cross(d, code):
    """DIF 高位死叉（>0）看空 / 低位金叉（<0）看多（回测：金叉牛市 T+20 均 +7.6%，转熊后反指——必须看 regime）"""
    out = []
    for i in range(30, len(d)):
        dead = d["dif"][i] < d["dea"][i] and d["dif"][i - 1] >= d["dea"][i - 1]
        gold = d["dif"][i] > d["dea"][i] and d["dif"][i - 1] <= d["dea"][i - 1]
        if dead and d["dif"][i] > 0:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "macd_cross", "bearish", 0.5,
                            {"dif": round(d["dif"][i], 2)}))
        if gold and d["dif"][i] < 0:
            out.append(_sig(code, str(d.loc[i, "time"].date()), "macd_cross", "bullish", 0.5,
                            {"dif": round(d["dif"][i], 2)}))
    return out


DETECTORS = [
    ("top_divergence", detect_top_divergence),
    ("rally_fail_ma20", detect_rally_fail),
    ("shrinking_rally", detect_shrinking_rally),
    ("bear_alignment", detect_bear_alignment),
    ("rsi6_extreme", detect_rsi6_extreme),
    ("macd_cross", detect_macd_cross),
]

# 已被回测证伪、不上线（保留记录防止未来误加回来）：
# - bearish_engulfing：6次触发 T+20 命中 0%，趋势终结信号≠下跌预测信号
# - bot_divergence：底背离在加速下跌段是接飞刀指令（T+10 命中 12%）
# - rsi超买看空在牛市段纯反指（记录 regime 后保留 rsi6_extreme 的双向）


# ─── 存储 ────────────────────────────────────────────

def load_signals_data() -> dict:
    data = _safe_json_load(SIGNALS_FILE, {})
    if not isinstance(data, dict):
        return {}
    if not isinstance(data.get("signals"), list):
        data["signals"] = []
    return data


def save_signals_data(data: dict):
    _atomic_json_dump(SIGNALS_FILE, data)


# ─── 每日任务：拉数据 → 结算 → 检测 → 去重入库 ──────────

def settle_pending(data: dict, frames: dict, *, session_dates=None):
    """Use the observed common-market date axis. Known gaps are not losses."""
    by_code = {c: {str(r["time"].date()): float(r["close"]) for _, r in df.iterrows()}
               for c, df in frames.items()}
    sessions = sorted(set(session_dates) if session_dates is not None else
                      {day for closes in by_code.values() for day in closes})
    positions = {day: i for i, day in enumerate(sessions)}
    settled = 0
    for sig in data["signals"]:
        outcome = sig.setdefault("outcome", {})
        if outcome.get("settled"):
            continue
        closes = by_code.get(sig["code"], {})
        trigger = closes.get(sig["date"])
        pos = positions.get(sig["date"])
        if trigger is None or pos is None or not np.isfinite(trigger) or trigger <= 0:
            continue
        for h in HORIZONS:
            key = f"fwd{h}"
            path = sessions[pos + 1:pos + h + 1]
            if (outcome.get(key) is None and len(path) == h
                    and all(d in closes and np.isfinite(closes[d]) and closes[d] > 0 for d in path)):
                unrounded = (closes[path[-1]] / trigger - 1) * 100
                outcome[key] = round(unrounded, 2)
                outcome.setdefault("hits", {})[str(h)] = unrounded > 0 if sig["direction"] == "bullish" else unrounded < 0
                verified = outcome.setdefault("verified_horizons", [])
                if h not in verified:
                    verified.append(h)
        if all(outcome.get(f"fwd{h}") is not None for h in HORIZONS):
            outcome["settled"] = True
            settled += 1
    return settled


def market_snapshot(indices, *, now=None):
    now = now or _china_now()
    expected = _expected_date(now)
    rows = {}
    for code, spec in INDICES.items():
        row = dict((indices or {}).get(code) or {})
        observed = _parse_timestamp(row.get("verified_at"))
        confirmed = bool(observed and observed <= now.astimezone(CHINA)
                         and row.get("date") == expected and _expected_date(observed) == expected)
        freshness = ("confirmed" if confirmed else "stale" if row.get("date") and row["date"] < expected
                     else "unknown")
        rows[code] = {"name": spec["name"], **row, "freshness": freshness}
    aligned = [row for row in rows.values() if row["freshness"] == "confirmed"]
    regimes = [row.get("regime") or {} for row in aligned]
    above = sum(r.get("close_vs_ma60") == "above" for r in regimes)
    below = sum(r.get("close_vs_ma60") == "below" for r in regimes)
    slope_up = sum(r.get("ma60_slope") == "up" for r in regimes)
    slope_down = sum(r.get("ma60_slope") == "down" for r in regimes)
    equal = sum(r.get("close_vs_ma60") == "equal" for r in regimes)
    flat = sum(r.get("ma60_slope") == "flat" for r in regimes)
    complete = (len(aligned) == len(INDICES) and above + below + equal == len(INDICES)
                and slope_up + slope_down + flat == len(INDICES))
    direction = "unknown"
    if complete:
        majority = len(INDICES) // 2 + 1
        direction = "up" if above >= majority else "down" if below >= majority else "mixed"
    market = {"status": "ready" if complete else ("partial" if aligned else "unavailable"),
              "date": expected if aligned else None, "expected": len(INDICES), "available": len(aligned),
              "direction": direction, "above": above, "below": below, "equal": equal, "slope_up": slope_up,
              "slope_down": slope_down, "slope_flat": flat, "reason": "aligned" if complete else
              ("incomplete_breadth" if aligned else "no_verified_rows_for_expected_date")}
    return market, rows


def run_scan() -> dict:
    """Single shared scan slot for the API and in-process scheduler."""
    if not _SCAN_LOCK.acquire(blocking=False):
        return {"ok": False, "status": "busy", "message": "指数扫描正在进行", "errors": [], "new_signals": None}
    try:
        return _run_scan(_china_now())
    finally:
        _SCAN_LOCK.release()


def _run_scan(now):
    expected = _expected_date(now)
    stamp = now.isoformat()
    summary = {"attempted_at": stamp, "expected_date": expected, "errors": [],
               "available": 0, "new_signals": None, "settled": 0, "detectors_complete": False}
    data = load_signals_data()
    prev_summary = data.get("scan_summary") or {}
    # The cutoff chooses a closed session; it does not block scanning older data.
    # Only skip an already-confirmed, fully scanned prior session, never a partial one.
    if (expected != now.date().isoformat()
            and prev_summary.get("expected_date") == expected
            and prev_summary.get("status") == "success"
            and prev_summary.get("detectors_complete") is True):
        market, _ = market_snapshot(data.get("indices", {}), now=now)
        if market["status"] == "ready":
            return {**summary, "ok": True, "status": "up_to_date", "available": market["available"],
                    "detectors_complete": True, "total": len(data["signals"]),
                    "message": f"{expected} 已完整扫描，无需重复补扫"}

    frames = {}
    errors = summary["errors"]
    for code in INDICES:
        try:
            # Keep this extra cutoff even if a custom implementation returns unfiltered frames.
            raw = get_index_frame(code, require_fresh=True, as_of=now)
            dates = pd.to_datetime(raw["time"])
            raw = raw.loc[(dates.dt.strftime("%Y-%m-%d") <= expected) & (dates.dt.weekday < 5)]
            if raw.empty:
                raise ValueError("no eligible daily bars")
            frames[code] = enrich(raw)
        except Exception as exc:
            errors.append(f"{code}: {type(exc).__name__}")
    previous_keys = prev_summary.get("latest_signal_keys", []) if prev_summary.get("expected_date") == expected else []
    if not frames:
        summary.update(ok=False, status="failed", message="本次指数数据全部刷新失败，保留上次可用快照",
                       total=len(data["signals"]), latest_signal_keys=previous_keys)
        data["scan_summary"] = summary
        save_signals_data(data)
        return summary

    # Historical returns use fresh rows; if any feed did not refresh, defer settlement
    # rather than guessing a common market calendar from a fraction of the instruments.
    aligned_frames = {code: df for code, df in frames.items() if str(df.iloc[-1]["time"].date()) == expected}
    summary["settled"] = settle_pending(data, aligned_frames) if len(aligned_frames) == len(INDICES) else 0
    prior_indices = dict(data.get("indices") or {})
    existing_keys = {signal_key(s) for s in data["signals"]}
    new_n = 0
    verified_keys = set(previous_keys)
    for code, d in frames.items():
        last = d.iloc[-1]
        last_day = str(last["time"].date())
        if last_day != expected:
            errors.append(f"{code}: 未取得目标日期的收盘日线")
        else:
            summary["available"] += 1
        old = prior_indices.get(code) or {}
        previous_day = old.get("date") or ""
        if previous_day < last_day or (previous_day == last_day and (last_day == expected or not old.get("verified_at"))):
            reg = regime_at(d, len(d)-1) if not np.isnan(last["ma60"]) else {}
            prior_indices[code] = {
                "name": INDICES[code]["name"], "close": round(float(last["close"]), 2),
                "pct": round(float(last["pct"]), 2) if np.isfinite(last["pct"]) else None,
                "rsi6": round(float(last["rsi6"]), 1) if np.isfinite(last["rsi6"]) else None,
                "dif": round(float(last["dif"]), 2), "date": last_day, "regime": reg,
                **({"verified_at": stamp} if last_day == expected else {}),
            }
        if last_day != expected:
            continue
        # Keep the same detector warmup/tail and rules. Compute classifications
        # from the full causal frame rather than the truncated 125-row slice.
        tail = d.tail(60 + 65).reset_index(drop=True)
        offsets = {str(day.date()): i for i, day in enumerate(d["time"])}
        for det_name, fn in DETECTORS:
            try:
                found = fn(tail, code)
            except Exception as exc:
                errors.append(f"{det_name}@{code}: {type(exc).__name__}")
                continue
            if last_day == expected:
                verified_keys = {key for key in verified_keys if not key.startswith(f"{code}|{det_name}|")}
            for signal in found:
                event_day = signal["date"]
                if event_day not in offsets:
                    continue
                if event_day == expected and last_day == expected:
                    verified_keys.add(signal_key(signal))
                key = signal_key(signal)
                if key in existing_keys:
                    continue
                signal["regime"] = regime_at(d, offsets[event_day])
                signal["price_at_signal"] = signal["regime"]["close"]
                signal["id"] = f"sig_{uuid.uuid4().hex[:10]}"
                signal["prediction"] = {"horizons": list(HORIZONS), "direction": signal["direction"]}
                signal["outcome"] = {"fwd5": None, "fwd10": None, "fwd20": None, "settled": False, "hits": {}}
                signal["source"] = "confirmed_day" if event_day == expected == now.date().isoformat() else "retrospective"
                signal["created_at"] = stamp
                data["signals"].append(signal)
                existing_keys.add(key)
                new_n += 1
    data["indices"] = prior_indices
    ready = summary["available"] == len(INDICES) and not errors
    if ready:
        data["events"] = compute_events(data, frames)
        data["last_scan"] = _now()
    summary.update(ok=ready, new_signals=new_n if ready or new_n else None, status="success" if ready else ("partial" if summary["available"] else "failed"),
                   message="指数收盘扫描完成" if ready else "指数扫描未完整完成，请查看数据或检测器状态",
                   total=len(data["signals"]), latest_signal_keys=sorted(verified_keys), detectors_complete=ready)
    data["scan_summary"] = summary
    data.setdefault("version", 1)
    save_signals_data(data)
    return summary


def compute_stats(data: dict) -> list:
    """Group by exact at-signal regime and origin, without fallback across strata."""
    rows = {}
    for signal in data.get("signals", []):
        regime = signal.get("regime") or {}
        # Legacy snapshots could mark unavailable MA60 as below/down.
        ma60_ok = "ma60" not in regime or regime["ma60"] is not None
        key = (signal["detector"], signal["direction"], signal_source(signal),
               regime.get("close_vs_ma60") or "unknown" if ma60_ok else "unknown",
               regime.get("ma60_slope") or "unknown" if ma60_ok else "unknown",
               regime.get("close_vs_ma250") or "unknown")
        row = rows.setdefault(key, {"n": 0, "pending": 0, "samples": {h: [] for h in HORIZONS}})
        row["n"] += 1
        outcome = signal.get("outcome") or {}
        row["pending"] += not outcome.get("settled")
        for h in HORIZONS:
            value = outcome.get(f"fwd{h}")
            hit = (outcome.get("hits") or {}).get(str(h))
            if type(hit) is bool and type(value) in (int, float) and np.isfinite(value):
                row["samples"][h].append((value, hit, h in (outcome.get("verified_horizons") or [])))
    result = []
    for (det, direction, source, regime, slope, long_regime), values in sorted(rows.items()):
        row = {"detector": det, "direction": direction, "source": source, "regime": regime,
               "ma60_slope": slope, "close_vs_ma250": long_regime, "n": values["n"], "pending": values["pending"]}
        for h, items in values["samples"].items():
            count = len(items)
            hits = sum(hit for _, hit, _ in items)
            row.update({f"ntot{h}": count, f"nhit{h}": hits,
                        f"nverified{h}": sum(verified for _, _, verified in items),
                        f"hit{h}": round(100*hits/count) if count else None,
                        f"avg{h}": round(sum(value for value, _, _ in items)/count, 2) if count else None})
        result.append(row)
    return result



def compute_events(data: dict, frames: dict, lookback_days: int = 30, min_drop: float = 5.0) -> list:
    """识别大跌段落（10日跌幅≤-5%），关联事前信号。
    回答的问题：这波大跌之前，系统看到了什么？"""
    raw = []
    for code, d in frames.items():
        if len(d) < 15:
            continue
        dd = d.sort_values("time").reset_index(drop=True).copy()
        dd["ret10"] = dd["close"].pct_change(10) * 100
        mask = dd["ret10"] <= -min_drop
        seg_id = (mask != mask.shift()).cumsum()
        for _, grp in dd[mask].groupby(seg_id):
            trough_i = int(grp["close"].idxmin())
            trough = dd.loc[trough_i]
            raw.append({
                "code": code,
                "trough_date": str(trough["time"].date()),
                "trough_close": round(float(trough["close"]), 2),
                "ret10": round(float(trough["ret10"]), 2),
                "peak_close": round(float(dd.loc[trough_i - 10, "close"]), 2) if trough_i >= 10 else None,
            })

    # 同期事件跨指数合并（谷底日相差≤5天视为同一波）
    raw.sort(key=lambda e: e["trough_date"])
    merged = []
    for e in raw:
        if merged and abs((pd.Timestamp(e["trough_date"]) - pd.Timestamp(merged[-1]["trough_date"])).days) <= 5:
            merged[-1]["indices"].append(e)
            if e["ret10"] < merged[-1]["ret10"]:
                merged[-1]["trough_date"] = e["trough_date"]
                merged[-1]["ret10"] = e["ret10"]
        else:
            merged.append({"trough_date": e["trough_date"], "ret10": e["ret10"], "indices": [e]})

    signals = data.get("signals", [])
    events = []
    for m in merged:
        trough_date = pd.Timestamp(m["trough_date"])
        ev = {
            "trough_date": m["trough_date"],
            "worst_ret10": m["ret10"], "association_days": lookback_days, "includes_same_day": True,
            "indices": [f"{INDICES.get(x['code'],{}).get('name',x['code'])} {x['ret10']}%" for x in m["indices"]],
            "warnings": [],   # 事前看空/预警信号
            "noise": [],      # 事前看多（接飞刀）信号
        }
        for s in signals:
            sd = pd.Timestamp(s["date"])
            if not (trough_date - pd.Timedelta(days=lookback_days) <= sd <= trough_date):
                continue
            if s["code"] not in [x["code"] for x in m["indices"]] and len(m["indices"]) < 6:
                continue
            days_before = (trough_date - sd).days
            px = s.get("price_at_signal")
            entry = {
                "date": s["date"], "code": s["code"],
                "name": INDICES.get(s["code"], {}).get("name", s["code"]),
                "detector": s["detector"], "direction": s["direction"],
                "days_before": days_before, "move_to_trough": None,
                "source": signal_source(s), "created_at": s.get("created_at"),
            }
            # 信号至谷底的实际跌幅（用该指数自身K线）
            f = frames.get(s["code"])
            if f is not None and isinstance(px, (int, float)) and np.isfinite(px) and px > 0:
                mrow = f[f["time"].dt.strftime("%Y-%m-%d") == m["trough_date"]]
                if len(mrow):
                    tc = float(mrow.iloc[0]["close"])
                    entry["move_to_trough"] = round((tc / px - 1) * 100, 2)
            move = entry["move_to_trough"]
            direction = s["direction"]
            entry["verdict"] = ("unknown" if move is None or days_before == 0 else
                                ("hit" if (move < 0 if direction == "bearish" else move > 0) else "miss"))
            ev["warnings" if direction == "bearish" else "noise"].append(entry)
        ev["warnings"].sort(key=lambda x: x["date"])
        ev["noise"].sort(key=lambda x: x["date"])
        events.append(ev)
    events.sort(key=lambda e: e["trough_date"], reverse=True)
    return events[:20]
