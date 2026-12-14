"""杠杆资金模块：两融(融资融券) + 股票质押 数据采集与计算。

数据源（全部公开，经 akshare 获取）:
- 两融账户统计(日频, 全市场): ak.stock_margin_account_info
    含融资余额/融券余额/融资买入额/负债投资者数/担保物总价值/平均维持担保比例
- 股票质押市场概况(周频): ak.stock_gpzy_profile_em
- 个股质押比例(周频): ak.stock_gpzy_pledge_ratio_em

本地数据文件(data/ 下, 均须过 schemas/ 校验):
- _margin_daily.json    两融日频序列
- _pledge_weekly.json   质押市场周频序列
- _pledge_stocks.json   个股质押比例(最新快照)
- _leverage_events.json 政策/规则事件标注(手工维护)
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[3] / "data"
MARGIN_FILE = DATA_DIR / "_margin_daily.json"
PLEDGE_WEEKLY_FILE = DATA_DIR / "_pledge_weekly.json"
PLEDGE_STOCKS_FILE = DATA_DIR / "_pledge_stocks.json"
EVENTS_FILE = DATA_DIR / "_leverage_events.json"

# 担保比例压力区分位(经验值, 参考 2024-2026 历史区间)
GUARANTEE_WATCH = 250.0   # 观察线: 低于此值说明杠杆账户整体垫厚程度开始变薄
GUARANTEE_DANGER = 240.0  # 危险线: 接近此值需警惕强平螺旋(尾部账户开始触碰平仓线)


def _safe_json_load(path: Path, default: dict) -> dict:
    try:
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return default


def _atomic_json_dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, default=_json_default)
    tmp.replace(path)


def _json_default(o):
    if isinstance(o, (datetime,)):
        return o.isoformat()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return str(o)


def _num(v):
    """转 float; NaN/inf/None -> None"""
    try:
        if v is None:
            return None
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 4)
    except (TypeError, ValueError):
        return None


# ─── 采集 ────────────────────────────────────────────────────

def collect_margin_daily() -> dict:
    """全量拉取两融账户统计并按日期合并(幂等)。约 3400 行, 一次 HTTP。"""
    import akshare as ak

    df = ak.stock_margin_account_info()
    existing = _safe_json_load(MARGIN_FILE, {"version": 1, "rows": []})
    by_date = {r["date"]: r for r in existing.get("rows", [])}

    for _, row in df.iterrows():
        d = str(row.get("日期", "")).strip()
        if not d:
            continue
        by_date[d] = {
            "date": d,
            "rz_ye": _num(row.get("融资余额")),          # 融资余额(亿元)
            "rq_ye": _num(row.get("融券余额")),          # 融券余额(亿元)
            "rz_mr": _num(row.get("融资买入额")),        # 融资买入额(亿元)
            "rq_mc": _num(row.get("融券卖出额")),        # 融券卖出额(亿元)
            "inv_total": _num(row.get("个人投资者数量")),  # 个人信用账户数(万)
            "inv_liab": _num(row.get("有融资融券负债的投资者数量")),  # 有负债投资者数
            "collateral_value": _num(row.get("担保物总价值")),        # 担保物总价值(亿元)
            "guarantee_ratio": _num(row.get("平均维持担保比例")),     # 平均维持担保比例(%)
        }

    rows = [by_date[d] for d in sorted(by_date)]
    payload = {
        "version": 1,
        "source": "沪深交易所融资融券账户统计(全市场口径), 经 akshare stock_margin_account_info 获取",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "rows": rows,
    }
    _atomic_json_dump(MARGIN_FILE, payload)
    return {"ok": True, "total": len(rows), "added_or_updated": len(df)}


def collect_pledge_weekly() -> dict:
    """股票质押市场概况, 周频全量替换。"""
    import akshare as ak

    df = ak.stock_gpzy_profile_em()
    rows = []
    for _, row in df.iterrows():
        rows.append({
            "date": str(row.get("交易日期", "")).strip(),
            "total_ratio": _num(row.get("A股质押总比例")),     # 质押总比例(%)
            "company_cnt": _num(row.get("质押公司数量")),
            "pledge_cnt": _num(row.get("质押笔数")),
            "total_shares": _num(row.get("质押总股数")),        # 万股
            "total_mv": _num(row.get("质押总市值")),            # 万元
            "hs300": _num(row.get("沪深300指数")),
        })
    rows.sort(key=lambda r: r["date"])
    payload = {
        "version": 1,
        "source": "东方财富-股票质押市场概况, 经 akshare stock_gpzy_profile_em 获取",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "rows": rows,
    }
    _atomic_json_dump(PLEDGE_WEEKLY_FILE, payload)
    return {"ok": True, "total": len(rows)}


def _latest_pledge_ratio_date() -> str | None:
    """从最近 20 个自然日里向前找有质押比例数据的日期(通常周五, 节假日顺延)。"""
    import akshare as ak

    today = datetime.now().date()
    for i in range(20):
        d = (today - timedelta(days=i)).strftime("%Y%m%d")
        try:
            df = ak.stock_gpzy_pledge_ratio_em(date=d)
            if df is not None and len(df) > 100:
                return d
        except Exception:
            continue
    return None


def collect_pledge_stocks() -> dict:
    """个股质押比例最新快照(全市场约 5000 行, 一次请求)。"""
    import akshare as ak

    d = _latest_pledge_ratio_date()
    if not d:
        return {"ok": False, "message": "近20日未找到质押比例数据"}
    df = ak.stock_gpzy_pledge_ratio_em(date=d)
    rows = []
    for _, row in df.iterrows():
        code = str(row.get("股票代码", "")).strip().zfill(6)
        if code in ("", "000000"):
            continue
        rows.append({
            "code": code,
            "name": str(row.get("股票简称", "")).strip(),
            "industry": str(row.get("所属行业", "")).strip(),
            "pledge_ratio": _num(row.get("质押比例")),      # 质押比例(%)
            "pledge_shares": _num(row.get("质押股数")),     # 万股
            "pledge_mv": _num(row.get("质押市值")),        # 万元
            "pledge_cnt": _num(row.get("质押笔数")),
            "unrestricted_shares": _num(row.get("无限售股质押数")),
            "restricted_shares": _num(row.get("限售股质押数")),
            "chg_1y": _num(row.get("近一年涨跌幅")),
        })
    # 接口按质押比例降序, 显式再排一次保证本地序稳定
    rows.sort(key=lambda r: -(r.get("pledge_ratio") or 0))
    payload = {
        "version": 1,
        "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
        "source": "东方财富-个股质押比例, 经 akshare stock_gpzy_pledge_ratio_em 获取",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "rows": rows,
    }
    _atomic_json_dump(PLEDGE_STOCKS_FILE, payload)
    return {"ok": True, "date": payload["date"], "total": len(rows)}


def run_scan() -> dict:
    """定时任务入口: 两融日频 + 质押概况 + 个股质押快照。质押类限周五/周六/周日跑。"""
    result = {"ok": True}
    try:
        result["margin"] = collect_margin_daily()
    except Exception as e:
        result["margin"] = {"ok": False, "message": str(e)[:200]}
        result["ok"] = False
    try:
        result["pledge_weekly"] = collect_pledge_weekly()
    except Exception as e:
        result["pledge_weekly"] = {"ok": False, "message": str(e)[:200]}
        result["ok"] = False

    # 个股质押明细 ~5000 行, 每周一次即可(周五数据周末发布)
    weekday = datetime.now().weekday()
    stocks = _safe_json_load(PLEDGE_STOCKS_FILE, {})
    stale = True
    if stocks.get("date"):
        try:
            age = (datetime.now().date() - datetime.strptime(stocks["date"], "%Y-%m-%d").date()).days
            stale = age >= 7
        except Exception:
            pass
    if weekday >= 4 or stale:  # 周五/六/日 或数据过期
        try:
            result["pledge_stocks"] = collect_pledge_stocks()
        except Exception as e:
            result["pledge_stocks"] = {"ok": False, "message": str(e)[:200]}
    return result


# ─── 读取与计算 ──────────────────────────────────────────────

def load_margin_rows(since: str | None = None) -> list[dict]:
    data = _safe_json_load(MARGIN_FILE, {"rows": []})
    rows = data.get("rows", [])
    if since:
        rows = [r for r in rows if r.get("date", "") >= since]
    return rows


def compute_pressure(rows: list[dict]) -> dict:
    """杠杆压力指标: 担保比例余量 + 融资余额动能。"""
    if not rows:
        return {}
    latest = rows[-1]
    ratio = latest.get("guarantee_ratio")
    margin_to_watch = round(ratio - GUARANTEE_WATCH, 2) if ratio is not None else None
    margin_to_danger = round(ratio - GUARANTEE_DANGER, 2) if ratio is not None else None

    # 融资余额近20日变化
    rz_chg_20d = None
    if len(rows) >= 21 and rows[-21].get("rz_ye"):
        rz_chg_20d = round((latest["rz_ye"] / rows[-21]["rz_ye"] - 1) * 100, 2)

    # 担保比例历史分位(全历史)
    ratios = [r["guarantee_ratio"] for r in rows if r.get("guarantee_ratio")]
    pctile = None
    if ratios and ratio is not None:
        pctile = round(sum(1 for x in ratios if x <= ratio) / len(ratios) * 100, 1)

    level = "normal"
    if ratio is not None:
        if ratio < GUARANTEE_DANGER:
            level = "danger"
        elif ratio < GUARANTEE_WATCH:
            level = "watch"

    return {
        "date": latest.get("date"),
        "guarantee_ratio": ratio,
        "guarantee_watch_line": GUARANTEE_WATCH,
        "guarantee_danger_line": GUARANTEE_DANGER,
        "margin_to_watch": margin_to_watch,
        "margin_to_danger": margin_to_danger,
        "guarantee_pctile_full_history": pctile,
        "rz_ye": latest.get("rz_ye"),
        "rz_chg_20d_pct": rz_chg_20d,
        "collateral_value": latest.get("collateral_value"),
        "inv_liab": latest.get("inv_liab"),
        "level": level,
    }


def load_pledge_stocks() -> dict:
    return _safe_json_load(PLEDGE_STOCKS_FILE, {"rows": []})


def pledge_risk_summary() -> dict:
    stocks = load_pledge_stocks().get("rows", [])
    high = [s for s in stocks if (s.get("pledge_ratio") or 0) >= 50]
    severe = [s for s in stocks if (s.get("pledge_ratio") or 0) >= 70]
    high.sort(key=lambda s: -(s.get("pledge_ratio") or 0))
    return {
        "date": _safe_json_load(PLEDGE_STOCKS_FILE, {}).get("date"),
        "total_stocks": len(stocks),
        "over_50_cnt": len(high),
        "over_70_cnt": len(severe),
        "top_risk": high[:50],
    }


def load_overview() -> dict:
    margin_rows = load_margin_rows()
    weekly = _safe_json_load(PLEDGE_WEEKLY_FILE, {"rows": []}).get("rows", [])
    events = _safe_json_load(EVENTS_FILE, {"events": []}).get("events", [])
    return {
        "margin": {
            "latest": margin_rows[-1] if margin_rows else None,
            "pressure": compute_pressure(margin_rows),
            "rows": margin_rows,
            "updated_at": _safe_json_load(MARGIN_FILE, {}).get("updated_at"),
        },
        "pledge_weekly": {
            "rows": weekly,
            "latest": weekly[-1] if weekly else None,
            "updated_at": _safe_json_load(PLEDGE_WEEKLY_FILE, {}).get("updated_at"),
        },
        "pledge_stocks": pledge_risk_summary(),
        "events": sorted(events, key=lambda e: e.get("date", ""), reverse=True),
        "guarantee_lines": {"watch": GUARANTEE_WATCH, "danger": GUARANTEE_DANGER},
    }
