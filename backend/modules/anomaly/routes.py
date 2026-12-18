"""异动检测子系统 API 路由"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from dataclasses import asdict
import re
import os

from .core import (
    load_anomalies,
    aggregate_weekly,
    REPORTS_DIR,
)

from . import observation
from .market import ScanError

router = APIRouter(prefix="/api/anomalies", tags=["anomaly"])


_init_stock = None


def configure(*, init_stock):
    global _init_stock
    _init_stock = init_stock


class AnomalyScanReq(BaseModel):
    date: Optional[str] = None
    sample_size: Optional[int] = None
    background: bool = False


@router.get("/dates")
@router.get("")
def list_anomaly_dates():
    current = observation.dates()
    legacy = sorted(load_anomalies()["daily"], reverse=True)
    dates = sorted(set(current + legacy), reverse=True)
    return {"dates": dates, "count": len(dates), "current": current, "legacy": legacy}


@router.get("/scan/status")
def scan_status():
    return dict(observation.STATUS)


@router.get("/weekly/{date}")
def get_weekly_anomalies(date: str):
    """旧评分档案的周汇总。"""
    return aggregate_weekly(date)


@router.post("/scan")
def trigger_anomaly_scan(req: AnomalyScanReq = AnomalyScanReq()):
    if req.sample_size is not None:
        raise HTTPException(422, "行业比较需要全市场数据")
    try:
        return observation.run(req.date, background=req.background)
    except ScanError as exc:
        raise HTTPException(409 if observation.STATUS["running"] else 503, str(exc)) from None


@router.post("/{code}/add-to-dashboard")
def add_anomaly_to_dashboard(code: str, date: str = "latest", legacy: bool = False):
    """从已核对的扫描快照加入看板，无需再次请求数据源。"""
    code = code.upper().strip()
    if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code):
        raise HTTPException(422, "无效股票代码")
    if os.path.exists(os.path.join(REPORTS_DIR, code, "meta.json")):
        return {"status": "exists", "code": code}
    snapshot = get_anomalies_by_date(date, legacy)
    candidates = snapshot["stocks"] + snapshot.get("trend", {}).get("rows", [])
    stock = next((s for s in candidates if s.get("code") == code), None)
    if not stock:
        raise HTTPException(404, "扫描记录中没有该股票")
    name, sector = stock.get("name") or code, stock.get("sector") or ""
    _init_stock(code, name, sector)
    return {"status": "ok", "code": code, "name": name, "sector": sector}


# ═══════════════════════════════════════════════════════
#  Plugin Management (插件管理)
# ═══════════════════════════════════════════════════════

@router.get("/plugins")
def list_plugins():
    """列出所有可用的异动检测插件"""
    from .plugins import DEFAULT_STOCK_PLUGINS, DEFAULT_SECTOR_PLUGINS

    def describe(cls):
        inst = cls()
        return {
            "name": inst.name,
            "description": inst.description,
            "version": getattr(inst, "version", "1.0"),
            "class": cls.__name__,
        }

    return {
        "stock_plugins": [describe(c) for c in DEFAULT_STOCK_PLUGINS],
        "sector_plugins": [describe(c) for c in DEFAULT_SECTOR_PLUGINS],
    }


@router.post("/scan/with-plugins")
def trigger_scan_with_plugins(req: dict):
    """
    使用指定插件组合执行扫描

    Request:
    {
        "date": "2024-01-15",
        "codes": ["000001.SZ"],
        "plugins": ["amplitude", "volume", "breakout"],
        "plugin_config": {
            "amplitude": {"threshold": 4.0},
            "volume": {"threshold": 1.5}
        }
    }
    """
    from .registry import PluginRegistry
    from .orchestrator import AnomalyOrchestrator
    from .plugins import (
        AmplitudeDetector, ChangeDetector, VolumeDetector,
        BreakoutDetector, MomentumDetector, SectorMomentumDetector,
    )

    date = req.get("date")
    codes = req.get("codes")
    plugin_names = req.get("plugins", [])
    plugin_config = req.get("plugin_config", {})

    # 插件名称到类的映射
    PLUGIN_MAP = {
        "amplitude": AmplitudeDetector,
        "change": ChangeDetector,
        "volume": VolumeDetector,
        "breakout": BreakoutDetector,
        "momentum": MomentumDetector,
        "sector_momentum": SectorMomentumDetector,
    }

    registry = PluginRegistry()
    # 注册指定的个股插件
    for name in plugin_names:
        if name in PLUGIN_MAP:
            registry.register(PLUGIN_MAP[name], config=plugin_config.get(name, {}))
    # 如果指定了板块插件或没指定任何插件，注册默认板块插件
    if "sector_momentum" in plugin_names or not any(p in PLUGIN_MAP for p in plugin_names if PLUGIN_MAP[p] == SectorMomentumDetector):
        registry.register(SectorMomentumDetector)

    if not registry.stock_plugins:
        return {"error": "No valid plugins specified"}

    orch = AnomalyOrchestrator(registry=registry)
    result = orch.scan(trade_date=date, codes=codes)

    return {
        "plugins_used": [p.name for p in registry.stock_plugins],
        "stock_anomalies": [asdict(s) for s in result.stock_anomalies],
        "sector_anomalies": [asdict(s) for s in result.sector_anomalies],
        "stock_count": len(result.stock_anomalies),
        "sector_count": len(result.sector_anomalies),
    }

@router.get("/{date}")
def get_anomalies_by_date(date: str, legacy: bool = False):
    """最新结果包含零事件日。同一天的旧评分可通过 legacy=true 读取。"""
    if date == "latest":
        available = list_anomaly_dates()
        days = available["legacy"] if legacy else (available["current"] or available["legacy"])
        if not days:
            return {"date": None, "stocks": [], "sectors": []}
        date = days[0]
    if not legacy and date in observation.dates():
        result = observation.read(date)
        if result is None:
            raise HTTPException(503, "当日异动文件损坏，请重新扫描")
        return result
    old = load_anomalies()["daily"].get(date)
    if not isinstance(old, dict):
        raise HTTPException(404, "该日没有扫描记录")
    stocks = old.get("stocks")
    if not isinstance(stocks, list) or not isinstance(old.get("sectors", []), list):
        raise HTTPException(503, "旧版异动记录损坏")
    return {"stocks": [s for s in stocks if isinstance(s, dict) and s.get("code")
                       and isinstance(s.get("signals", []), list)],
            "sectors": [s for s in old.get("sectors") or [] if isinstance(s, dict)],
            "date": date, "version": 1}
