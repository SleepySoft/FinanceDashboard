"""Offline 1/5/10-day anomaly replay. Inputs must be chronological sessions and PIT sector membership."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from math import ceil, expm1, isfinite, log1p
from pathlib import Path
from statistics import median


def _number(value):
    return type(value) in (int, float) and isfinite(value) and value > -100


def _peer_median(group, index):
    """Median of sorted (return, symbol) members excluding the given position."""
    n = len(group) - 1
    a, b = (n - 1) // 2, n // 2
    return (group[a + (a >= index)][0] + group[b + (b >= index)][0]) / 2


def _dedup(signals):
    by_key = defaultdict(list)
    for signal in signals:
        by_key[signal["symbol"], signal["side"], signal["window"]].append(signal)
    episodes = []
    for group in by_key.values():
        for s in group:
            if episodes and episodes[-1]["key"] == (s["symbol"], s["side"], s["window"]) and (
                s["position"] == episodes[-1]["last_position"] + 1
            ):
                episodes[-1]["last"] = s["date"]
                episodes[-1]["last_position"] = s["position"]
            else:
                episodes.append({"key": (s["symbol"], s["side"], s["window"]), "first": s["date"],
                                 "first_position": s["position"], "last": s["date"],
                                 "last_position": s["position"]})
    return episodes


def _first_comparison(episodes, windows):
    by_key = defaultdict(list)
    for e in episodes:
        symbol, side, w = e["key"]
        by_key[symbol, side].append((e["first_position"] - w + 1, e["last_position"], w, e))
    clusters = []
    for (symbol, side), intervals in sorted(by_key.items()):
        right = -1
        for start, end, w, e in sorted(intervals, key=lambda x: (x[0], x[1], x[2])):
            if start > right:
                cluster = {"symbol": symbol, "side": side, "first": {}, "first_position": {}}
                clusters.append(cluster)
                right = -1
            right = max(right, end)
            if w not in cluster["first_position"] or e["first_position"] < cluster["first_position"][w]:
                cluster["first"][w] = e["first"]
                cluster["first_position"][w] = e["first_position"]
    for c in clusters:
        times = c.pop("first_position")
        c["delay_vs_one"] = {w: times[w] - times[1] for w in windows if w != 1 and w in times and 1 in times}
    return clusters


def replay(sessions, returns, sectors=None, *, windows=(1, 5, 10), reference_days=120, min_reference=100,
           min_peers=10, quantile=0.99, min_robust_z=3.5, min_excess=2., direction_fraction=.6,
           max_single_fraction=.5, start=None, end=None):
    """Returns are percent moves. Snapshots are mappings date -> symbol -> value.

    For target t with width w, compare endpoint samples t-reference_days..t-w inclusive.
    Each endpoint uses w contiguous sessions and no missing constituents. Threshold uses historical
    absolute deviations from the reference median; the tested excess must also clear a signed floor.
    """
    sessions = list(sessions)
    if sessions != sorted(set(sessions)) or any(date.fromisoformat(d).isoformat() != d for d in sessions):
        raise ValueError("sessions must be unique, ordered ISO trading dates")
    windows = tuple(sorted(set(windows)))
    if (not windows or min(windows) < 1 or min_reference < 1 or min_peers < 1 or reference_days < 1
            or not 0 < quantile <= 1 or not 0 < direction_fraction <= 1 or not 0 < max_single_fraction <= 1):
        raise ValueError("invalid parameters")
    known_symbols = sorted({symbol for day in sessions for symbol in returns.get(day, {})})
    positions = {symbol: [] for symbol in known_symbols}
    for i, day in enumerate(sessions):
        if sectors is None:
            for symbol, pct in returns.get(day, {}).items():
                if _number(pct):
                    positions[symbol].append((i, log1p(pct / 100), 0.))
            continue
        groups = defaultdict(list)
        for symbol, pct in returns.get(day, {}).items():
            sector = sectors.get(day, {}).get(symbol)
            if sector and _number(pct):
                groups[sector].append((pct, symbol))
        for group in groups.values():
            if len(group) <= min_peers:
                continue
            group.sort()
            for j, (pct, symbol) in enumerate(group):
                positions[symbol].append((i, log1p(pct / 100), log1p(_peer_median(group, j) / 100)))
    result = {w: Counter(targets=0, missing_window=0, insufficient_reference=0, eligible=0, extremal=0,
                         direction_rejected=0, concentration_rejected=0, degenerate_reference=0, signals=0)
              for w in windows}
    signals = []
    eligible_pairs = {w: set() for w in windows}
    for symbol, series in positions.items():
        for w in windows:
            metrics = {}
            for last in range(w - 1, len(series)):
                block = series[last - w + 1:last + 1]
                i = block[-1][0]
                if block[0][0] != i - w + 1:
                    continue
                stock = 100 * expm1(sum(row[1] for row in block))
                peer = 100 * expm1(sum(row[2] for row in block))
                metrics[i] = (stock - peer, stock, peer, tuple(row[1] - row[2] for row in block))
            stats = result[w]
            for i, day in enumerate(sessions):
                if (start and day < start) or (end and day > end) or symbol not in returns.get(day, {}):
                    continue
                stats["targets"] += 1
                if i not in metrics:
                    stats["missing_window"] += 1
                    continue
                reference = [metrics[j][0] for j in range(max(0, i-reference_days), i-w+1) if j in metrics]
                if len(reference) < min_reference:
                    stats["insufficient_reference"] += 1
                    continue
                stats["eligible"] += 1
                eligible_pairs[w].add((i, symbol))
                excess, stock, peer, contributions = metrics[i]
                if abs(excess) < min_excess or excess == 0:
                    continue
                center = median(reference)
                devs = sorted(abs(v-center) for v in reference)
                dev = abs(excess-center)
                mad = median(devs)
                if mad == 0:
                    stats["degenerate_reference"] += 1
                    continue
                z = (excess-center)/(1.4826*mad)
                if dev < devs[ceil(quantile*len(devs))-1] or abs(z) < min_robust_z or z*excess <= 0:
                    continue
                stats["extremal"] += 1
                side = 1 if excess > 0 else -1
                favorable = sum(side*c > 0 for c in contributions)
                gross = sum(abs(c) for c in contributions)
                concentration = max(map(abs, contributions)) / gross if gross else 0
                if side*stock <= 0 or favorable < ceil(direction_fraction*w):
                    stats["direction_rejected"] += 1
                    continue
                if w > 1 and concentration > max_single_fraction:
                    stats["concentration_rejected"] += 1
                    continue
                stats["signals"] += 1
                signals.append({"symbol": symbol, "position": i, "date": day, "window": w,
                                "side": "up" if side > 0 else "down", "stock_pct": stock, "peer_pct": peer if sectors is not None else None,
                                "excess_pp": excess if sectors is not None else None, "reference_count": len(reference), "z": z,
                                "direction_days": favorable, "single_fraction": concentration})
    signals.sort(key=lambda s: (s["position"], s["symbol"], s["window"]))
    episodes = _dedup(signals)
    for w in windows:
        result[w]["episodes"] = sum(e["key"][2] == w for e in episodes)
    clusters = _first_comparison(episodes, windows)
    common = set.intersection(*eligible_pairs.values())
    common_signals = [s for s in signals if (s["position"], s["symbol"]) in common]
    common_counts = Counter(s["window"] for s in common_signals)
    common_episodes = _dedup(common_signals)
    common_episode_counts = Counter(e["key"][2] for e in common_episodes)
    common_dates = sorted({sessions[i] for i, _ in common})
    return {"mode": "price_only_no_industry_map" if sectors is None else "point_in_time_industry_excess",
            "common_eligible": {"observations": len(common), "dates": common_dates,
                                "signals_by_window": {w: common_counts[w] for w in windows},
                                "episodes_by_window": {w: common_episode_counts[w] for w in windows},
                                "first_comparison": _first_comparison(common_episodes, windows)},
            "sessions": len(sessions), "symbols": len(known_symbols), "test_start": start, "test_end": end,
            "reference_days": reference_days, "min_reference": min_reference, "windows": result,
            "signals": signals, "episodes": episodes, "first_comparison": clusters,
            "limits": ["Not the full production single-day rule; thresholds are common replay rules.",
                       "Matching uses overlapping same-direction evidence intervals; it is descriptive, not ground truth.",
                       "No accuracy inference from signal counts; point-in-time membership and complete sessions matter.",
                       "Each venue session must be supplied even when no data are available; individual missing returns stay missing."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON object with sessions, returns and sectors")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--reference-days", type=int, default=120)
    parser.add_argument("--min-reference", type=int, default=100)
    parser.add_argument("--min-peers", type=int, default=10)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    report = replay(data["sessions"], data["returns"], data.get("sectors"), start=args.start, end=args.end,
                    reference_days=args.reference_days, min_reference=args.min_reference, min_peers=args.min_peers)
    body = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(body + "\n", encoding="utf-8")
    else:
        print(body)


if __name__ == "__main__":
    main()
