"""Transparent value/risk scoring and a MECE decision rule for each workload (POL-IT-014).

Decisions (mutually exclusive, collectively exhaustive):
  assign_owner    -> no owner: refer to department lead before anything else
  retire          -> idle (no runs in 30 days and last run > 60 days ago) and not critical
  migrate_prod    -> high value; needs security review if it uses a sensitive connector
  migrate_dev     -> everything else: move to the department Dev environment, test, then decide
"""

from __future__ import annotations

from typing import Literal

import pandas as pd
from pydantic import BaseModel

Decision = Literal["assign_owner", "retire", "migrate_prod", "migrate_dev"]


class Workload(BaseModel):
    workload_id: str
    name: str
    type: str
    department: str
    owner_role: str = ""
    environment: str = "Default"
    last_run_days_ago: int
    runs_last_30d: int
    users: int
    uses_sensitive_connector: bool
    credits_month: int
    business_critical: bool


def value_score(w: Workload) -> float:
    """0-100: usage, reach and criticality."""
    usage = min(w.runs_last_30d / 150, 1.0) * 45
    reach = min(w.users / 50, 1.0) * 25
    crit = 30 if w.business_critical else 0
    return round(usage + reach + crit, 1)


def risk_score(w: Workload) -> float:
    """0-100: data sensitivity, missing owner, credit burn."""
    sens = 45 if w.uses_sensitive_connector else 0
    orphan = 35 if not w.owner_role else 0
    burn = min(w.credits_month / 400, 1.0) * 20
    return round(sens + orphan + burn, 1)


def decide(w: Workload) -> tuple[Decision, list[str]]:
    v = value_score(w)
    notes: list[str] = []
    if not w.owner_role:
        return "assign_owner", ["No owner identified - refer to department lead (POL-IT-014)"]
    if w.runs_last_30d == 0 and w.last_run_days_ago > 60 and not w.business_critical:
        return "retire", [f"Idle for {w.last_run_days_ago} days"]
    if v >= 55 or w.business_critical:
        if w.uses_sensitive_connector:
            notes.append("Sensitive connector - security review before Prod")
        return "migrate_prod", notes + ["Export as Solution -> Dev -> test -> promote to Prod"]
    return "migrate_dev", ["Export as Solution -> import to department Dev -> test"]


def score_frame(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for rec in df.fillna({"owner_role": ""}).to_dict(orient="records"):
        w = Workload(**rec)
        decision, notes = decide(w)
        rows.append(
            {
                **rec,
                "value_score": value_score(w),
                "risk_score": risk_score(w),
                "decision": decision,
                "notes": "; ".join(notes),
            }
        )
    return pd.DataFrame(rows)


def owner_email(row: dict) -> str:
    """Draft for human review - never sent automatically."""
    action = {
        "migrate_prod": "migrate it to your department's Dev environment, test it, and promote it "
        "to Prod through the review process",
        "migrate_dev": "migrate it to your department's Dev environment and test it",
        "retire": "retire it, as it has not run recently",
        "assign_owner": "confirm who owns it",
    }[row["decision"]]
    return (
        f"Subject: Action needed - {row['name']} ({row['workload_id']})\n\n"
        f"Hello,\n\nYour {row['type']} '{row['name']}' is in the Default environment, where new "
        f"work can no longer be created. Our recommendation is to {action}. "
        f"Notes: {row['notes'] or 'none'}.\n\nPlease reply to confirm migrate or retire.\n"
        f"- AI Center of Excellence"
    )
