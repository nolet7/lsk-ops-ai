"""FastAPI app for the solo capstone. Run: uvicorn lsk_ops.governance.app:app --port 8004"""

from __future__ import annotations

from functools import lru_cache

import pandas as pd
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from lsk_ops.common import create_app
from lsk_ops.config import get_settings
from lsk_ops.governance.scoring import Workload, decide, owner_email, risk_score, score_frame
from lsk_ops.governance.scoring import value_score as vscore
from lsk_ops.security import require_auth

app = create_app(
    "lsk-governance",
    "Capstone - inventories Default-environment workloads and recommends migrate or retire.",
)


@lru_cache
def inventory() -> pd.DataFrame:
    return score_frame(pd.read_csv(get_settings().demo_dir / "workloads.csv"))


class WorkloadBatch(BaseModel):
    workloads: list[Workload] = Field(..., min_length=1)


@app.get("/workloads/summary", tags=["governance"])
def summary(_: dict = Depends(require_auth)) -> dict:
    df = inventory()
    by_dept = (
        df.groupby(["department", "decision"]).size().unstack(fill_value=0).reset_index()
    ).to_dict(orient="records")
    return {
        "total": int(len(df)),
        "decisions": {k: int(v) for k, v in df["decision"].value_counts().items()},
        "without_owner": int((df["owner_role"].fillna("") == "").sum()),
        "sensitive_connectors": int(df["uses_sensitive_connector"].sum()),
        "credits_reclaimable_month": int(df.loc[df["decision"] == "retire", "credits_month"].sum()),
        "by_department": by_dept,
    }


@app.get("/workloads", tags=["governance"])
def list_workloads(
    decision: str | None = None, department: str | None = None, _: dict = Depends(require_auth)
) -> list[dict]:
    df = inventory()
    if decision:
        df = df[df["decision"] == decision]
    if department:
        df = df[df["department"] == department]
    return df.sort_values(["risk_score", "value_score"], ascending=False).to_dict("records")


@app.post("/workloads/score", tags=["governance"])
def score(body: WorkloadBatch, _: dict = Depends(require_auth)) -> list[dict]:
    out = []
    for w in body.workloads:
        decision, notes = decide(w)
        out.append(
            {
                "workload_id": w.workload_id,
                "value_score": vscore(w),
                "risk_score": risk_score(w),
                "decision": decision,
                "notes": notes,
            }
        )
    return out


@app.get("/workloads/{workload_id}/owner-email", tags=["governance"])
def draft_email(workload_id: str, _: dict = Depends(require_auth)) -> dict:
    df = inventory()
    match = df[df["workload_id"] == workload_id]
    if match.empty:
        raise HTTPException(404, "workload not found")
    return {"draft": owner_email(match.iloc[0].to_dict()), "status": "draft_for_review"}
