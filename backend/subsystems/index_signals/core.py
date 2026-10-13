"""
Index Signals — 大盘指数征兆信号系统
====================================

设计原则（来自 2026-10-13 回测结论，见 docs 与提交记录）：
- 信号必须带 regime 标签（close vs MA60 / MA60 斜率）——回测证明：
  顶背离/死叉/空头排列只在下跌趋势中有效，牛市段全部反指；
  缩量反弹是唯一跨牛熊稳健的信号。
- 每个信号固化预测（T+5/10/20 方向），到期自动结算，累积命中率。
- 检测器统一接口 detect(df, code) -> list[dict]，回测与实盘同构。

数据源：东方财富公开 K 线接口（无需 token），指数日线增量缓存。
"""

import os
import sys
import json
import time
import uuid
import urllib.request
from datetime import datetime, timezone, timedelta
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


def get_index_frame(code: str) -> pd.DataFrame:
    """读缓存 → 增量拉取 → 更新缓存 → 返回完整 DataFrame。"""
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
        "close_vs_ma60": "above" if (not np.isnan(ma60) and close >= ma60) else "below",
        "ma60_slope": "up" if ma60 >= ma60_prev else "down",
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

def settle_pending(data: dict, frames: dict):
    """对未结算信号，用最新K线补齐 forward returns 并打分。"""
    by_date = {c: {str(r["time"].date()): r["close"] for _, r in df.iterrows()} for c, df in frames.items()}
    settled = 0
    for sig in data["signals"]:
        outcome = sig.setdefault("outcome", {})
        if outcome.get("settled"):
            continue
        closes = by_date.get(sig["code"], {})
        trigger = closes.get(sig["date"])
        if trigger is None:
            continue
        i_dates = [d for d in sorted(closes.keys()) if d > sig["date"]]
        hits = outcome.setdefault("hits", {})
        all_done = True
        for h in HORIZONS:
            key = f"fwd{h}"
            if len(i_dates) >= h:
                if outcome.get(key) is None:
                    actual = round((closes[i_dates[h - 1]] / trigger - 1) * 100, 2)
                    outcome[key] = actual
                    pred_up = sig["direction"] == "bullish"
                    hits[str(h)] = (actual > 0) if pred_up else (actual < 0)
            else:
                all_done = False
        if all_done:
            outcome["settled"] = True
            settled += 1
    return settled


def run_scan() -> dict:
    """完整执行一次：增量拉K线 → 结算 → 检测近60日新信号 → 入库。返回摘要。"""
    frames = {}
    errors = []
    for code in INDICES:
        try:
            frames[code] = enrich(get_index_frame(code))
        except Exception as e:
            errors.append(f"{code}: {e}")
    if not frames:
        return {"ok": False, "message": "所有指数数据拉取失败", "errors": errors}

    data = load_signals_data()

    # 1) 结算
    settled_n = settle_pending(data, frames)

    # 2) 检测：只跑最近60个交易日（历史信号已入库，避免全量重复）
    existing_keys = {(s["code"], s["detector"], s["date"]) for s in data["signals"]}
    new_n = 0
    for code, d in frames.items():
        # 检测器内部按 0..N-1 标签访问 Series；切片后必须重建连续索引。
        tail = d.tail(60 + 65).reset_index(drop=True)  # 留指标余量
        for det_name, fn in DETECTORS:
            try:
                found = fn(tail, code)
            except Exception as e:
                print(f"[index-signals] {det_name}@{code} 检测失败: {e}")
                errors.append(f"{det_name}@{code}: {type(e).__name__}: {e}")
                continue
            for s in found:
                if (s["code"], s["detector"], s["date"]) in existing_keys:
                    continue
                # 定位 regime 快照
                try:
                    i = int(np.where(tail["time"].dt.date.astype(str).values == s["date"])[0][0])
                    s["regime"] = regime_at(tail, i)
                    s["price_at_signal"] = s["regime"]["close"]
                except Exception:
                    s["regime"] = {}
                    s["price_at_signal"] = None
                s["id"] = f"sig_{uuid.uuid4().hex[:10]}"
                s["prediction"] = {"horizons": list(HORIZONS), "direction": s["direction"]}
                s["outcome"] = {"fwd5": None, "fwd10": None, "fwd20": None, "settled": False, "hits": {}}
                s["source"] = "live"
                s["created_at"] = _now()
                data["signals"].append(s)
                existing_keys.add((s["code"], s["detector"], s["date"]))
                new_n += 1

    # 3) 指数状态快照
    indices = {}
    for code, d in frames.items():
        last = d.iloc[-1]
        i = len(d) - 1
        reg = regime_at(d, i) if not np.isnan(d["ma60"][i]) else {}
        indices[code] = {
            "name": INDICES[code]["name"],
            "close": round(float(last["close"]), 2),
            "pct": round(float(last["pct"]), 2) if not np.isnan(last["pct"]) else None,
            "rsi6": round(float(last["rsi6"]), 1) if not np.isnan(last["rsi6"]) else None,
            "dif": round(float(last["dif"]), 2),
            "date": str(last["time"].date()),
            "regime": reg,
        }

    data["indices"] = indices
    data["verdicts"] = compute_verdicts(data, frames)
    data["events"] = compute_events(data, frames)
    data["last_scan"] = _now()
    data.setdefault("version", 1)
    save_signals_data(data)
    return {"ok": True, "new_signals": new_n, "settled": settled_n,
            "total": len(data["signals"]), "errors": errors}


def compute_stats(data: dict) -> list:
    """按 detector × direction × regime(close_vs_ma60) 聚合命中率。"""
    rows = {}
    for s in data.get("signals", []):
        reg = (s.get("regime") or {}).get("close_vs_ma60", "unknown")
        key = (s["detector"], s["direction"], reg)
        r = rows.setdefault(key, {"n": 0, "pending": 0, "hits": {str(h): [0, 0] for h in HORIZONS}, "sums": {str(h): 0.0 for h in HORIZONS}})
        r["n"] += 1
        oc = s.get("outcome") or {}
        if not oc.get("settled"):
            r["pending"] += 1
        for h in HORIZONS:
            k = str(h)
            v = oc.get(f"fwd{h}")
            if v is not None:
                r["sums"][k] += v
                if (oc.get("hits") or {}).get(k):
                    r["hits"][k][0] += 1
                r["hits"][k][1] += 1
    out = []
    for (det, direc, reg), r in sorted(rows.items()):
        row = {"detector": det, "direction": direc, "regime": reg, "n": r["n"], "pending": r["pending"]}
        for h in HORIZONS:
            k = str(h)
            n_hit, n_tot = r["hits"][k]
            row[f"hit{h}"] = round(n_hit / n_tot * 100) if n_tot else None
            row[f"avg{h}"] = round(r["sums"][k] / n_tot, 2) if n_tot else None
            row[f"ntot{h}"] = n_tot
        out.append(row)
    return out


# ─── 检测器评估结论（评级规则固化自 2026-10-13 回测） ────

VERDICTS = {
    "shrinking_rally":   {"verdict": "trusted", "note": "唯一跨牛熊稳健：缩量反弹=逃命窗口，T+20命中82%"},
    "top_divergence":    {"verdict": "regime",  "note": "仅下跌趋势有效（熊市段T+20均-10.7%），牛市段反指"},
    "rally_fail_ma20":   {"verdict": "regime",  "note": "下跌趋势中的反弹不过MA20=下跌中继，熊市段T+20均-3.1%"},
    "bear_alignment":    {"verdict": "regime",  "note": "空头排列形成后延续性良好，下跌趋势中有效"},
    "macd_cross":        {"verdict": "regime",  "note": "金叉牛市有效（T+20均+7.6%）转熊后反指；死叉熊市T+20均-6.3%"},
    "rsi6_extreme":      {"verdict": "regime",  "note": "极端超卖T+5命中88%但只限牛市；熊市接飞刀"},
    "ma_break_60":       {"verdict": "retired", "note": "跌破MA60本身滞后，已被空头排列覆盖，停用"},
    "vol_spike_drop":    {"verdict": "retired", "note": "放量下跌多是恐慌底而非续跌起点，停用"},
    "bot_divergence":    {"verdict": "retired", "note": "底背离在加速下跌段是接飞刀指令（T+10命中12%），停用"},
    "bearish_engulfing": {"verdict": "retired", "note": "高位吞没是趋势终结信号≠下跌预测（T+20命中0%），停用"},
}

VERDICT_LABEL = {"trusted": "✅ 稳健", "regime": "⚠️ 分状态", "retired": "❌ 证伪"}


def compute_verdicts(data: dict, frames: dict) -> list:
    """检测器评估表：评级 + 当前市场状态下实测表现。"""
    stats = compute_stats(data)
    # 当前市场 regime：多数指数 vs MA60
    current_regime = "below"
    if frames:
        below_n = sum(1 for d in frames.values() if len(d) and d["close"].iloc[-1] < d["ma60"].iloc[-1])
        current_regime = "below" if below_n >= len(frames) / 2 else "above"

    by_det = {}
    for r in stats:
        k = (r["detector"], r["direction"])
        if k not in by_det or r["regime"] == current_regime:
            by_det[k] = r  # 优先取当前 regime 的统计

    seen = set()
    out = []
    for det, v in VERDICTS.items():
        directions = [k[1] for k in by_det if k[0] == det]
        for direc in directions or [None]:
            seen.add(det)
            st = by_det.get((det, direc))
            out.append({
                "detector": det,
                "direction": direc,
                "verdict": v["verdict"],
                "verdict_label": VERDICT_LABEL[v["verdict"]],
                "note": v["note"],
                "current_regime": current_regime,
                "n": st["n"] if st else 0,
                "hit20": st["hit20"] if st else None,
                "avg20": st["avg20"] if st else None,
            })
    return out


# ─── 大跌事件复盘：事前信号视角 ─────────────────────────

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
            "worst_ret10": m["ret10"],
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
                "days_before": days_before,
            }
            # 信号至谷底的实际跌幅（用该指数自身K线）
            f = frames.get(s["code"])
            if f is not None and px:
                mrow = f[f["time"].dt.strftime("%Y-%m-%d") == m["trough_date"]]
                if len(mrow):
                    tc = float(mrow.iloc[0]["close"])
                    entry["move_to_trough"] = round((tc / px - 1) * 100, 2)
            if s["direction"] == "bearish":
                entry["verdict"] = "hit" if entry.get("move_to_trough", 0) < 0 else "miss"
                ev["warnings"].append(entry)
            else:
                entry["verdict"] = "hit" if entry.get("move_to_trough", 0) > 0 else "miss"
                ev["noise"].append(entry)
        ev["warnings"].sort(key=lambda x: x["date"])
        ev["noise"].sort(key=lambda x: x["date"])
        events.append(ev)
    events.sort(key=lambda e: e["trough_date"], reverse=True)
    return events[:20]
