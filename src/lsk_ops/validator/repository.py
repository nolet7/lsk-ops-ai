"""SQL persistence for tickets and validation results (ELT: load raw, then transform)."""

from __future__ import annotations

import json

import pandas as pd
from sqlalchemy import text

from lsk_ops.config import get_settings
from lsk_ops.db import get_engine
from lsk_ops.validator.rules import validate_many
from lsk_ops.validator.schemas import ScaleTicket, ValidationResult


def load_quotas_kg() -> dict[str, float]:
    df = pd.read_csv(get_settings().demo_dir / "growers.csv")
    return {r.grower_id: float(r.quota_tonnes) * 1000 for r in df.itertuples()}


def seed_if_empty() -> int:
    """Extract + Load raw tickets, then Transform by running the rules and storing results."""
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS ticket_results ("
                "row_id INTEGER PRIMARY KEY, ticket_id TEXT, grower_id TEXT, delivered_at TEXT, "
                "net_kg REAL, status TEXT, rules TEXT)"
            )
        )
        count = conn.execute(text("SELECT COUNT(*) FROM ticket_results")).scalar_one()
    if count:
        return int(count)

    raw = pd.read_csv(get_settings().demo_dir / "scale_tickets.csv")
    raw.to_sql("raw_scale_tickets", engine, if_exists="replace", index=False)  # Load
    tickets = [ScaleTicket(**rec) for rec in raw.to_dict(orient="records")]
    results = validate_many(tickets, load_quotas_kg())  # Transform
    rows = [
        {
            "row_id": i,
            "ticket_id": t.ticket_id,
            "grower_id": t.grower_id,
            "delivered_at": t.delivered_at.isoformat(),
            "net_kg": t.net_kg,
            "status": r.status,
            "rules": json.dumps([h.rule_id for h in r.hits]),
        }
        for i, (t, r) in enumerate(zip(tickets, results, strict=True))
    ]
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ticket_results VALUES "
                "(:row_id, :ticket_id, :grower_id, :delivered_at, :net_kg, :status, :rules)"
            ),
            rows,
        )
    return len(rows)


def exception_summary() -> dict:
    df = pd.read_sql("SELECT * FROM ticket_results", get_engine())
    by_rule: dict[str, int] = {}
    for rules in df["rules"]:
        for rule_id in json.loads(rules):
            by_rule[rule_id] = by_rule.get(rule_id, 0) + 1
    status_counts = df["status"].value_counts().to_dict()
    return {
        "total_tickets": int(len(df)),
        "status": {k: int(v) for k, v in status_counts.items()},
        "by_rule": dict(sorted(by_rule.items())),
        "exception_rate_pct": round(100 * (df["status"] != "ok").mean(), 2),
    }


def list_exceptions(limit: int = 50) -> list[dict]:
    df = pd.read_sql(
        text("SELECT * FROM ticket_results WHERE status != 'ok' ORDER BY row_id LIMIT :n"),
        get_engine(),
        params={"n": limit},
    )
    df["rules"] = df["rules"].map(json.loads)
    return df.drop(columns=["row_id"]).to_dict(orient="records")


def to_summary(results: list[ValidationResult]) -> dict:
    by_rule: dict[str, int] = {}
    for r in results:
        for h in r.hits:
            by_rule[h.rule_id] = by_rule.get(h.rule_id, 0) + 1
    return {
        "total": len(results),
        "ok": sum(r.status == "ok" for r in results),
        "review": sum(r.status == "review" for r in results),
        "blocked": sum(r.status == "blocked" for r in results),
        "by_rule": by_rule,
        "results": results,
    }
