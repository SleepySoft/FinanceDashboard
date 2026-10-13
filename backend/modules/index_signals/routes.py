"""Index Signals API routes."""
from fastapi import APIRouter, HTTPException

from . import core

router = APIRouter(prefix="/api/index-signals", tags=["index-signals"])


@router.get("")
def get_signals():
    """信号看板全量数据：指数状态 + 评估表 + 大跌事件复盘 + 近90天信号。"""
    data = core.load_signals_data()
    stats = core.compute_stats(data)
    signals = data.get("signals", [])
    recent = [s for s in signals if (s.get("date") or "") >= _cutoff(120)]
    active = [s for s in signals if not (s.get("outcome") or {}).get("settled")]
    return {
        "indices": data.get("indices", {}),
        "signals": sorted(recent, key=lambda s: s["date"], reverse=True),
        "active": sorted(active, key=lambda s: s["date"], reverse=True),
        "stats": stats,
        "verdicts": data.get("verdicts", []),
        "events": data.get("events", []),
        "total": len(signals),
        "last_scan": data.get("last_scan"),
        "version": data.get("version", 1),
    }


@router.post("/scan")
def scan_now():
    """手动触发一次完整扫描（拉数据/结算/检测）。写操作需登录。"""
    result = core.run_scan()
    if not result.get("ok"):
        raise HTTPException(502, result.get("message", "扫描失败"))
    return result


def _cutoff(days: int) -> str:
    from datetime import datetime, timedelta
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
