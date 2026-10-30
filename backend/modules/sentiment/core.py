"""市场情绪温度计
==================
日频采集 A 股投机/热度情绪指标，归一化后在前端叠加成一张多线图。

指标（全部市场级，日频）：
- zt          涨停家数（收盘口径，盘中为实时池）
- zb          炸板家数 → 炸板率 = zb/(zt+zb)
- dt          跌停家数
- max_streak  最高连板数
- prev_zt_perf 昨日涨停股今日平均涨跌幅（%）——打板赚钱效应
- zt_fund     涨停池封板资金合计（亿元）——封板强度
- lhb_net     龙虎榜净买入合计（亿元，剔除三日榜口径重复）——游资活跃度
- lhb_count   龙虎榜上榜家数

数据源与口径：
- 涨停/炸板/跌停/昨日涨停池：东财 push2ex（免 token，只服务最近 1-2 个交易日）。
  历史区间（约 2025-07 起）由 scripts/backfill_sentiment.py 用 tushare 日线+涨跌停价重建；
  炸板率/封板资金无法重建，历史为 null。
- 龙虎榜：datacenter-web RPT_DAILYBILLBOARD_DETAILS，约 18:00 后发布；
  因此同一天允许晚间二次采集补齐 lhb 字段。
- 历史交易日历取自 data/_index_daily_cache.json（上证指数缓存）。

注意：
- push2ex 在盘前/盘中对"昨日"的请求可能回退到最近可用帧，内容即昨日收盘池，可直接采用；
  但"今日"的行在 09:25 集合竞价前不采集，避免把昨日收盘数据误记为今日。
"""

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR))), "data")
SENTIMENT_FILE = os.path.join(DATA_DIR, "_sentiment.json")
INDEX_CACHE_FILE = os.path.join(DATA_DIR, "_index_daily_cache.json")

UT = "7eea3edcaed734bea9cbfc24409ed989"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

PUSH2EX = "https://push2ex.eastmoney.com"
DATACENTER = "https://datacenter-web.eastmoney.com"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _today():
    return datetime.now().strftime("%Y-%m-%d")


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


def _get_json(url, params=None, retries=2, timeout=15):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"GET {url.split('?')[0]} 失败: {last_err}")


def _empty_row(date: str) -> dict:
    return {"date": date, "zt": None, "zb": None, "dt": None, "max_streak": None,
            "prev_zt_perf": None, "prev_zt_n": None, "zt_fund": None,
            "lhb_net": None, "lhb_count": None}


# ─── 数据获取 ─────────────────────────────────────────

def fetch_pool(endpoint: str, date: str, sort: str = "fbt:asc"):
    """push2ex 涨停/炸板/跌停/昨日涨停 通用池接口。
    返回 (tc, pool, qdate)。无数据（非交易日/超服务窗口）返回 (None, [], None)。
    注意：qdate 可能不等于请求日（盘前回退到最近可用帧），调用方按需校验。"""
    payload = _get_json(f"{PUSH2EX}/{endpoint}", {
        "ut": UT, "dpt": "wz.ztzt", "Pageindex": 0,
        "pagesize": 10000, "sort": sort, "date": date.replace("-", ""),
    })
    data = payload.get("data")
    if data is None:
        return None, [], None
    pool = data.get("pool") or []
    return int(data.get("tc") or len(pool)), pool, data.get("qdate")


def fetch_lhb(date: str) -> dict:
    """龙虎榜日榜合计。剔除'三日/累计'类上榜原因，避免与单日榜口径重复。
    返回 {"lhb_net": 亿元, "lhb_count": 家数}；未发布/无榜返回 None 值。"""
    payload = _get_json(f"{DATACENTER}/api/data/v1/get", {
        "sortColumns": "TRADE_DATE,SECURITY_CODE",
        "sortTypes": "-1,1",
        "pageSize": 500,
        "pageNumber": 1,
        "reportName": "RPT_DAILYBILLBOARD_DETAILS",
        "columns": "SECURITY_CODE,TRADE_DATE,BILLBOARD_NET_AMT,EXPLAIN",
        "filter": f"(TRADE_DATE='{date}')",
    })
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
            continue
    if not rows:
        return {"lhb_net": None, "lhb_count": None}
    return {"lhb_net": round(net / 1e8, 2), "lhb_count": len(codes)}


def collect_date(date: str, prev_row: dict | None = None) -> dict | None:
    """采集单个交易日。返回 None 表示当日无可用数据（非交易日/盘前/超服务窗口）。

    - date < today：只补 lhb 字段（收盘池数据一旦落盘不再变动；龙虎榜约18:00发布）。
    - date == today：09:25 前不采；盘中实时覆盖（池是实时快照）。"""
    is_today = date == _today()
    if is_today and datetime.now().strftime("%H%M") < "0925":
        return None

    if prev_row and not is_today and prev_row.get("zt") is not None:
        # 历史行已固化，仅晚间补龙虎榜
        if prev_row.get("lhb_net") is None:
            try:
                lhb = fetch_lhb(date)
                if lhb.get("lhb_net") is not None:
                    prev_row.update(lhb)
            except Exception:
                pass
        return prev_row

    row = _empty_row(date)
    try:
        zt_tc, zt_pool, qdate = fetch_pool("getTopicZTPool", date)
    except Exception:
        zt_tc, zt_pool, qdate = None, [], None
    # 今日必须确认帧确实是今天的（盘前回退会带上昨日 qdate）
    if is_today and str(qdate or "") != date.replace("-", ""):
        return None
    if not zt_pool and not is_today:
        # 历史日期在 push2ex 服务窗口外 → 交给 tushare 回填，不记行
        return None

    row["zt"] = zt_tc if zt_tc is not None else len(zt_pool)
    if zt_pool:
        streaks = [it.get("lbc") or (it.get("zttj") or {}).get("days") or 1 for it in zt_pool]
        row["max_streak"] = max(streaks)
        fund = 0.0
        for it in zt_pool:
            try:
                fund += float(it.get("fund") or 0)
            except (TypeError, ValueError):
                pass
        row["zt_fund"] = round(fund / 1e8, 2)

    for key, ep in (("zb", "getTopicZBPool"), ("dt", "getTopicDTPool")):
        try:
            tc, _, _ = fetch_pool(ep, date)
            row[key] = 0 if tc is None else tc
            time.sleep(0.15)
        except Exception:
            row[key] = None

    try:
        _, yz_pool, _ = fetch_pool("getYesterdayZTPool", date, sort="zs:desc")
        if yz_pool:
            changes = [float(it.get("zdp")) for it in yz_pool if it.get("zdp") is not None]
            row["prev_zt_n"] = len(yz_pool)
            row["prev_zt_perf"] = round(sum(changes) / len(changes), 2) if changes else None
        else:
            row["prev_zt_n"] = 0  # 昨日零涨停=冰点，也是有效信号
            row["prev_zt_perf"] = None
    except Exception:
        pass
    time.sleep(0.15)

    try:
        row.update(fetch_lhb(date))
    except Exception:
        pass

    # 龙虎榜晚间发布：本次没取到但旧行有值，保留旧值
    if row["lhb_net"] is None and prev_row:
        row["lhb_net"] = prev_row.get("lhb_net")
        row["lhb_count"] = prev_row.get("lhb_count")
    return row


# ─── 交易日历 ─────────────────────────────────────────

def trading_dates(start: str = "20250601") -> list:
    """从指数K线缓存取交易日列表（升序）。缓存缺失时拉东财上证指数日线。"""
    cache = _safe_json_load(INDEX_CACHE_FILE, {})
    dates = []
    rows = cache.get("000001.SH") or []
    for r in rows:
        if isinstance(r, list) and r and isinstance(r[0], str) and r[0] >= start:
            dates.append(r[0])
    if dates:
        return dates
    try:
        payload = _get_json("https://push2his.eastmoney.com/api/qt/stock/kline/get", {
            "secid": "1.000001",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f53",
            "klt": 101, "fqt": 0,
            "beg": start.replace("-", ""), "end": "20500101", "lmt": 10000,
        })
        klines = (payload.get("data") or {}).get("klines") or []
        return [k.split(",")[0] for k in klines]
    except Exception:
        return []


# ─── 存储 ─────────────────────────────────────────────

def load_data() -> dict:
    data = _safe_json_load(SENTIMENT_FILE, {})
    if not isinstance(data, dict):
        return {}
    if not isinstance(data.get("history"), list):
        data["history"] = []
    return data


def save_data(data: dict):
    _atomic_json_dump(SENTIMENT_FILE, data)


# ─── 扫描任务 ─────────────────────────────────────────

def run_scan() -> dict:
    """增量扫描：补最近窗口内缺失的交易日，刷新今日（盘中），历史行仅补龙虎榜。"""
    data = load_data()
    history = {r["date"]: r for r in data.get("history", []) if isinstance(r, dict) and r.get("date")}
    last = max(history.keys()) if history else None

    scan_start = last or (datetime.now() - timedelta(days=20)).strftime("%Y-%m-%d")
    dates = trading_dates(start=scan_start)
    if last:
        dates = [d for d in dates if d >= last]
    today = _today()
    if today not in dates and datetime.now().weekday() < 5:
        dates.append(today)

    added, updated, skipped, failed = 0, 0, 0, []
    for i, d in enumerate(dates):
        try:
            row = collect_date(d, prev_row=history.get(d))
        except Exception as e:
            failed.append(f"{d}: {type(e).__name__}: {e}")
            continue
        if row is None:
            skipped += 1
            continue
        if d in history:
            updated += 1
        else:
            added += 1
        history[d] = row
        if i < len(dates) - 1:
            time.sleep(0.3)

    data["history"] = [history[d] for d in sorted(history.keys())]
    data["last_scan"] = _now()
    data["version"] = 1
    save_data(data)
    return {"ok": True, "added": added, "updated": updated, "skipped": skipped,
            "total": len(data["history"]), "errors": failed}


def run_backfill(start: str = "20250601") -> dict:
    """历史回填（tushare 路径，供 API 触发；批量建议直接跑 scripts/backfill_sentiment.py）。"""
    import subprocess
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR))),
                          "scripts", "backfill_sentiment.py")
    py = os.path.join(os.path.dirname(os.path.dirname(BASE_DIR)), "venv", "bin", "python")
    out = subprocess.run([py, script, start], capture_output=True, text=True, timeout=3600)
    return {"ok": out.returncode == 0, "stdout": out.stdout[-2000:], "stderr": out.stderr[-1000:]}


# ─── 读接口聚合 ───────────────────────────────────────

def series() -> list:
    data = load_data()
    return sorted(data.get("history", []), key=lambda r: r["date"])
