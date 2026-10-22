"""
AI Capex Lab — standalone FastAPI service.

Serves the simulator API + static frontend on 127.0.0.1:16070.
Mount behind nginx at /aicapex/ (or run standalone).
"""
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from engine import PRESETS, Params, dataset_view, simulate

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="AI Capex Lab", docs_url=None, openapi_url=None)


@app.get("/api/health")
def health():
    return {"ok": True, "service": "ai-capex-lab"}


@app.get("/api/dataset")
def get_dataset():
    return dataset_view()


@app.get("/api/presets")
def get_presets():
    return {k: v for k, v in PRESETS.items()}


@app.get("/api/simulate")
def run_simulate(
    include_oracle: bool = Query(False),
    capex_growth_2027: float = Query(0.20, ge=-0.5, le=0.6),
    capex_peak_year: int = Query(2028, ge=2026, le=2031),
    capex_decay: float = Query(-0.08, ge=-0.4, le=0.1),
    ai_share: float = Query(0.65, ge=0.3, le=0.95),
    dep_life: int = Query(6, ge=3, le=10),
    rev2026_narrow: float = Query(120.0, ge=40.0, le=250.0),
    include_cloud_ai: bool = Query(False),
    cloud_ai_2026: float = Query(80.0, ge=0.0, le=250.0),
    rev_growth: float = Query(0.60, ge=-0.2, le=1.5),
):
    p = Params(
        include_oracle=include_oracle,
        capex_growth_2027=capex_growth_2027,
        capex_peak_year=capex_peak_year,
        capex_decay=capex_decay,
        ai_share=ai_share,
        dep_life=dep_life,
        rev2026_narrow=rev2026_narrow,
        include_cloud_ai=include_cloud_ai,
        cloud_ai_2026=cloud_ai_2026,
        rev_growth=rev_growth,
    )
    return simulate(p)


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
