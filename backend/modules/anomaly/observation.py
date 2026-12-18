"""日频异动观察：扫描互斥、版本隔离、原子发布。"""
from collections import defaultdict
from datetime import datetime
import json
import logging
from pathlib import Path
import re
from statistics import mean
from threading import Lock, Thread

import numpy as np

from . import core, trend
from .events import detect, number
from .market import Market, ScanError, SHANGHAI

ROOT = Path(core.REPORTS_DIR) / "_anomaly_events"
LOCK = Lock()
STATUS = {"running": False, "message": "", "error": "", "result": None}


def dates():
    return sorted((p.stem for p in ROOT.glob("*.json")
                   if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem)), reverse=True)


def read(day):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return None
    path = ROOT / (day + ".json")
    if not path.exists():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"),
                            parse_constant=lambda _: None)
        if (record["version"] == 2 and record["date"] == day
                and isinstance(record["stocks"], list) and isinstance(record["sectors"], list)
                and all(isinstance(s, dict) and isinstance(s.get("tags"), list)
                        and all(isinstance(t, str) for t in s["tags"])
                        and isinstance(s.get("code"), str) and isinstance(s.get("metrics"), dict)
                        and all(isinstance(s["metrics"].get(k), dict)
                                for k in ("amount", "price", "excess", "range"))
                        and isinstance(s.get("bars"), list)
                        and all(isinstance(b, list) and len(b) == 6 for b in s["bars"])
                        for s in record["stocks"])
                and all(isinstance(s, dict) for s in record["sectors"])):
            if "trend" in record and not trend.valid_snapshot(record["trend"]):
                logging.warning("[data-guard] invalid trend extension in %s", day)
                del record["trend"]
            return record
    except (OSError, ValueError, KeyError, TypeError):
        pass
    logging.warning("[data-guard] invalid anomaly observation %s", day)
    return None


def publish(record):
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / (record["date"] + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                   encoding="utf-8")
    tmp.replace(path)


def iso(day):
    return datetime.strptime(day, "%Y%m%d").date().isoformat()


def study(record, days, returns, peers):
    """Forward compounded stock return less compounded daily peer median.
    Only prior event files and subsequent complete daily windows are used.
    """
    recent = {row["code"]: row for row in record["stocks"]}
    samples = defaultdict(lambda: defaultdict(list))
    periods = (1, 5, 20)
    positions = {code: i for i, code in enumerate(returns.index)}
    moves, benchmarks = returns.to_numpy(), peers.to_numpy()
    scans = 0
    for i in reversed(range(len(days) - 1)):
        previous = read(iso(days[i]))
        if not previous:
            continue
        scans += 1
        for row in previous["stocks"]:
            code = row["code"]
            if code in recent:
                common = [t for t in recent[code]["tags"] if t in row["tags"]]
                past = recent[code].setdefault("recent", [])
                if common and len(past) < 3:
                    past.append({"date": previous["date"], "tags": common})
            if code not in positions:
                continue
            for horizon in periods:
                if i + horizon >= len(days):
                    continue
                a = moves[positions[code], i+1:i+horizon+1]
                b = benchmarks[positions[code], i+1:i+horizon+1]
                if not np.isfinite(a).all() or not np.isfinite(b).all():
                    continue
                excess = 100 * (np.prod(1 + a / 100) - np.prod(1 + b / 100))
                for tag in row["tags"]:
                    if isinstance(tag, str):
                        samples[tag][horizon].append(excess)
    record["study_days"] = scans
    record["study"] = [
        {"tag": tag, "periods": [
            dict(days=h, n=len(v), mean=number(mean(v)), positive=number(100 * sum(x > 0 for x in v) / len(v)))
            for h, v in sorted(buckets.items())]}
        for tag, buckets in sorted(samples.items())]


def _scan(selected=None, scheduled=False, client=None):
    if scheduled:
        now = datetime.now(SHANGHAI)
        today = now.date().isoformat()
        if now.weekday() >= 5 or (now.hour, now.minute) < (16, 10) or read(today):
            return {"date": today, "message": "非扫描时间或已有当日结果"}
    client = client or Market()
    try:
        days = client.calendar(selected)
        day = iso(days[-1])
        if scheduled and day != today:
            return {"date": day, "message": "休市或当日已扫描"}
        frame, basic = client.history(days, lambda msg: STATUS.update(message=msg))
    finally:
        client.session.close()
    STATUS.update(message="计算个股与同行基准")
    record = detect(frame, days, basic, study=study)
    if not record["valid"]:
        raise ScanError("没有足够历史数据，未发布扫描结果")
    record.update(date=day, start=iso(days[0]), scanned_at=datetime.now(SHANGHAI).isoformat(timespec="seconds"))
    publish(record)
    return dict(date=day, stocks_found=record["stock_count"], sectors_found=record["sector_count"],
                trends_found=len(record["trend"]["rows"]))


def _execute(selected, scheduled):
    try:
        result = _scan(selected, scheduled)
        STATUS.update(result=result, message=result.get("message", "扫描完成"))
        return result
    except Exception as exc:
        message = str(exc) if isinstance(exc, ScanError) else "扫描失败，请检查行情数据和服务器日志"
        logging.warning("anomaly scan: %s", type(exc).__name__)
        STATUS.update(error=message, message="")
        raise ScanError(message) from None
    finally:
        STATUS.update(running=False)
        LOCK.release()


def run(selected=None, *, background=False, scheduled=False):
    if not LOCK.acquire(blocking=False):
        raise ScanError("已有扫描在运行")
    STATUS.update(running=True, message="核对交易日历", error="", result=None)
    if not background:
        return _execute(selected, scheduled)

    def worker():
        try:
            _execute(selected, scheduled)
        except ScanError:
            pass  # error exposed through STATUS
    try:
        Thread(target=worker, daemon=True, name="anomaly-scan").start()
    except RuntimeError:
        STATUS.update(running=False, error="扫描线程启动失败")
        LOCK.release()
        raise ScanError(STATUS["error"]) from None
    return dict(STATUS)
