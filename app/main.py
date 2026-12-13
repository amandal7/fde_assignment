from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from app.metrics import (
    get_regions,
    get_q1_summary,
    get_region_breakdown,
    get_worst_outlets,
    get_cold_chain_and_returns,
)
from app.prices import get_price_comparison
from app.ask import answer_question

app = FastAPI(title="Kestrel Provisions — Supply Chain Control Tower")
templates = Jinja2Templates(directory="templates")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def control_tower(
    request: Request,
    # region_id: int | None = Query(default=None),
    region_id: str | None = Query(default=None),
    city: str | None = Query(default=None),
    q: str = Query(default=""),
):
    parsed_region_id = int(region_id) if (region_id and region_id.isdigit()) else None

    # regions = get_regions()
    # summary = get_q1_summary(region_id=region_id)
    # region_rows = get_region_breakdown()
    # worst_outlets = get_worst_outlets(region_id=region_id, limit=10)
    # cold_returns = get_cold_chain_and_returns(region_id=region_id)
    # prices = get_price_comparison(city=city or None, limit=12)
    # ask_result = answer_question(q) if q.strip() else None

    regions = get_regions()
    summary = get_q1_summary(region_id=parsed_region_id)
    region_rows = get_region_breakdown()
    worst_outlets = get_worst_outlets(region_id=parsed_region_id, limit=10)
    cold_returns = get_cold_chain_and_returns(region_id=parsed_region_id)
    prices = get_price_comparison(city=city or None, limit=12)
    ask_result = answer_question(q) if q.strip() else None

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "regions": regions,
            "selected_region": parsed_region_id,
            "selected_city": city or "",
            "summary": summary,
            "region_rows": region_rows,
            "worst_outlets": worst_outlets,
            "cold_returns": cold_returns,
            "prices": prices,
            "q": q,
            "ask_result": ask_result,
        },
    )

