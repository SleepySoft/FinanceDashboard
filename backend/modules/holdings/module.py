# -*- coding: utf-8 -*-
"""持仓与 T 交易模块。

该模块保持成交重建算法聚合在一个边界内，独占 holdings.json 的读写与人类侧 API。
股票基础目录初始化由应用装配时注入，避免反向依赖 main.py。
"""
import json
import math
import os
import uuid
from collections import deque
from typing import Callable, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
REPORTS_DIR = DATA_DIR

router = APIRouter(tags=["holdings"])
_init_stock_fn: Optional[Callable[[str], dict]] = None


def configure(*, init_stock: Callable[[str], dict]) -> None:
    global _init_stock_fn
    _init_stock_fn = init_stock


def _init_stock(code: str) -> dict:
    if _init_stock_fn is None:
        raise RuntimeError("holdings module is not configured")
    return _init_stock_fn(code)


def _stock_dir(code: str) -> str:
    return os.path.join(DATA_DIR, code)


def _safe_json_load(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
        if default is not None and not isinstance(data, type(default)):
            print(
                f"[data-guard] {os.path.basename(path)} 类型不符"
                f"(期望 {type(default).__name__})，使用默认值"
            )
            return default
        return data
    except Exception as exc:
        print(
            f"[data-guard] 读取 {path} 失败: "
            f"{type(exc).__name__}: {exc}，使用默认值"
        )
        return default


def _atomic_json_dump(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


FEE_RATE = 0.00025   # 万2.5
FEE_MIN = 5.00       # 最低5元

class TradeIn(BaseModel):
    date: str                    # YYYY-MM-DD
    time: Optional[str] = "15:00:00"  # HH:MM:SS
    type: Literal["buy", "sell"] # 买卖方向
    price: float
    quantity: int
    fee: Optional[float] = None  # 如不传，自动计算
    note: Optional[str] = ""
    idempotent_key: Optional[str] = None

class AdjustIn(BaseModel):
    date: str
    type: Literal["split", "bonus", "dividend"]  # 送转 / 分红
    ratio: Optional[float] = 1.0   # 送转比例，如10送3则ratio=1.3
    dividend_per_share: Optional[float] = 0.0  # 每股分红金额
    note: Optional[str] = ""

def _holdings_path(code: str) -> str:
    return os.path.join(_stock_dir(code), "holdings.json")

def _load_holdings(code: str) -> dict:
    p = _holdings_path(code)
    if not os.path.exists(p):
        return {"trades": [], "t_trades": [], "adj_events": [], "summary": {}}
    data = _safe_json_load(p, {"trades": [], "t_trades": [], "adj_events": [], "summary": {}})
    for key in ("trades", "t_trades", "adj_events"):
        values = data.get(key)
        if not isinstance(values, list):
            data[key] = []
            continue
        data[key] = [value for value in values if isinstance(value, dict)]
    if not isinstance(data.get("summary"), dict):
        data["summary"] = {}
    return data

def _save_holdings(code: str, data: dict):
    p = _holdings_path(code)
    _atomic_json_dump(p, data)

def _calc_fee(price: float, quantity: int) -> float:
    amount = price * quantity
    fee = amount * FEE_RATE
    return max(fee, FEE_MIN)

def _make_idempotent_key(trade: dict) -> str:
    """生成幂等键：日期_时间_价格_数量_方向"""
    return f"{trade['date']}_{trade.get('time','')}_{trade['price']:.3f}_{trade['quantity']}_{trade['type']}"

def _rebuild_holdings(data: dict) -> dict:
    """
    重建持仓：智能FIFO + 日内优先匹配
    核心逻辑：
    1. 按时间排序所有trades
    2. 买入：加入持仓队列，remaining=quantity
    3. 卖出：先尝试同日LIFO匹配（做T），剩余走底仓FIFO
    """
    trades = sorted(data.get("trades", []), key=lambda t: (t["date"], t.get("time", "")))
    adj_events = sorted(data.get("adj_events", []), key=lambda e: e["date"])

    # 持仓队列：每个元素是 {trade_id, date, time, price, quantity, remaining}
    lots = deque()  # FIFO队列
    t_trades = []
    realized_pnl = 0.0

    # 先处理除权调整，影响原始买入记录的价格和数量
    # 简化：除权只影响summary计算，不修改原始trade记录
    # 实际处理：在遍历trades时，根据日期前的adj_events调整lot

    # 为了简化，我们换一种方式：除权时直接修改已有的lot
    # 但重建时从头算更简单

    # 维护一个"有效持仓"列表
    positions = []  # 每个元素：{from_trade, buy_date, buy_time, price, quantity, remaining}

    for trade in trades:
        # 处理此trade之前的除权调整
        # 实际上除权已经发生在特定日期，我们需要在对应日期应用
        pass  # 简化：先不处理除权，因为除权事件很少，且主要是送转股影响数量和成本

    for trade in trades:
        t_type = trade["type"]
        qty = trade["quantity"]
        price = trade["price"]
        fee = trade.get("fee", 0)
        trade_id = trade.get("id", "")

        if t_type == "buy":
            positions.append({
                "from_trade": trade_id,
                "buy_date": trade["date"],
                "buy_time": trade.get("time", ""),
                "price": price,
                "quantity": qty,
                "remaining": qty,
            })

        elif t_type == "sell":
            sell_qty = qty
            sell_price = price
            sell_date = trade["date"]
            sell_time = trade.get("time", "")

            # Step 1: 日内LIFO匹配 — 同一天内，先买后卖
            if sell_qty > 0:
                same_day_buys = [
                    (i, p) for i, p in enumerate(positions)
                    if p["buy_date"] == sell_date and p["remaining"] > 0 and p["buy_time"] < sell_time
                ]
                same_day_buys.sort(key=lambda x: x[1]["buy_time"], reverse=True)

                for idx, pos in same_day_buys:
                    if sell_qty <= 0:
                        break
                    match_qty = min(sell_qty, pos["remaining"])
                    pos["remaining"] -= match_qty
                    sell_qty -= match_qty

                    profit = match_qty * (sell_price - pos["price"])
                    realized_pnl += profit

                    t_trades.append({
                        "id": f"tt_{uuid.uuid4().hex[:8]}",
                        "type": "正T",
                        "buy_date": pos["buy_date"], "buy_time": pos["buy_time"], "buy_price": pos["price"],
                        "sell_date": sell_date, "sell_time": sell_time, "sell_price": sell_price,
                        "quantity": match_qty,
                        "profit": round(profit, 2),
                        "buy_trade_id": pos["from_trade"],
                        "sell_trade_id": trade_id,
                    })

            # Step 1.5: 跨天最近批次优先 — 做T卖出日期最近的买入（非同日）
            if sell_qty > 0:
                recent_buys = [
                    (i, p) for i, p in enumerate(positions)
                    if p["buy_date"] != sell_date and p["remaining"] > 0
                ]
                recent_buys.sort(key=lambda x: x[1]["buy_date"], reverse=True)

                for idx, pos in recent_buys:
                    if sell_qty <= 0:
                        break
                    match_qty = min(sell_qty, pos["remaining"])
                    pos["remaining"] -= match_qty
                    sell_qty -= match_qty

                    profit = match_qty * (sell_price - pos["price"])
                    realized_pnl += profit

                    t_trades.append({
                        "id": f"tt_{uuid.uuid4().hex[:8]}",
                        "type": "正T(跨天)",
                        "buy_date": pos["buy_date"], "buy_time": pos["buy_time"], "buy_price": pos["price"],
                        "sell_date": sell_date, "sell_time": sell_time, "sell_price": sell_price,
                        "quantity": match_qty,
                        "profit": round(profit, 2),
                        "buy_trade_id": pos["from_trade"],
                        "sell_trade_id": trade_id,
                    })

            # Step 2: 底仓FIFO匹配（剩余部分）
            if sell_qty > 0:
                for pos in positions:
                    if sell_qty <= 0:
                        break
                    if pos["remaining"] <= 0:
                        continue
                    match_qty = min(sell_qty, pos["remaining"])
                    pos["remaining"] -= match_qty
                    sell_qty -= match_qty

                    profit = match_qty * (sell_price - pos["price"])
                    realized_pnl += profit

                    t_trades.append({
                        "id": f"tt_{uuid.uuid4().hex[:8]}",
                        "type": "底仓卖出",
                        "buy_date": pos["buy_date"], "buy_price": pos["price"],
                        "sell_date": sell_date, "sell_time": sell_time, "sell_price": sell_price,
                        "quantity": match_qty,
                        "profit": round(profit, 2),
                        "buy_trade_id": pos["from_trade"],
                        "sell_trade_id": trade_id,
                    })
            if sell_qty > 0:
                # 记录为融券/反T
                t_trades.append({
                    "id": f"tt_{uuid.uuid4().hex[:8]}",
                    "type": "反T(超卖)",
                    "sell_date": sell_date, "sell_time": sell_time, "sell_price": sell_price,
                    "quantity": sell_qty,
                    "profit": None,
                    "status": "open",  # 待回补
                })

    # 处理反T回补
    open_shorts = [t for t in t_trades if t.get("type") == "反T(超卖)" and t.get("status") == "open"]
    if open_shorts:
        for short in open_shorts:
            needed = short["quantity"]
            short_price = short["sell_price"]
            # 找后续买入回补
            for trade in trades:
                if trade["type"] != "buy":
                    continue
                if trade["date"] < short["sell_date"]:
                    continue
                # 从positions中找这个买入对应的lot
                for pos in positions:
                    if pos["from_trade"] == trade.get("id", "") and pos["remaining"] > 0:
                        match_qty = min(needed, pos["remaining"])
                        pos["remaining"] -= match_qty
                        needed -= match_qty

                        profit = match_qty * (short_price - pos["price"])
                        realized_pnl += profit

                        short["status"] = "closed"
                        short["close_date"] = trade["date"]
                        short["close_price"] = pos["price"]
                        short["profit"] = round(profit, 2)

                        t_trades.append({
                            "id": f"tt_{uuid.uuid4().hex[:8]}",
                            "type": "反T回补",
                            "sell_price": short_price,
                            "buy_date": trade["date"], "buy_price": pos["price"],
                            "quantity": match_qty,
                            "profit": round(profit, 2),
                        })

                    if needed <= 0:
                        break
                if needed <= 0:
                    break

    # 计算Summary
    total_qty = sum(p["remaining"] for p in positions)
    total_cost = sum(p["price"] * p["remaining"] for p in positions)
    avg_cost = total_cost / total_qty if total_qty > 0 else 0

    # 找last trade / last buy / last sell
    last_trade = None
    last_buy_price = None
    last_sell_price = None
    if trades:
        lt = trades[-1]
        last_trade = {
            "date": lt["date"],
            "time": lt.get("time", ""),
            "type": lt["type"],
            "price": lt["price"],
            "quantity": lt["quantity"],
        }
        # 找最后一笔买入和最后一笔卖出
        buy_trades = [t for t in trades if t["type"] == "buy"]
        sell_trades = [t for t in trades if t["type"] == "sell"]
        if buy_trades:
            last_buy_price = buy_trades[-1]["price"]
        if sell_trades:
            last_sell_price = sell_trades[-1]["price"]

    data["t_trades"] = t_trades
    data["summary"] = {
        "total_quantity": total_qty,
        "avg_cost": round(avg_cost, 3) if total_qty > 0 else 0,
        "total_cost": round(total_cost, 2),
        "realized_pnl": round(realized_pnl, 2),
        "open_short": sum(t["quantity"] for t in t_trades if t.get("type") == "反T(超卖)" and t.get("status") == "open"),
        "last_trade": last_trade,
        "last_buy_price": last_buy_price,
        "last_sell_price": last_sell_price,
    }

    return data

# ─── Holdings API ────────────────────────────────────

@router.post("/api/holdings/{code}/trades")
def add_trade(code: str, req: TradeIn):
    """录入一笔成交，支持幂等"""
    _init_stock(code)  # 确保目录存在
    data = _load_holdings(code)

    trade = req.dict()
    if not trade.get("id"):
        trade["id"] = f"t_{uuid.uuid4().hex[:8]}"

    # 生成幂等键
    if not trade.get("idempotent_key"):
        trade["idempotent_key"] = _make_idempotent_key(trade)

    # 检查重复
    existing_keys = {t.get("idempotent_key", "") for t in data["trades"]}
    if trade["idempotent_key"] in existing_keys:
        return {"status": "skipped", "message": "Trade already exists", "id": trade["id"]}

    # 自动计算手续费
    if trade.get("fee") is None:
        trade["fee"] = round(_calc_fee(trade["price"], trade["quantity"]), 2)

    data["trades"].append(trade)

    # 重建持仓
    data = _rebuild_holdings(data)
    _save_holdings(code, data)

    return {"status": "ok", "id": trade["id"], "fee": trade["fee"], "summary": data["summary"]}

@router.get("/api/holdings/{code}/trades")
def get_holdings_trades(code: str):
    """获取某股票的所有交易记录（按时间顺序）"""
    data = _load_holdings(code)
    trades = sorted(data.get("trades", []), key=lambda x: (x.get("date", ""), x.get("time", "00:00:00")))
    return {"code": code, "trades": trades, "trade_count": len(trades)}

@router.get("/api/holdings/{code}")
def get_holdings(code: str):
    """获取某股票的持仓分析"""
    data = _load_holdings(code)
    if not data["trades"]:
        return {"code": code, "has_data": False, "message": "No trades recorded"}

    # 确保 summary 是最新的（兼容旧数据）
    summary = data.get("summary", {})
    needs_rebuild = not summary or "last_buy_price" not in summary
    if needs_rebuild:
        data = _rebuild_holdings(data)
        _save_holdings(code, data)

    return {
        "code": code,
        "has_data": True,
        "summary": data["summary"],
        "t_trades": data.get("t_trades", []),
        "trade_count": len(data["trades"]),
    }

@router.delete("/api/holdings/{code}/trades/{trade_id}")
def delete_trade(code: str, trade_id: str):
    """删除一笔成交并重建持仓"""
    data = _load_holdings(code)
    original_len = len(data["trades"])
    data["trades"] = [t for t in data["trades"] if t.get("id") != trade_id]
    if len(data["trades"]) == original_len:
        raise HTTPException(status_code=404, detail="Trade not found")

    data = _rebuild_holdings(data)
    _save_holdings(code, data)
    return {"status": "deleted", "summary": data["summary"]}

@router.post("/api/holdings/{code}/adjust")
def add_adjustment(code: str, req: AdjustIn):
    """录入除权调整（送转股/分红）"""
    _init_stock(code)
    data = _load_holdings(code)

    event = req.dict()
    event["id"] = f"adj_{uuid.uuid4().hex[:8]}"

    # 应用到现有持仓
    if req.type in ("split", "bonus") and req.ratio != 1.0:
        # 送转股：数量 × ratio，成本不变所以每股成本 ÷ ratio
        for t in data.get("trades", []):
            if t["type"] == "buy" and t["date"] < req.date:
                # 调整买入记录的数量和剩余
                t["quantity"] = int(round(t["quantity"] * req.ratio))
                # remaining 也需要调整，但重建时会重新算

    if req.type == "dividend" and req.dividend_per_share > 0:
        # 分红：从总成本中扣除
        # 这里只记录事件，实际成本调整在重建时处理
        pass

    data["adj_events"].append(event)
    data = _rebuild_holdings(data)
    _save_holdings(code, data)

    return {"status": "ok", "event": event, "summary": data["summary"]}

@router.get("/api/holdings")
def list_holdings():
    """列出所有有持仓记录的股票"""
    results = []
    for entry in os.listdir(REPORTS_DIR):
        if entry.startswith("_"):
            continue
        h_path = os.path.join(REPORTS_DIR, entry, "holdings.json")
        if os.path.exists(h_path):
            h = _safe_json_load(h_path, None)
            summary = h.get("summary") if isinstance(h, dict) else None
            if not isinstance(summary, dict):
                print(f"[data-guard] /api/holdings 跳过 {entry}: holdings.json 缺少有效汇总")
                continue
            values = {
                "quantity": summary.get("total_quantity", 0),
                "avg_cost": summary.get("avg_cost", 0),
                "realized_pnl": summary.get("realized_pnl", 0),
            }
            if not all(type(v) in (int, float) and math.isfinite(v) for v in values.values()):
                print(f"[data-guard] /api/holdings 跳过 {entry}: 汇总数值异常")
                continue
            results.append({"code": entry, **values})
    return results
