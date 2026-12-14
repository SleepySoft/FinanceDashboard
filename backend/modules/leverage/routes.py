"""杠杆资金 API: 两融 + 股票质押。"""
from fastapi import APIRouter, HTTPException

from . import core

router = APIRouter(prefix="/api/leverage", tags=["leverage"])


@router.get("/overview")
def get_overview():
    """杠杆资金总览: 两融日频全量 + 压力指标 + 质押周频 + 质押高危名单 + 政策事件。"""
    return core.load_overview()


@router.get("/margin")
def get_margin(since: str = "2023-01-01"):
    """两融日频序列(可指定起始日期)。"""
    rows = core.load_margin_rows(since=since)
    return {
        "rows": rows,
        "latest": rows[-1] if rows else None,
        "pressure": core.compute_pressure(rows),
        "lines": {"watch": core.GUARANTEE_WATCH, "danger": core.GUARANTEE_DANGER},
    }


@router.get("/pledge/stocks")
def get_pledge_stocks():
    """个股质押比例快照 + 高危统计。"""
    return core.pledge_risk_summary()


@router.post("/scan")
def scan_now():
    """手动触发采集(两融+质押)。数据文件会更新。"""
    result = core.run_scan()
    if not result.get("ok"):
        raise HTTPException(502, str(result))
    return result
