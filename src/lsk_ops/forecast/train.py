"""Model training (Module 5): features, cross-validation, tuning, tracking, versioned artifacts.

Run: python -m lsk_ops.forecast.train
MLflow logging switches on automatically when `mlflow` is installed (set MLFLOW_TRACKING_URI).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, IsolationForest
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error
from sklearn.model_selection import GridSearchCV, KFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from lsk_ops.config import get_settings
from lsk_ops.logging_setup import get_logger, log_event

log = get_logger("lsk-train")

FREIGHT_CAT = ["origin", "destination", "mode"]
FREIGHT_NUM = ["distance_km", "weight_t", "fuel_index", "month", "peak_season"]
TONNAGE_FEATURES = ["lag_1", "lag_2", "lag_4", "cane_lag_1", "sales_lag_1", "week_sin", "week_cos"]
TICKET_FEATURES = ["gross_kg", "tare_kg", "net_kg", "sucrose_pct", "net_gap_kg", "hour"]


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def freight_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    month = pd.to_datetime(out["ship_date"]).dt.month
    out["month"] = month
    out["peak_season"] = month.isin([10, 11, 12]).astype(int)
    return out[FREIGHT_CAT + FREIGHT_NUM]


def tonnage_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    week = pd.to_datetime(out["week"]).dt.isocalendar().week.astype(float)
    out["week_sin"] = np.sin(2 * np.pi * week / 52)
    out["week_cos"] = np.cos(2 * np.pi * week / 52)
    for k in (1, 2, 4):
        out[f"lag_{k}"] = out["shipped_t"].shift(k)
    out["cane_lag_1"] = out["cane_delivered_t"].shift(1)
    out["sales_lag_1"] = out["committed_sales_t"].shift(1)
    return out


def ticket_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["net_gap_kg"] = (out["gross_kg"] - out["tare_kg"] - out["net_kg"]).abs()
    out["hour"] = pd.to_datetime(out["delivered_at"]).dt.hour
    return out[TICKET_FEATURES]


def train_freight(demo: Path) -> tuple[Pipeline, dict]:
    df = pd.read_csv(demo / "freight_history.csv")
    X, y = freight_features(df), df["rate_usd_per_t"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=7)
    pipe = Pipeline(
        [
            (
                "prep",
                ColumnTransformer(
                    [("cat", OneHotEncoder(handle_unknown="ignore"), FREIGHT_CAT)],
                    remainder="passthrough",
                ),
            ),
            ("model", GradientBoostingRegressor(random_state=7)),
        ]
    )
    search = GridSearchCV(
        pipe,
        {"model__n_estimators": [150, 300], "model__max_depth": [2, 3]},
        cv=KFold(3, shuffle=True, random_state=7),
        scoring="neg_mean_absolute_error",
        n_jobs=1,
    )
    search.fit(X_tr, y_tr)
    pred = search.predict(X_te)
    metrics = {
        "mae_usd_per_t": round(float(mean_absolute_error(y_te, pred)), 3),
        "mape": round(float(mean_absolute_percentage_error(y_te, pred)), 4),
        "best_params": search.best_params_,
    }
    return search.best_estimator_, metrics


def train_tonnage(demo: Path) -> tuple[GradientBoostingRegressor, dict]:
    df = tonnage_features(pd.read_csv(demo / "weekly_tonnage.csv")).dropna()
    split = int(len(df) * 0.8)  # time-ordered split: never train on the future
    tr, te = df.iloc[:split], df.iloc[split:]
    model = GradientBoostingRegressor(n_estimators=200, max_depth=2, random_state=7)
    model.fit(tr[TONNAGE_FEATURES], tr["shipped_t"])
    pred = model.predict(te[TONNAGE_FEATURES])
    naive = te["lag_1"]  # baseline: "same as last week", like the current spreadsheet
    metrics = {
        "mape_model": round(float(mean_absolute_percentage_error(te["shipped_t"], pred)), 4),
        "mape_naive_baseline": round(
            float(mean_absolute_percentage_error(te["shipped_t"], naive)), 4
        ),
    }
    return model, metrics


def train_ticket_anomaly(demo: Path) -> tuple[IsolationForest, dict]:
    X = ticket_features(pd.read_csv(demo / "scale_tickets.csv"))
    model = IsolationForest(n_estimators=200, contamination=0.04, random_state=7).fit(X)
    flagged = int((model.predict(X) == -1).sum())
    return model, {"tickets": int(len(X)), "flagged": flagged}


def _log_mlflow(name: str, metrics: dict, params: dict) -> None:
    try:
        import mlflow  # optional dependency
    except ImportError:
        return
    mlflow.set_experiment("lsk-ops-ai")
    with mlflow.start_run(run_name=name):
        mlflow.log_params(params)
        mlflow.log_metrics({k: v for k, v in metrics.items() if isinstance(v, int | float)})


def main() -> dict:
    s = get_settings()
    s.model_dir.mkdir(parents=True, exist_ok=True)
    data_versions = {p.name: _hash(p) for p in sorted(s.demo_dir.glob("*.csv"))}
    report: dict = {"trained_at": datetime.now(UTC).isoformat(), "data_versions": data_versions}

    for name, trainer in (
        ("freight_rate", train_freight),
        ("tonnage", train_tonnage),
        ("ticket_anomaly", train_ticket_anomaly),
    ):
        model, metrics = trainer(s.demo_dir)
        joblib.dump(model, s.model_dir / f"{name}.joblib")
        report[name] = metrics
        params = metrics.get("best_params", {}) if isinstance(metrics, dict) else {}
        _log_mlflow(name, metrics, params)
        log_event(log, "model trained", model=name, **{k: str(v) for k, v in metrics.items()})

    (s.model_dir / "model_card.json").write_text(json.dumps(report, indent=2, default=str))
    return report


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, default=str))
