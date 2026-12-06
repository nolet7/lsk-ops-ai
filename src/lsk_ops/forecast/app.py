"""FastAPI app for Service 2. Run: uvicorn lsk_ops.forecast.app:app --port 8002"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from typing import Literal

import joblib
import pandas as pd
from fastapi import Depends
from pydantic import BaseModel, Field

from lsk_ops.common import DomainError, create_app
from lsk_ops.config import get_settings
from lsk_ops.forecast import train
from lsk_ops.security import require_auth

BID_FLAG_HIGH, BID_FLAG_LOW = 0.10, -0.15  # from SOP-SC-021

app = create_app(
    "lsk-forecast",
    "Service 2 - freight fair-rate model, bid scoring, tonnage forecast and ticket anomalies.",
)


@lru_cache
def models() -> dict:
    s = get_settings()
    if not (s.model_dir / "freight_rate.joblib").exists():
        train.main()
    return {
        name: joblib.load(s.model_dir / f"{name}.joblib")
        for name in ("freight_rate", "tonnage", "ticket_anomaly")
    }


class Lane(BaseModel):
    origin: str = Field(..., examples=["Mill-North"])
    destination: str = Field(..., examples=["Port-East"])
    mode: Literal["truck", "rail"] = "truck"
    distance_km: float = Field(..., gt=0, examples=[180])
    weight_t: float = Field(24.0, gt=0)
    fuel_index: float = Field(1.0, gt=0)
    ship_date: date = Field(default_factory=date.today)


class Bid(Lane):
    bid_id: str
    carrier: str
    quoted_usd_per_t: float = Field(..., gt=0)


class BidRequest(BaseModel):
    bids: list[Bid] = Field(..., min_length=1)


def _fair_rate(lanes: list[Lane]) -> list[float]:
    df = pd.DataFrame([lane.model_dump() for lane in lanes])
    df["ship_date"] = df["ship_date"].astype(str)
    return [
        round(float(x), 2) for x in models()["freight_rate"].predict(train.freight_features(df))
    ]


@app.post("/forecast/freight-rate", tags=["freight"])
def freight_rate(lane: Lane, _: dict = Depends(require_auth)) -> dict:
    return {"fair_rate_usd_per_t": _fair_rate([lane])[0], "lane": lane}


@app.post("/bids/score", tags=["freight"])
def score_bids(body: BidRequest, _: dict = Depends(require_auth)) -> dict:
    fair = _fair_rate(body.bids)
    scored = []
    for bid, rate in zip(body.bids, fair, strict=True):
        delta = (bid.quoted_usd_per_t - rate) / rate
        if delta > BID_FLAG_HIGH:
            action = "negotiate"
        elif delta < BID_FLAG_LOW:
            action = "check_service_risk"
        else:
            action = "acceptable"
        scored.append(
            {
                "bid_id": bid.bid_id,
                "carrier": bid.carrier,
                "lane": f"{bid.origin} -> {bid.destination} ({bid.mode})",
                "quoted_usd_per_t": bid.quoted_usd_per_t,
                "fair_rate_usd_per_t": rate,
                "delta_pct": round(100 * delta, 1),
                "action": action,
            }
        )
    return {"bids": scored}


@app.get("/bids/demo", tags=["freight"])
def demo_bids(_: dict = Depends(require_auth)) -> list[dict]:
    return json.loads((get_settings().demo_dir / "carrier_bids.json").read_text())


@app.get("/forecast/tonnage", tags=["planning"])
def forecast_tonnage(weeks: int = 4, _: dict = Depends(require_auth)) -> dict:
    """Recursive multi-week forecast of raw sugar shipped (tonnes)."""
    if not 1 <= weeks <= 12:
        raise DomainError("weeks must be between 1 and 12")
    hist = pd.read_csv(get_settings().demo_dir / "weekly_tonnage.csv")
    model = models()["tonnage"]
    out = []
    for _i in range(weeks):
        next_week = pd.to_datetime(hist["week"].iloc[-1]) + pd.Timedelta(weeks=1)
        row = hist.iloc[-1:].copy()
        row["week"] = next_week.date().isoformat()
        row["shipped_t"] = float("nan")
        feats = train.tonnage_features(pd.concat([hist, row], ignore_index=True)).iloc[-1:]
        pred = float(model.predict(feats[train.TONNAGE_FEATURES])[0])
        row["shipped_t"] = pred
        hist = pd.concat([hist, row], ignore_index=True)
        out.append({"week": row["week"].iloc[0], "shipped_t_forecast": round(pred, 1)})
    return {"forecast": out, "history_tail": hist.iloc[-weeks - 8 : -weeks].to_dict("records")}


@app.get("/anomalies/tickets", tags=["tickets"])
def ticket_anomalies(limit: int = 25, _: dict = Depends(require_auth)) -> dict:
    df = pd.read_csv(get_settings().demo_dir / "scale_tickets.csv")
    model = models()["ticket_anomaly"]
    feats = train.ticket_features(df)
    df["anomaly_score"] = -model.score_samples(feats)
    df["is_anomaly"] = model.predict(feats) == -1
    top = df.sort_values("anomaly_score", ascending=False).head(limit)
    return {
        "flagged": int(df["is_anomaly"].sum()),
        "total": int(len(df)),
        "top": top.round(3).to_dict(orient="records"),
    }


@app.get("/models/card", tags=["ops"])
def model_card(_: dict = Depends(require_auth)) -> dict:
    models()
    return json.loads((get_settings().model_dir / "model_card.json").read_text())
