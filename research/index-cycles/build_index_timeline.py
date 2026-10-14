"""Build the reproducible, two-level A-share major-index timeline.

L1 contains coarse bull/bear phases; L2 contains only the main rising and
falling legs nested inside each L1 phase. The six indices share the same
segment boundaries so the outputs can be used as backtest slices. Raw daily
bars are retained in ``daily/*.csv`` and carry their L1/L2 IDs.

Data source: Eastmoney public index K-line endpoint (unadjusted daily bars).
This research script never writes to the application's runtime ``data/``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
DAILY_DIR = OUT_DIR / "daily"
SIGNALS_FILE = ROOT / "data" / "_index_signals.json"

INDICES = {
    "000001.SH": {"secid": "1.000001", "name": "上证指数"},
    "399001.SZ": {"secid": "0.399001", "name": "深证成指"},
    "399006.SZ": {"secid": "0.399006", "name": "创业板指"},
    "000300.SH": {"secid": "1.000300", "name": "沪深300"},
    "000688.SH": {"secid": "1.000688", "name": "科创50"},
    "000016.SH": {"secid": "1.000016", "name": "上证50"},
}

CSV_FIELDS = [
    "date", "year", "open", "high", "low", "close", "volume",
    "change", "pct_change", "price_marker", "year_change_pct",
    "drawdown_from_year_high_pct", "ma250", "index_regime",
    "l1_id", "l2_id", "signals",
]


def round_or_none(value: float | None, digits: int = 2):
    if value is None or not math.isfinite(value):
        return None
    return round(value, digits)


def pct_change(new: float, old: float) -> float:
    return (new / old - 1.0) * 100.0 if old else 0.0


def fetch_index(code: str, end: str, offline: bool = False) -> list[dict]:
    if offline:
        cached = load_existing_daily(code, end)
        if cached:
            return cached
        raise RuntimeError(f"指数 {code} 没有可用的本地研究快照")
    params = {
        "secid": INDICES[code]["secid"],
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56",
        "klt": "101",
        "fqt": "0",
        "beg": "19900101",
        "end": end.replace("-", ""),
        "lmt": "10000",
    }
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get?" + urllib.parse.urlencode(params)
    payload = None
    last_error = None
    for attempt in range(3):
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except Exception as error:  # network failures are retried, then use the last research snapshot
            last_error = error
            if attempt < 2:
                time.sleep(attempt + 1)
    if payload is None:
        cached = load_existing_daily(code, end)
        if cached:
            print(f"  network unavailable; use existing daily snapshot through {cached[-1]['date']}: {last_error}")
            return cached
        raise RuntimeError(f"指数 {code} 拉取失败且无本地研究快照: {last_error}")
    lines = (payload.get("data") or {}).get("klines") or []
    rows = []
    for line in lines:
        values = line.split(",")
        if len(values) < 6:
            continue
        rows.append({
            "date": values[0],
            "open": float(values[1]),
            "close": float(values[2]),
            "high": float(values[3]),
            "low": float(values[4]),
            "volume": float(values[5]),
        })
    rows.sort(key=lambda item: item["date"])
    if not rows:
        raise RuntimeError(f"指数 {code} 没有返回日线")
    return rows


def load_existing_daily(code: str, end: str) -> list[dict]:
    path = DAILY_DIR / f"{code}.csv"
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for item in csv.DictReader(handle):
            if item.get("date", "") > end:
                continue
            try:
                rows.append({
                    "date": item["date"], "open": float(item["open"]),
                    "close": float(item["close"]), "high": float(item["high"]),
                    "low": float(item["low"]), "volume": float(item["volume"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
    rows.sort(key=lambda item: item["date"])
    return rows


def load_signal_index() -> dict[tuple[str, str], list[str]]:
    try:
        payload = json.loads(SIGNALS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    result: dict[tuple[str, str], list[str]] = defaultdict(list)
    for signal in payload.get("signals", []):
        if not isinstance(signal, dict):
            continue
        code, date = signal.get("code"), signal.get("date")
        if code not in INDICES or not isinstance(date, str):
            continue
        direction = "多" if signal.get("direction") == "bullish" else "空"
        label = f"{signal.get('detector', 'unknown')}{direction}"
        if label not in result[(code, date)]:
            result[(code, date)].append(label)
    return dict(result)


def enrich_rows(code: str, rows: list[dict], signals: dict[tuple[str, str], list[str]]) -> list[dict]:
    closes: list[float] = []
    previous_close = None
    previous_year_close = None
    current_year = None
    year_high_close = None
    enriched = []
    for row in rows:
        year = int(row["date"][:4])
        if year != current_year:
            previous_year_close = previous_close
            current_year = year
            year_high_close = row["close"]
        year_high_close = max(year_high_close, row["close"])
        change = row["close"] - previous_close if previous_close is not None else None
        daily_pct = pct_change(row["close"], previous_close) if previous_close is not None else None
        if daily_pct is None:
            marker = "首日"
        elif daily_pct > 0:
            marker = "涨"
        elif daily_pct < 0:
            marker = "跌"
        else:
            marker = "平"
        closes.append(row["close"])
        ma250 = sum(closes[-250:]) / 250 if len(closes) >= 250 else None
        basis = previous_year_close if previous_year_close is not None else rows[0]["close"]
        enriched.append({
            **row,
            "year": year,
            "change": round_or_none(change),
            "pct_change": round_or_none(daily_pct),
            "price_marker": marker,
            "year_change_pct": round_or_none(pct_change(row["close"], basis)),
            "drawdown_from_year_high_pct": round_or_none(pct_change(row["close"], year_high_close)),
            "ma250": round_or_none(ma250),
            "index_regime": "warmup" if ma250 is None else ("bull" if row["close"] >= ma250 else "bear"),
            "l1_id": "warmup",
            "l2_id": "warmup",
            "signals": signals.get((code, row["date"]), []),
        })
        previous_close = row["close"]
    return enriched


def make_market_cycles(all_rows: dict[str, list[dict]]) -> list[dict]:
    """Identify hindsight L1 structure, not a real-time technical signal.

    A centered 41-session average removes short-lived noise. A 20% ZigZag on
    that hindsight-smoothed path finds macro turns. Each internal turn is then
    snapped to the actual SSE closing high/low inside its neighbouring macro
    window, so familiar market peaks and troughs remain the segment boundary.
    """
    sse_rows = all_rows["000001.SH"]
    half_window = 20
    smoothed = []
    for index, row in enumerate(sse_rows):
        window = sse_rows[max(0, index - half_window) : min(len(sse_rows), index + half_window + 1)]
        smoothed.append({
            "date": row["date"],
            "close": sum(item["close"] for item in window) / len(window),
            "signals": [],
            "l1_id": "",
        })
    waves = make_zigzag(smoothed, 20.0)
    original_pivots = [sse_rows[0]["date"]]
    original_pivots.extend(wave["to"] for wave in waves)
    if original_pivots[-1] != sse_rows[-1]["date"]:
        original_pivots.append(sse_rows[-1]["date"])
    original_pivots = list(dict.fromkeys(original_pivots))

    date_to_index = {row["date"]: index for index, row in enumerate(sse_rows)}
    pivot_indices = [date_to_index[date] for date in original_pivots]
    snapped_indices = [pivot_indices[0]]
    for position in range(1, len(pivot_indices) - 1):
        previous_index, pivot_index, next_index = pivot_indices[position - 1 : position + 2]
        left = (previous_index + pivot_index) // 2
        right = (pivot_index + next_index) // 2
        candidates = range(left, right + 1)
        previous_value = smoothed[previous_index]["close"]
        pivot_value = smoothed[pivot_index]["close"]
        next_value = smoothed[next_index]["close"]
        is_high = pivot_value >= previous_value and pivot_value >= next_value
        selected = max(candidates, key=lambda idx: sse_rows[idx]["close"]) if is_high else min(
            candidates, key=lambda idx: sse_rows[idx]["close"]
        )
        if selected <= snapped_indices[-1]:
            selected = pivot_index
        snapped_indices.append(selected)
    snapped_indices.append(pivot_indices[-1])
    snapped_indices = list(dict.fromkeys(snapped_indices))

    cycles = []
    counts = {"bull": 0, "bear": 0}
    for start_index, end_index in zip(snapped_indices, snapped_indices[1:]):
        start_row, end_row = sse_rows[start_index], sse_rows[end_index]
        regime = "bull" if end_row["close"] >= start_row["close"] else "bear"
        counts[regime] += 1
        start_date, end_date = start_row["date"], end_row["date"]
        cycle_id = f"L1-{len(cycles) + 1:03d}"
        cycles.append({
            "id": cycle_id,
            "regime": regime,
            "name": f"{'牛市' if regime == 'bull' else '熊市'}周期{counts[regime]}",
            "start": start_date,
            "end": end_date,
            "days": end_index - start_index + 1,
            "sse_start": round_or_none(start_row["close"]),
            "sse_end": round_or_none(end_row["close"]),
            "sse_chg": round_or_none(pct_change(end_row["close"], start_row["close"])),
            "method": "hindsight_centered_ma41_zigzag20_snapped_to_close_extreme",
        })
    for cycle in cycles:
        cycle["status"] = "provisional" if cycle is cycles[-1] else "confirmed"
        cycle["indices"] = {
            code: segment_metrics(rows, cycle["start"], cycle["end"])
            for code, rows in all_rows.items()
        }
    for rows in all_rows.values():
        for row in rows:
            matches = [cycle for cycle in cycles if cycle["start"] <= row["date"] <= cycle["end"]]
            if matches:
                row["l1_id"] = matches[0]["id"]
    for cycle in cycles:
        slice_rows = [row for row in sse_rows if row["l1_id"] == cycle["id"]]
        cycle["slice_start"] = slice_rows[0]["date"]
        cycle["slice_end"] = slice_rows[-1]["date"]
    return cycles


def segment_metrics(rows: list[dict], start: str, end: str) -> dict | None:
    items = [row for row in rows if start <= row["date"] <= end]
    if not items:
        return None
    peak = items[0]["close"]
    max_drawdown = 0.0
    daily_returns = []
    for index, item in enumerate(items):
        peak = max(peak, item["close"])
        max_drawdown = min(max_drawdown, pct_change(item["close"], peak))
        if index:
            daily_returns.append(item["close"] / items[index - 1]["close"] - 1.0)
    volatility = statistics.stdev(daily_returns) * math.sqrt(250) * 100 if len(daily_returns) > 1 else 0.0
    return {
        "start_date": items[0]["date"],
        "end_date": items[-1]["date"],
        "trading_days": len(items),
        "start_close": round_or_none(items[0]["close"]),
        "end_close": round_or_none(items[-1]["close"]),
        "return_pct": round_or_none(pct_change(items[-1]["close"], items[0]["close"])),
        "max_drawdown_pct": round_or_none(max_drawdown),
        "annualized_volatility_pct": round_or_none(volatility),
    }


def make_l2_segments(all_rows: dict[str, list[dict]], cycles: list[dict]) -> list[dict]:
    """Build one shared child timeline from the SSE, nested inside L1.

    L2 uses a 15% closing-price ZigZag. The last unfinished leg in the current
    L1 phase is retained as provisional so the timeline always reaches the
    requested end date.
    """
    sse_rows = all_rows["000001.SH"]
    sse_by_date = {row["date"]: row for row in sse_rows}
    segments = []
    for cycle in cycles:
        parent_rows = [row for row in sse_rows if cycle["start"] <= row["date"] <= cycle["end"]]
        if not parent_rows:
            continue
        waves = make_zigzag(parent_rows, 15.0)
        pivots = [parent_rows[0]["date"]]
        pivots.extend(wave["to"] for wave in waves)
        if pivots[-1] != parent_rows[-1]["date"]:
            pivots.append(parent_rows[-1]["date"])
        pivots = list(dict.fromkeys(pivots))
        for child_index, (start, end) in enumerate(zip(pivots, pivots[1:]), start=1):
            start_close = sse_by_date[start]["close"]
            end_close = sse_by_date[end]["close"]
            direction = "up" if end_close >= start_close else "down"
            segment_id = f"{cycle['id']}-L2-{child_index:02d}"
            metrics = {code: segment_metrics(rows, start, end) for code, rows in all_rows.items()}
            segments.append({
                "id": segment_id,
                "parent_id": cycle["id"],
                "direction": direction,
                "label": "主要上涨" if direction == "up" else "主要下跌",
                "start": start,
                "end": end,
                "days": metrics["000001.SH"]["trading_days"],
                "benchmark_return_pct": metrics["000001.SH"]["return_pct"],
                "status": "provisional" if cycle is cycles[-1] and end == cycle["end"] else "confirmed",
                "indices": metrics,
            })
    for rows in all_rows.values():
        for row in rows:
            matches = [segment for segment in segments if segment["start"] <= row["date"] <= segment["end"]]
            if matches:
                # Turning points are return anchors shared by adjacent legs.
                # Assign the row to the ending leg so ID-based slices never overlap.
                row["l2_id"] = matches[0]["id"]
    for segment in segments:
        slice_rows = [row for row in sse_rows if row["l2_id"] == segment["id"]]
        segment["slice_start"] = slice_rows[0]["date"]
        segment["slice_end"] = slice_rows[-1]["date"]
    return segments


def make_yearly_analysis(rows: list[dict]) -> list[dict]:
    groups: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["year"]].append(row)
    result = []
    previous_close = None
    for year in sorted(groups):
        items = groups[year]
        basis = previous_close if previous_close is not None else items[0]["close"]
        closing_peak = items[0]
        worst_drawdown = 0.0
        drawdown_peak = closing_peak
        drawdown_trough = closing_peak
        for item in items:
            if item["close"] > closing_peak["close"]:
                closing_peak = item
            drawdown = pct_change(item["close"], closing_peak["close"])
            if drawdown < worst_drawdown:
                worst_drawdown = drawdown
                drawdown_peak = closing_peak
                drawdown_trough = item
        eligible = [item for item in items if item["pct_change"] is not None]
        up_items = [item for item in eligible if item["pct_change"] > 0]
        down_items = [item for item in eligible if item["pct_change"] < 0]
        largest_up = max(up_items, key=lambda item: item["pct_change"]) if up_items else None
        largest_down = min(down_items, key=lambda item: item["pct_change"]) if down_items else None
        daily_returns = [item["pct_change"] / 100 for item in eligible]
        volatility = statistics.stdev(daily_returns) * math.sqrt(250) * 100 if len(daily_returns) > 1 else 0.0
        annual_return = pct_change(items[-1]["close"], basis)
        marker = "涨" if annual_return > 0 else "跌" if annual_return < 0 else "平"
        result.append({
            "year": year,
            "marker": marker,
            "start_date": items[0]["date"],
            "end_date": items[-1]["date"],
            "trading_days": len(items),
            "start_close": round_or_none(items[0]["close"]),
            "end_close": round_or_none(items[-1]["close"]),
            "annual_return_pct": round_or_none(annual_return),
            "high": round_or_none(max(item["high"] for item in items)),
            "high_date": max(items, key=lambda item: item["high"])["date"],
            "low": round_or_none(min(item["low"] for item in items)),
            "low_date": min(items, key=lambda item: item["low"])["date"],
            "max_drawdown_pct": round_or_none(worst_drawdown),
            "drawdown_peak_date": drawdown_peak["date"],
            "drawdown_trough_date": drawdown_trough["date"],
            "annualized_volatility_pct": round_or_none(volatility),
            "up_days": sum(item["price_marker"] == "涨" for item in items),
            "down_days": sum(item["price_marker"] == "跌" for item in items),
            "flat_days": sum(item["price_marker"] == "平" for item in items),
            "largest_up_day": (
                {"date": largest_up["date"], "pct": largest_up["pct_change"]} if largest_up else None
            ),
            "largest_down_day": (
                {"date": largest_down["date"], "pct": largest_down["pct_change"]} if largest_down else None
            ),
        })
        previous_close = items[-1]["close"]
    return result


def make_zigzag(rows: list[dict], threshold_pct: float) -> list[dict]:
    if len(rows) < 2:
        return []
    threshold = threshold_pct / 100.0
    pivot_index = 0
    extreme_index = 0
    trend = None
    waves = []
    for index in range(1, len(rows)):
        price = rows[index]["close"]
        pivot_price = rows[pivot_index]["close"]
        if trend is None:
            move = price / pivot_price - 1.0
            if abs(move) >= threshold:
                trend = "up" if move > 0 else "down"
                extreme_index = index
            elif (price > rows[extreme_index]["close"] and price >= pivot_price) or (
                price < rows[extreme_index]["close"] and price <= pivot_price
            ):
                extreme_index = index
            continue
        extreme_price = rows[extreme_index]["close"]
        if trend == "up":
            if price >= extreme_price:
                extreme_index = index
            elif price / extreme_price - 1.0 <= -threshold:
                waves.append(wave_record(rows, pivot_index, extreme_index, "up"))
                pivot_index = extreme_index
                extreme_index = index
                trend = "down"
        else:
            if price <= extreme_price:
                extreme_index = index
            elif price / extreme_price - 1.0 >= threshold:
                waves.append(wave_record(rows, pivot_index, extreme_index, "down"))
                pivot_index = extreme_index
                extreme_index = index
                trend = "up"
    final_index = extreme_index if extreme_index != pivot_index else len(rows) - 1
    if trend and final_index != pivot_index:
        waves.append(wave_record(rows, pivot_index, final_index, trend))
    return waves


def wave_record(rows: list[dict], start_index: int, end_index: int, direction: str) -> dict:
    start, end = rows[start_index], rows[end_index]
    signals = []
    for row in rows[start_index : end_index + 1]:
        signals.extend(f"{row['date'][5:]} {signal}" for signal in row["signals"])
    return {
        "dir": direction,
        "from": start["date"],
        "to": end["date"],
        "p0": round_or_none(start["close"]),
        "p1": round_or_none(end["close"]),
        "chg": round_or_none(pct_change(end["close"], start["close"])),
        "days": end_index - start_index,
        "cycle": start.get("l1_id", "warmup"),
        "signals": signals,
    }


def write_daily_csv(code: str, rows: list[dict]) -> str:
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    path = DAILY_DIR / f"{code}.csv"
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            item = {key: row.get(key) for key in CSV_FIELDS}
            item["signals"] = ";".join(row["signals"])
            writer.writerow(item)
    os.replace(temporary, path)
    return path.relative_to(OUT_DIR).as_posix()


def write_segment_csv(filename: str, segments: list[dict], level: str) -> str:
    path = OUT_DIR / filename
    temporary = path.with_suffix(path.suffix + ".tmp")
    fields = [
        "level", "id", "parent_id", "label", "start", "end",
        "slice_start", "slice_end", "days", "status",
    ]
    for code in INDICES:
        fields.extend([f"{code}_return_pct", f"{code}_max_drawdown_pct", f"{code}_volatility_pct"])
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for segment in segments:
            item = {
                "level": level,
                "id": segment["id"],
                "parent_id": segment.get("parent_id", ""),
                "label": segment.get("label", segment.get("name", "")),
                "start": segment["start"],
                "end": segment["end"],
                "slice_start": segment["slice_start"],
                "slice_end": segment["slice_end"],
                "days": segment["days"],
                "status": segment["status"],
            }
            for code in INDICES:
                metrics = segment["indices"].get(code)
                item[f"{code}_return_pct"] = metrics["return_pct"] if metrics else ""
                item[f"{code}_max_drawdown_pct"] = metrics["max_drawdown_pct"] if metrics else ""
                item[f"{code}_volatility_pct"] = metrics["annualized_volatility_pct"] if metrics else ""
            writer.writerow(item)
    os.replace(temporary, path)
    return path.relative_to(OUT_DIR).as_posix()


def signed(value: float | None) -> str:
    return "--" if value is None else f"{value:+.2f}%"


def day_move(value: dict | None) -> str:
    return "—" if value is None else f"{value['date'][5:]} {signed(value['pct'])}"


def build_markdown(document: dict) -> str:
    meta = document["meta"]
    lines = [
        "# A股主要指数两级周期索引",
        "",
        f"> 数据范围 {meta['range']} · {meta['index_count']} 个指数 · {len(document['l1_cycles'])} 个一级牛熊阶段 · {len(document['l2_segments'])} 个二级主要涨跌段 · 生成于 {meta['generated'][:10]}",
        "",
        "> 这是一条事后观察的全市场共享时间轴：一级是牛熊大阶段，二级是一级阶段内的主要上涨或下跌。六个指数不再各自重复切段，而是作为同一段的表现数据。",
        "> 分段使用全历史前后数据识别，服务于历史样本分组；不是实时信号。当前未结束的最后一段标记为 `provisional`。",
        "",
        "## 覆盖范围",
        "",
        "| 指数 | 代码 | 首日 | 末日 | 交易日 | 逐年数 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for code, coverage in document["coverage"].items():
        cfg = INDICES[code]
        lines.append(
            f"| {cfg['name']} | `{code}` | {coverage['start']} | {coverage['end']} | {coverage['trading_days']:,} | "
            f"{coverage['years']} |"
        )
    lines.extend(["", "## 逐年分析", ""])
    for code, years in document["yearly_analysis"].items():
        lines.extend([
            f"### {INDICES[code]['name']}（{code}）",
            "",
            "| 年度 | 标记 | 年涨跌 | 年末 | 年内高/低 | 最大回撤 | 涨/跌/平日 | 最大涨/跌日 |",
            "|---:|:---:|---:|---:|---|---:|---:|---|",
        ])
        for year in years:
            lines.append(
                f"| {year['year']} | {year['marker']} | **{signed(year['annual_return_pct'])}** | {year['end_close']:.2f} | "
                f"{year['high']:.2f} ({year['high_date'][5:]}) / {year['low']:.2f} ({year['low_date'][5:]}) | "
                f"{signed(year['max_drawdown_pct'])} | {year['up_days']}/{year['down_days']}/{year['flat_days']} | "
                f"{day_move(year['largest_up_day'])} / {day_move(year['largest_down_day'])} |"
            )
        lines.append("")
    lines.extend([
        "## L1 市场周期",
        "",
        "| ID | 周期 | 起 | 止 | 交易日 | 上证点位 | 上证涨跌 | 状态 |",
        "|---|---|---:|---:|---:|---:|---:|:---:|",
    ])
    for cycle in document["l1_cycles"]:
        lines.append(
            f"| `{cycle['id']}` | **{cycle['name']}** | {cycle['start']} | {cycle['end']} | {cycle['days']} | "
            f"{cycle['sse_start']:.2f}→{cycle['sse_end']:.2f} | {signed(cycle['sse_chg'])} | {cycle['status']} |"
        )
    lines.extend(["", "## L2 大阶段内的主要涨跌", ""])
    by_parent: dict[str, list[dict]] = defaultdict(list)
    for segment in document["l2_segments"]:
        by_parent[segment["parent_id"]].append(segment)
    for cycle in document["l1_cycles"]:
        lines.extend([
            f"### {cycle['id']} {cycle['name']}（{cycle['start']} ~ {cycle['end']}）",
            "",
            "| ID | 方向 | 起 | 止 | 交易日 | 上证 | 深成 | 创业板 | 沪深300 | 科创50 | 上证50 | 状态 |",
            "|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
        ])
        for segment in by_parent[cycle["id"]]:
            returns = []
            for code in INDICES:
                metrics = segment["indices"].get(code)
                returns.append(signed(metrics["return_pct"]) if metrics else "—")
            lines.append(
                f"| `{segment['id']}` | {segment['label']} | {segment['start']} | {segment['end']} | {segment['days']} | "
                + " | ".join(returns)
                + f" | {segment['status']} |"
            )
        lines.append("")
    lines.extend([
        "",
        "## 数据口径",
        "",
        "- 数据源：东方财富公开指数日 K 接口，不复权；脚本每次从各指数可得首日重新拉取。",
        "- 年涨跌：有上一年收盘时相对上一年末；首个不完整年份相对该指数首日收盘。",
        "- 最大回撤：年内收盘价从此前收盘峰值到随后收盘谷值的最大跌幅。",
        "- L1：对上证收盘价做居中的 41 交易日平滑（明确使用前后数据），再以 20% 宏观反转寻找大级别结构，最后把内部转折吸附到相邻宏观窗口内的实际收盘高低点。它是事后牛熊划分，不是实时确认指标。",
        "- L2：只在每个 L1 内部对上证收盘价做 15% ZigZag；转折点由相邻段共享，最后未确认段保留并标记为 provisional。",
        "- 六个指数使用相同的 L1/L2 日期边界。每个 L2 的 JSON `indices` 字段提供收益、最大回撤、年化波动和实际可用日期，指数尚未发布时为 null。",
        "- `start/end` 是计算阶段收益的峰谷锚点，相邻段共享转折日；`slice_start/slice_end` 是互不重叠的回测样本范围，转折日归入结束段。",
        "- `l1-segments.csv` / `l2-segments.csv` 是直接用于回测分组的阶段清单；`daily/*.csv` 是切片用原始日线，并带唯一的 `l1_id` / `l2_id`。",
        "",
    ])
    return "\n".join(lines)


def atomic_write(path: Path, content: str, encoding: str = "utf-8") -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding=encoding)
    os.replace(temporary, path)


def validate_segments(all_rows: dict[str, list[dict]], cycles: list[dict], l2_segments: list[dict]) -> None:
    if not cycles or not l2_segments:
        raise ValueError("L1/L2 分段不能为空")
    sse_rows = all_rows["000001.SH"]
    date_position = {row["date"]: index for index, row in enumerate(sse_rows)}
    if cycles[0]["start"] != sse_rows[0]["date"] or cycles[-1]["end"] != sse_rows[-1]["date"]:
        raise ValueError("L1 没有覆盖上证全历史")
    for previous, current in zip(cycles, cycles[1:]):
        if previous["end"] != current["start"]:
            raise ValueError(f"L1 边界不连续: {previous['id']} -> {current['id']}")
        if previous["regime"] == current["regime"]:
            raise ValueError(f"L1 方向未交替: {previous['id']} -> {current['id']}")
        if date_position[previous["slice_end"]] + 1 != date_position[current["slice_start"]]:
            raise ValueError(f"L1 回测切片不连续: {previous['id']} -> {current['id']}")
    for cycle in cycles:
        if (cycle["regime"] == "bull") != (cycle["sse_chg"] >= 0):
            raise ValueError(f"L1 方向与收益冲突: {cycle['id']}")
        children = [segment for segment in l2_segments if segment["parent_id"] == cycle["id"]]
        if not children or children[0]["start"] != cycle["start"] or children[-1]["end"] != cycle["end"]:
            raise ValueError(f"L2 没有完整覆盖父阶段: {cycle['id']}")
        for previous, current in zip(children, children[1:]):
            if previous["end"] != current["start"]:
                raise ValueError(f"L2 边界不连续: {previous['id']} -> {current['id']}")
            if date_position[previous["slice_end"]] + 1 != date_position[current["slice_start"]]:
                raise ValueError(f"L2 回测切片不连续: {previous['id']} -> {current['id']}")
        for child in children:
            if not (cycle["start"] <= child["start"] <= child["end"] <= cycle["end"]):
                raise ValueError(f"L2 超出父阶段: {child['id']}")
            if (child["direction"] == "up") != (child["benchmark_return_pct"] >= 0):
                raise ValueError(f"L2 方向与收益冲突: {child['id']}")
    for code, rows in all_rows.items():
        if any(row["l1_id"] == "warmup" or row["l2_id"] == "warmup" for row in rows):
            raise ValueError(f"{code} 存在未分配的日线")


def build(end: str, offline: bool = False) -> dict:
    signals = load_signal_index()
    all_rows = {}
    for code in INDICES:
        print(f"fetch {code} {INDICES[code]['name']} ...", flush=True)
        all_rows[code] = enrich_rows(code, fetch_index(code, end, offline=offline), signals)
    cycles = make_market_cycles(all_rows)
    l2_segments = make_l2_segments(all_rows, cycles)
    validate_segments(all_rows, cycles, l2_segments)
    yearly = {code: make_yearly_analysis(rows) for code, rows in all_rows.items()}
    daily_files = {code: write_daily_csv(code, rows) for code, rows in all_rows.items()}
    l1_file = write_segment_csv("l1-segments.csv", cycles, "L1")
    l2_file = write_segment_csv("l2-segments.csv", l2_segments, "L2")
    first_date = min(rows[0]["date"] for rows in all_rows.values())
    last_date = max(rows[-1]["date"] for rows in all_rows.values())
    document = {
        "meta": {
            "title": "A股主要指数两级周期索引",
            "range": f"{first_date} ~ {last_date}",
            "index_count": len(INDICES),
            "indices": list(INDICES),
            "daily_rows": sum(len(rows) for rows in all_rows.values()),
            "data_source": "Eastmoney public index daily K-line API (unadjusted)",
            "l1_rule": "上证收盘价居中MA41事后平滑 + 20%宏观ZigZag；内部转折吸附到相邻宏观窗口的实际收盘极值",
            "l2_rule": "每个L1内部按上证收盘价15% ZigZag切分主要上涨/下跌，共享给全部指数",
            "classification": "ex_post_hindsight_segments; labels intentionally use future observations and are not live signals",
            "segment_files": {"l1": l1_file, "l2": l2_file},
            "generated": datetime.now(timezone.utc).isoformat(),
        },
        "coverage": {
            code: {
                "name": INDICES[code]["name"], "start": rows[0]["date"], "end": rows[-1]["date"],
                "trading_days": len(rows), "years": len(yearly[code]), "daily_file": daily_files[code],
            }
            for code, rows in all_rows.items()
        },
        "yearly_analysis": yearly,
        "l1_cycles": cycles,
        "l2_segments": l2_segments,
    }
    atomic_write(OUT_DIR / "index-timeline.json", json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    atomic_write(OUT_DIR / "index-timeline.md", build_markdown(document))
    return document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", default=datetime.now().strftime("%Y-%m-%d"), help="inclusive end date (YYYY-MM-DD)")
    parser.add_argument("--offline", action="store_true", help="只使用已有 daily CSV，不访问行情接口")
    args = parser.parse_args()
    document = build(args.end, offline=args.offline)
    print(
        f"done: {document['meta']['range']}, "
        f"{document['meta']['daily_rows']} source rows, "
        f"{len(document['l1_cycles'])} L1 cycles, "
        f"{len(document['l2_segments'])} L2 segments"
    )


if __name__ == "__main__":
    main()
