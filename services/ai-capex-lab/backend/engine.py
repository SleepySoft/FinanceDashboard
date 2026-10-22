"""
AI Capex Lab — simulation engine.

Model: annual steps, 2023-2035. All money in USD billions.

Core question: when does cumulative AI revenue catch up with cumulative
AI-related capex? Everything else (depreciation wall, P&L proxy) hangs off
that.

Design rule: every assumption is a slider. Output is ranges, not points.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "dataset.json"
HIST_START = 2023          # first AI-cycle capex year
PROJ_END = 2035            # last projection year


@dataclass
class Params:
    # capex path
    include_oracle: bool = False   # Oracle joined the arms race late
    capex_growth_2027: float = 0.20    # 2026(guidance) -> 2027 growth
    capex_peak_year: int = 2028      # year after which capex decays
    capex_decay: float = -0.08       # annual change after peak
    # what fraction of capex is AI-relevant (depreciation & revenue base)
    ai_share: float = 0.65
    # depreciation
    dep_life: int = 6                # years, straight line
    # AI revenue path (narrow: model labs; toggle adds cloud-AI estimate)
    rev2026_narrow: float = 120.0
    include_cloud_ai: bool = False   # add AI-attributable cloud revenue
    cloud_ai_2026: float = 80.0      # estimate, disclosed by nobody
    rev_growth: float = 0.60         # annual growth 2027+


PRESETS = {
    # bear: revenue stalls (10% growth on a $90B base), overbuilding gets written down
    "bear": Params(capex_growth_2027=-0.15, capex_peak_year=2026, capex_decay=-0.20,
                   ai_share=0.50, rev_growth=0.10, rev2026_narrow=90.0),
    "base": Params(),
    # bull: capex keeps ramping to 2029, revenue compounds ~2x/yr, cloud AI counted
    "bull": Params(capex_growth_2027=0.35, capex_peak_year=2029, capex_decay=0.00,
                   ai_share=0.70, rev_growth=1.10, rev2026_narrow=140.0,
                   include_cloud_ai=True, cloud_ai_2026=100.0),
}


def load_dataset() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def _historical_capex(ds: dict, include_oracle: bool) -> dict[int, float]:
    years = ds["capex_annual"]["years"]
    totals = dict.fromkeys(years, 0.0)
    for name, c in ds["capex_annual"]["companies"].items():
        if c.get("optional") and not include_oracle:
            continue
        for y, v in zip(years, c["values"]):
            if v is not None:
                totals[y] += v
    return {y: round(v, 1) for y, v in totals.items() if v}


def _historical_ai_rev_narrow(ds: dict) -> dict[int, float]:
    mr = ds["ai_model_revenue"]
    out = dict.fromkeys(mr["years"], 0.0)
    for k in ("OpenAI", "Anthropic", "Others"):
        for y, v in zip(mr["years"], mr[k]["values"]):
            if v:
                out[y] += v
    return {y: round(v, 1) for y, v in out.items() if v}


def simulate(p: Params) -> dict:
    ds = load_dataset()
    hist_capex = _historical_capex(ds, p.include_oracle)
    hist_rev = _historical_ai_rev_narrow(ds)

    years = list(range(HIST_START, PROJ_END + 1))
    capex_total: dict[int, float] = {}

    base26 = hist_capex.get(2026)
    if base26 is None:
        raise ValueError("dataset must include 2026 guidance")

    for y in years:
        if y in hist_capex:
            capex_total[y] = hist_capex[y]
        elif y == 2027:
            capex_total[y] = base26 * (1 + p.capex_growth_2027)
        elif y <= p.capex_peak_year:
            prev = capex_total[y - 1]
            # glide from 2027 growth rate to zero at peak
            g = p.capex_growth_2027 * (1 - (y - 2027) / max(1, p.capex_peak_year - 2027))
            capex_total[y] = prev * (1 + max(g, -0.05))
        else:
            capex_total[y] = capex_total[y - 1] * (1 + p.capex_decay)

    capex_ai = {y: v * p.ai_share for y, v in capex_total.items()}

    # AI revenue (narrow + optional cloud overlay)
    rev = {}
    for y in years:
        if y in hist_rev:
            rev[y] = hist_rev[y]
        elif y == 2026:
            r = p.rev2026_narrow
            if p.include_cloud_ai:
                r += p.cloud_ai_2026
            rev[y] = r
        else:
            rev[y] = rev[y - 1] * (1 + p.rev_growth)

    # Depreciation wall: each vintage straight-lined over dep_life
    dep = {y: 0.0 for y in years}
    for vintage, amount in capex_ai.items():
        for y in range(vintage, vintage + p.dep_life):
            if y in dep:
                dep[y] += amount / p.dep_life

    rows = []
    cum_cx = cum_rev = 0.0
    cross_year = None
    for y in years:
        cum_cx += capex_ai[y]
        cum_rev += rev[y]
        gap = cum_cx - cum_rev
        if cross_year is None and cum_rev >= cum_cx and y >= 2024:
            cross_year = y
        rows.append({
            "year": y,
            "capex_total": round(capex_total[y], 1),
            "capex_ai": round(capex_ai[y], 1),
            "depreciation": round(dep[y], 1),
            "ai_revenue": round(rev[y], 1),
            "cum_capex_ai": round(cum_cx, 1),
            "cum_ai_revenue": round(cum_rev, 1),
            "gap": round(gap, 1),
            "ai_pl_proxy": round(rev[y] - dep[y], 1),
            "is_projection": y > 2026,
        })

    out = {
        "params": asdict(p),
        "preset_names": list(PRESETS),
        "rows": rows,
        "cross_year": cross_year,
        "summary": {
            "cum_capex_ai_2035": round(cum_cx, 0),
            "cum_ai_revenue_2035": round(cum_rev, 0),
            "dep_peak": max((r["depreciation"], r["year"]) for r in rows),
            "first_ai_pl_positive": next((r["year"] for r in rows if r["ai_pl_proxy"] > 0 and r["is_projection"]), None),
        },
    }
    return out


def dataset_view() -> dict:
    """Raw dataset plus derived series for the non-simulation charts."""
    ds = load_dataset()
    big4 = _historical_capex(ds, include_oracle=False)
    view = {
        "meta": ds["meta"],
        "capex_annual": ds["capex_annual"],
        "big4_total": big4,
        "nvidia_dc": ds["nvidia_datacenter"],
        "ai_model_revenue": ds["ai_model_revenue"],
        "commitments": ds["commitments_off_balance"],
        "capex_share_estimates": ds["capex_share_estimates"],
    }
    return view


if __name__ == "__main__":
    print(json.dumps(simulate(Params()), ensure_ascii=False, indent=1)[:2000])
