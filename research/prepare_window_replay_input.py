"""Build a bounded, read-only replay input from FinanceDashboard daily CSV cache."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re

CODE = re.compile(r"\d{6}\.(?:SH|SZ|BJ)")
DAY = re.compile(r"\d{8}")


def collect(directory: Path, first: str | None = None, last: str | None = None):
    sessions, returns = [], {}
    count = 0
    for path in sorted(directory.glob("*.csv")):
        key = path.stem
        if not DAY.fullmatch(key) or first is not None and key < first or last is not None and key > last:
            continue
        day = datetime.strptime(key, "%Y%m%d").date().isoformat()
        if len(sessions) >= 500:
            raise ValueError("limit replay input to at most 500 sessions")
        daily = {}
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not {"ts_code", "trade_date", "pct_chg"} <= set(reader.fieldnames or []):
                raise ValueError(f"{path.name}: missing fields")
            for row in reader:
                c, d = row["ts_code"], row["trade_date"]
                if not CODE.fullmatch(c) or d != key or c in daily:
                    raise ValueError(f"{path.name}: invalid date, code, or duplicate row")
                n = float(row["pct_chg"])
                if not math.isfinite(n) or n <= -100:
                    raise ValueError(f"{path.name}: invalid return")
                daily[c] = n
                if len(daily) > 15000:
                    raise ValueError(f"{path.name}: too many rows")
        if not daily:
            raise ValueError(f"{path.name}: no rows")
        sessions.append(day)
        returns[day] = daily
        count += len(daily)
    if not sessions:
        raise ValueError("no cached sessions in range")
    return {
        "sessions": sessions, "returns": returns,
        "metadata": {"source": "dashboard_cached_daily_price_only", "rows": count,
                     "sessions_basis": "ordered_cache_dates_not_independent_calendar",
                     "industry_history_available": False},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=Path("data/_anomaly_cache"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--start", help="first YYYYMMDD")
    p.add_argument("--end", help="last YYYYMMDD")
    args = p.parse_args()
    try:
        for s in (args.start, args.end):
            if s is not None and not DAY.fullmatch(s):
                raise ValueError("start/end use YYYYMMDD")
        data = collect(args.cache, args.start, args.end)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=True, separators=(",", ":"))
        print(len(data["sessions"]), data["sessions"][0], data["sessions"][-1], data["metadata"]["rows"])
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
