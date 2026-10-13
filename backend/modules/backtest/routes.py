"""回测系统 API 路由"""
from fastapi import APIRouter, HTTPException
import json
import os
from datetime import datetime, timezone

from .models import CreateStrategyReq, BacktestRunReq, BacktestFrameReq
from .registry import get_registry
from .factors import BUILTIN_FACTORS
from . import records, service

router = APIRouter(prefix="/api/backtest", tags=["backtest"])

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
STRATEGIES_FILE = os.path.join(DATA_DIR, "_strategies.json")


def _safe_json_load(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, type(default)):
            raise TypeError(f"expected {type(default).__name__}")
        return data
    except Exception as exc:
        print(f"[data-guard] 读取 {path} 失败: {type(exc).__name__}: {exc}")
        return default


def _atomic_json_dump(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

# ─── 因子系统 ──────────────────────────────────────

@router.get("/factors")
def list_factors():
    """列出所有可用因子"""
    return {
        "factors": [{
            'id': f.id,
            'name': f.name,
            'category': f.category,
            'params': f.params,
            'description': f.description,
        } for f in BUILTIN_FACTORS]
    }


@router.post("/factors/compute")
def compute_factor(req: dict):
    return service.compute_factor(req)


@router.post("/factor-run")
def run_factor_backtest(req: dict):
    return service.run_factor_backtest(req)


# ─── 策略管理 ────────────────────────────────────────

@router.get("/strategies")
def list_strategies():
    """列出所有策略（内置 + 自定义）"""
    registry = get_registry()
    return {"strategies": registry.list_all()}


@router.post("/strategies")
def create_strategy(req: CreateStrategyReq):
    """创建自定义策略"""
    registry = get_registry()
    strategy_id = req.name.lower().replace(' ', '_').replace('-', '_')

    # 检查是否已存在
    if registry.get(strategy_id):
        raise HTTPException(409, f"Strategy '{strategy_id}' already exists")

    # 保存策略源码
    registry.save_custom(strategy_id, req.source)

    # 保存元数据
    strategies = _safe_json_load(STRATEGIES_FILE, {})

    strategies[strategy_id] = {
        'id': strategy_id,
        'name': req.name,
        'description': req.description,
        'notes': req.notes,
        'type': 'custom',
        'params': [p.dict() for p in req.params],
        'tags': req.tags,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }

    _atomic_json_dump(STRATEGIES_FILE, strategies)

    return {"id": strategy_id, "status": "created"}


@router.get("/strategies/{strategy_id}")
def get_strategy(strategy_id: str):
    """获取策略详情"""
    registry = get_registry()
    cls = registry.get(strategy_id)
    if not cls:
        raise HTTPException(404, "Strategy not found")

    instance = cls()
    info = instance.to_dict()
    info['id'] = strategy_id
    info['type'] = 'builtin' if registry._is_builtin(strategy_id) else 'custom'

    # 读取笔记
    strategies = _safe_json_load(STRATEGIES_FILE, {})
    metadata = strategies.get(strategy_id)
    if isinstance(metadata, dict):
        info['notes'] = metadata.get('notes', '')

    return info


@router.put("/strategies/{strategy_id}")
def update_strategy(strategy_id: str, req: CreateStrategyReq):
    """更新自定义策略"""
    registry = get_registry()
    if registry._is_builtin(strategy_id):
        raise HTTPException(403, "Cannot modify built-in strategy")

    registry.save_custom(strategy_id, req.source)

    strategies = _safe_json_load(STRATEGIES_FILE, {})

    strategies[strategy_id] = {
        'id': strategy_id,
        'name': req.name,
        'description': req.description,
        'notes': req.notes,
        'type': 'custom',
        'params': [p.dict() for p in req.params],
        'tags': req.tags,
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }

    _atomic_json_dump(STRATEGIES_FILE, strategies)

    return {"id": strategy_id, "status": "updated"}


@router.delete("/strategies/{strategy_id}")
def delete_strategy(strategy_id: str):
    """删除自定义策略"""
    registry = get_registry()
    if registry._is_builtin(strategy_id):
        raise HTTPException(403, "Cannot delete built-in strategy")

    registry.delete_custom(strategy_id)

    if os.path.exists(STRATEGIES_FILE):
        strategies = _safe_json_load(STRATEGIES_FILE, {})
        strategies.pop(strategy_id, None)
        _atomic_json_dump(STRATEGIES_FILE, strategies)

    return {"status": "deleted"}


@router.get("/strategies/{strategy_id}/source")
def get_strategy_source(strategy_id: str):
    """获取策略源码"""
    registry = get_registry()
    cls = registry.get(strategy_id)
    if not cls:
        raise HTTPException(404, "Strategy not found")

    try:
        source = cls().get_source_code()
    except Exception:
        source = ""

    return {"id": strategy_id, "source": source}


# ─── 回测执行 ────────────────────────────────────────

@router.post("/run")
def run_backtest(req: BacktestRunReq):
    return service.run_backtest(req)


@router.post("/run/frame")
def run_frame_backtest(req: BacktestFrameReq):
    return service.run_frame_backtest(req)


# ─── 回测记录 ────────────────────────────────────────

@router.get("/records")
def list_records(limit: int = 50):
    return records.list_records(limit)


@router.get("/records/{record_id}")
def get_record(record_id: str):
    return records.get_record(record_id)


@router.delete("/records/{record_id}")
def delete_record(record_id: str):
    return records.delete_record(record_id)
