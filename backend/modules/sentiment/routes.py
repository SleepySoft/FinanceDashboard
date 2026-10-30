"""Sentiment (市场情绪温度计) API routes."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import core

router = APIRouter(prefix="/api/sentiment", tags=["sentiment"])


@router.get("")
def get_sentiment():
    """情绪指标日频序列 + 最新一日摘要。"""
    data = core.load_data()
    series = core.series()
    latest = series[-1] if series else None
    return {
        "series": series,
        "latest": latest,
        "last_scan": data.get("last_scan"),
        "version": data.get("version", 1),
    }


@router.post("/scan")
def scan_now():
    """手动触发一次增量采集。写操作需登录。"""
    result = core.run_scan()
    if not result.get("ok"):
        raise HTTPException(502, "情绪采集失败")
    return result


class BackfillBody(BaseModel):
    start: str = "20250601"


@router.post("/backfill")
def backfill(body: BackfillBody):
    """历史回填（耗时较长，约 N 次外部请求）。写操作需登录。"""
    start = (body.start or "20250601").replace("-", "")
    if len(start) != 8 or not start.isdigit():
        raise HTTPException(400, "start 格式应为 YYYYMMDD 或 YYYY-MM-DD")
    result = core.run_backfill(start=start)
    if not result.get("ok"):
        raise HTTPException(502, "回填失败")
    return result
