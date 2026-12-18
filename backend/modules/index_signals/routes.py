"""Index Signals API routes."""
from datetime import timedelta

from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/api/index-signals", tags=["index-signals"])


@router.get("")
def get_signals():
    data = core.load_signals_data()
    now = core._china_now()
    cutoff = (now.date() - timedelta(days=120)).isoformat()
    market, indices = core.market_snapshot(data.get("indices", {}), now=now)
    scan = data.get("scan_summary") or {}
    verified_keys = set(scan.get("latest_signal_keys") or [])
    signals = [{**s, "source": core.signal_source(s)} for s in data.get("signals", [])]
    signals.sort(key=lambda s: s.get("date") or "", reverse=True)
    active = [s for s in signals if not (s.get("outcome") or {}).get("settled")]
    latest = [s for s in signals if s.get("date") == market["date"] and core.signal_key(s) in verified_keys
              and indices.get(s.get("code"), {}).get("freshness") == "confirmed"]
    events = []
    for original in data.get("events") or []:
        event = {**original, "association_days": original.get("association_days", 30), "includes_same_day": True}
        for group in ("warnings", "noise"):
            event[group] = []
            for source in original.get(group) or []:
                entry = {**source}
                entry["move_to_trough"] = source.get("move_to_trough")
                if entry["move_to_trough"] is None or entry.get("days_before") == 0:
                    entry["verdict"] = "unknown"
                event[group].append(entry)
        events.append(event)
    return {"indices": indices, "market": market, "latest_signals": latest,
            "signals": [s for s in signals if (s.get("date") or "") >= cutoff], "active": active,
            "stats": core.compute_stats(data), "verdicts": [], "events": events,
            "total": len(signals), "last_scan": data.get("last_scan"),
            "scan_summary": scan, "version": data.get("version", 1)}


@router.post("/scan")
def scan_now():
    # Busy, deferred and unavailable are structured outcomes, not a successful
    # zero-signal scan. Preserve the detailed summary in the JSON response.
    return core.run_scan()
