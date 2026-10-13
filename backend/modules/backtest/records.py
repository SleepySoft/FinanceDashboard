"""回测记录持久化。

本模块独占 data/_backtest_records.json 的读取与写入。
"""
import json
import os

from fastapi import HTTPException


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
RECORDS_FILE = os.path.join(DATA_DIR, "_backtest_records.json")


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


def list_records(limit: int = 50) -> dict:
    records = [record for record in _safe_json_load(RECORDS_FILE, []) if isinstance(record, dict)]
    records = sorted(records, key=lambda item: item.get("created_at", ""), reverse=True)
    return {"records": records[:limit], "count": len(records)}


def get_record(record_id: str) -> dict:
    records = [record for record in _safe_json_load(RECORDS_FILE, []) if isinstance(record, dict)]
    for record in records:
        if record.get("id") == record_id:
            return record
    raise HTTPException(404, "Record not found")


def delete_record(record_id: str) -> dict:
    if not os.path.exists(RECORDS_FILE):
        return {"status": "ok"}
    records = [record for record in _safe_json_load(RECORDS_FILE, []) if isinstance(record, dict)]
    records = [record for record in records if record.get("id") != record_id]
    _atomic_json_dump(RECORDS_FILE, records)
    return {"status": "deleted"}


def save_record(record: dict) -> None:
    records = [item for item in _safe_json_load(RECORDS_FILE, []) if isinstance(item, dict)]
    records.append(record)
    records = sorted(records, key=lambda item: item.get("created_at", ""), reverse=True)[:200]
    _atomic_json_dump(RECORDS_FILE, records)
