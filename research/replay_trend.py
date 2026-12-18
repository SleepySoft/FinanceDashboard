"""Run the exact production onset rule on local cached observations, with no writing."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import time

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from modules.anomaly import trend


def replay(cache, end, sessions):
    files = [path for path in sorted(cache.glob("????????.csv"))
             if path.stem.isascii() and path.stem.isdigit() and path.stem <= end]
    files = files[-(120 + sessions):]
    if len(files) < 72:
        raise ValueError("not enough cache history to warm up")
    days = [path.stem for path in files]
    for day in days:
        datetime.strptime(day, "%Y%m%d")
    frame = pd.concat([pd.read_csv(path, usecols=["trade_date", "ts_code", "pct_chg", "amount"],
                                   dtype={"trade_date": str}) for path in files], ignore_index=True)
    if frame.duplicated(["ts_code", "trade_date"]).any():
        raise ValueError("duplicate observations")
    returns = frame.pivot(index="ts_code", columns="trade_date", values="pct_chg").reindex(columns=days)
    amounts = frame.pivot(index="ts_code", columns="trade_date", values="amount").reindex_like(returns)
    rows, last_seen = [], {}
    for stop in range(max(72, len(days) - sessions + 1), len(days) + 1):
        tick = time.perf_counter()
        start = max(0, stop - 121)
        active = returns.iloc[:, stop-1].notna()
        result = trend.evaluate(returns.loc[active].iloc[:, start:stop].to_numpy(),
                                amounts.loc[active].iloc[:, start:stop].to_numpy(),
                                days[start:stop], returns.index[active])
        candidates = result["rows"]
        repeats = 0
        for item in candidates:
            key = (item["code"], item["direction"])
            repeats += stop - last_seen.get(key, -999) <= 2
            last_seen[key] = stop
        row = dict(day=days[stop-1], eligible=result["eligible"], found=len(candidates),
                   up=sum(r["direction"] == "up" for r in candidates), adjacent_overlap=repeats,
                   seconds=round(time.perf_counter()-tick, 3))
        rows.append(row)
    return {"cache_dates": len(days), "first_cache": days[0], "rows": rows,
            "last_examples": [{k:r[k] for k in ("code","direction","return3","return5","return10","quiet_ratio")}
                              for r in candidates[:5]]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--end", required=True, help="YYYYMMDD")
    parser.add_argument("--sessions", type=int, default=15, choices=range(1, 32), metavar="1..31")
    args = parser.parse_args()
    print(json.dumps(replay(args.cache, args.end, args.sessions), ensure_ascii=False, indent=2))
