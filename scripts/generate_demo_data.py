"""Generate synthetic LSK demo data (deterministic, seed 7). No real people, companies or records.

Usage: python scripts/generate_demo_data.py [--out data/demo]
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(7)
SEASON_START = datetime(2026, 1, 5, 5, 0)


def growers(n: int = 60) -> pd.DataFrame:
    districts = ["North", "Central", "South", "Riverside"]
    return pd.DataFrame(
        {
            "grower_id": [f"G{i:03d}" for i in range(1, n + 1)],
            "grower_name": [f"Demo Grower {i:03d}" for i in range(1, n + 1)],
            "district": RNG.choice(districts, n),
            "quota_tonnes": RNG.integers(700, 1800, n),
        }
    )


def scale_tickets(g: pd.DataFrame, n: int = 2400) -> pd.DataFrame:
    trucks = [f"TRK-{i:03d}" for i in range(1, 121)]
    rows = []
    t = SEASON_START
    for i in range(1, n + 1):
        t += timedelta(minutes=int(RNG.integers(2, 9)))
        if t.hour >= 22:  # mill receiving window 05:00-22:00
            t = (t + timedelta(days=1)).replace(hour=5, minute=int(RNG.integers(0, 30)))
        tare = float(RNG.normal(14000, 1500))
        net = float(RNG.normal(22000, 3500))
        rows.append(
            {
                "ticket_id": f"T{i:05d}",
                "truck_id": str(RNG.choice(trucks)),
                "grower_id": str(RNG.choice(g["grower_id"])),
                "station": str(RNG.choice(["SCALE-1", "SCALE-2", "SCALE-3"])),
                "delivered_at": t.isoformat(timespec="minutes"),
                "gross_kg": round(tare + net, 1),
                "tare_kg": round(tare, 1),
                "net_kg": round(net, 1),
                "sucrose_pct": round(float(RNG.normal(13.0, 1.2)), 2),
            }
        )
    df = pd.DataFrame(rows)
    # Inject realistic errors for the validator and anomaly model to catch (~4%).
    bad = RNG.choice(df.index, size=int(n * 0.04), replace=False)
    for k, idx in enumerate(bad):
        kind = k % 6
        if kind == 0:  # gross below tare (weights swapped)
            df.loc[idx, ["gross_kg", "tare_kg"]] = df.loc[idx, ["tare_kg", "gross_kg"]].values
        elif kind == 1:  # net not equal gross - tare (keying error)
            df.loc[idx, "net_kg"] = df.loc[idx, "net_kg"] + 1800
        elif kind == 2:  # overweight load
            df.loc[idx, "gross_kg"] = 52000.0
            df.loc[idx, "net_kg"] = round(52000.0 - df.loc[idx, "tare_kg"], 1)
        elif kind == 3:  # outside receiving window
            ts = datetime.fromisoformat(df.loc[idx, "delivered_at"]).replace(hour=2)
            df.loc[idx, "delivered_at"] = ts.isoformat(timespec="minutes")
        elif kind == 4:  # duplicate ticket number
            df.loc[idx, "ticket_id"] = df.loc[max(idx - 1, 0), "ticket_id"]
        else:  # implausible sucrose reading
            df.loc[idx, "sucrose_pct"] = 24.5
    return df


def freight_history(n: int = 3000) -> pd.DataFrame:
    lanes = [
        ("Mill-North", "Port-East", 180),
        ("Mill-North", "Refinery-A", 420),
        ("Port-East", "Refinery-A", 260),
        ("Refinery-A", "DC-Central", 310),
        ("Refinery-A", "DC-South", 540),
        ("Refinery-B", "DC-Central", 150),
        ("Refinery-B", "Customer-Bakery", 95),
        ("DC-Central", "Customer-Beverage", 220),
    ]
    carriers = ["Carrier-A", "Carrier-B", "Carrier-C", "Carrier-D", "Carrier-E"]
    rows = []
    start = datetime(2024, 1, 1)
    for _ in range(n):
        o, d, km = lanes[int(RNG.integers(0, len(lanes)))]
        date = start + timedelta(days=int(RNG.integers(0, 730)))
        mode = str(RNG.choice(["truck", "rail"], p=[0.8, 0.2]))
        weight = float(RNG.uniform(18, 26)) if mode == "truck" else float(RNG.uniform(80, 100))
        fuel = 1.0 + 0.15 * np.sin(date.timetuple().tm_yday / 365 * 2 * np.pi) + RNG.normal(0, 0.03)
        peak = 1.12 if date.month in (10, 11, 12) else 1.0
        base = (0.11 if mode == "truck" else 0.06) * km
        rate = base * fuel * peak + 4 + RNG.normal(0, 1.5)
        carrier = str(RNG.choice(carriers))
        rate *= {"Carrier-A": 1.0, "Carrier-B": 1.04, "Carrier-C": 0.97}.get(carrier, 1.02)
        rows.append(
            {
                "ship_date": date.date().isoformat(),
                "origin": o,
                "destination": d,
                "mode": mode,
                "distance_km": km,
                "weight_t": round(weight, 1),
                "fuel_index": round(float(fuel), 3),
                "carrier": carrier,
                "rate_usd_per_t": round(float(rate), 2),
            }
        )
    return pd.DataFrame(rows).sort_values("ship_date")


def carrier_bids() -> list[dict]:
    bids = []
    for i, (o, d, km, mode, quoted) in enumerate(
        [
            ("Mill-North", "Port-East", 180, "truck", 25.0),
            ("Mill-North", "Port-East", 180, "truck", 33.5),
            ("Refinery-A", "DC-South", 540, "truck", 71.0),
            ("Refinery-A", "DC-South", 540, "truck", 62.0),
            ("Refinery-B", "Customer-Bakery", 95, "truck", 19.9),
            ("Port-East", "Refinery-A", 260, "rail", 21.0),
        ],
        start=1,
    ):
        bids.append(
            {
                "bid_id": f"BID-{i:03d}",
                "carrier": f"Carrier-{'ABCDEF'[i - 1]}",
                "origin": o,
                "destination": d,
                "distance_km": km,
                "mode": mode,
                "weight_t": 24.0 if mode == "truck" else 90.0,
                "quoted_usd_per_t": quoted,
                "valid_until": "2027-03-31",
                "notes": "Demo bid document (stored in MongoDB in production).",
            }
        )
    return bids


def weekly_tonnage(weeks: int = 104) -> pd.DataFrame:
    idx = pd.date_range("2025-01-06", periods=weeks, freq="W-MON")
    season = np.clip(np.sin((idx.dayofyear.values - 10) / 365 * 2 * np.pi) * 1.2, 0, None)
    cane = 9000 * season + RNG.normal(0, 400, weeks) + 500
    cane = np.clip(cane, 0, None)
    throughput = cane * 0.115 + RNG.normal(0, 40, weeks)
    sales = 650 + 120 * np.cos(idx.dayofyear.values / 365 * 2 * np.pi) + RNG.normal(0, 30, weeks)
    shipped = 0.6 * throughput + 0.4 * sales + RNG.normal(0, 25, weeks)
    return pd.DataFrame(
        {
            "week": idx.date.astype(str),
            "cane_delivered_t": cane.round(1),
            "raw_sugar_produced_t": np.clip(throughput, 0, None).round(1),
            "committed_sales_t": sales.round(1),
            "shipped_t": np.clip(shipped, 0, None).round(1),
        }
    )


def finance(n: int = 120) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    vendors = ["Packaging Co", "Lime Supply", "Spare Parts Ltd", "Bag Mill", "Fuel Depot"]
    pos, receipts, invoices = [], [], []
    for i in range(1, n + 1):
        qty = int(RNG.integers(10, 500))
        price = round(float(RNG.uniform(5, 120)), 2)
        po = f"PO-{7000 + i}"
        vendor = str(RNG.choice(vendors))
        pos.append({"po_number": po, "vendor": vendor, "qty": qty, "unit_price": price})
        r_qty = qty if RNG.random() > 0.08 else qty - int(RNG.integers(1, 10))
        receipts.append({"po_number": po, "received_qty": r_qty})
        inv_price = price if RNG.random() > 0.07 else round(price * 1.06, 2)
        inv_qty = qty if RNG.random() > 0.05 else qty + 5
        invoices.append(
            {
                "invoice_id": f"INV-{90000 + i}",
                "po_number": po if RNG.random() > 0.03 else f"PO-{9999 - i}",
                "vendor": vendor,
                "qty": inv_qty,
                "unit_price": inv_price,
                "currency": "EUR",
                "invoice_text": (
                    f"Invoice INV-{90000 + i} from {vendor}. Reference {po}. "
                    f"Quantity {inv_qty} at EUR {inv_price} each."
                ),
            }
        )
    return pd.DataFrame(pos), pd.DataFrame(receipts), pd.DataFrame(invoices)


IT_TICKETS = {
    "copilot_governance": [
        "How do I move my Copilot agent out of the Default environment?",
        "My Power Automate flow is in Default, which departmental Dev environment should I use?",
        "Who approves promoting my Copilot agent from Dev to Prod?",
        "I got an email that my agent will be retired, what do I need to do?",
        "Can I still create new agents in the Default environment?",
        "How many Copilot credits does my department have?",
    ],
    "access": [
        "I need access to the finance shared drive",
        "Please add me to the supply chain Teams channel",
        "Request maker access in the Supply Chain Dev environment",
        "Cannot open the SAP report, says no authorization",
    ],
    "password": [
        "Locked out of my account after password change",
        "Need a password reset for my laptop",
        "MFA prompt keeps failing on my phone",
        "Forgot my password and cannot log in",
    ],
    "hardware": [
        "Laptop screen flickering at the scale house",
        "Printer at the weighbridge is jammed again",
        "Docking station not detecting monitor",
        "Barcode scanner not reading truck tags",
    ],
    "network": [
        "VPN disconnects every few minutes",
        "Wi-Fi is down in the packaging warehouse",
        "Teams calls are choppy from the mill office",
        "Cannot reach the intranet from the plant network",
    ],
}


def it_tickets() -> pd.DataFrame:
    rows = []
    n = 1
    for category, texts in IT_TICKETS.items():
        for text in texts:
            for variant in ("", " urgent", " please help", " since this morning"):
                rows.append(
                    {"ticket_id": f"INC{n:05d}", "text": text + variant, "category": category}
                )
                n += 1
    return pd.DataFrame(rows).sample(frac=1.0, random_state=7).reset_index(drop=True)


def workloads(n: int = 150) -> pd.DataFrame:
    depts = ["Finance", "Supply Chain", "Operations", "IT", "Sales", "HR"]
    types = ["Copilot agent", "Power Automate flow", "Power App"]
    rows = []
    for i in range(1, n + 1):
        has_owner = RNG.random() > 0.22
        rows.append(
            {
                "workload_id": f"WL-{i:04d}",
                "name": f"{RNG.choice(['Invoice', 'Freight', 'Shift', 'Leave', 'Scale', 'Sales'])} "
                f"{RNG.choice(['helper', 'tracker', 'bot', 'approval', 'report'])} {i}",
                "type": str(RNG.choice(types, p=[0.35, 0.45, 0.2])),
                "department": str(RNG.choice(depts)),
                "owner_role": (
                    str(RNG.choice(["Analyst", "Coordinator", "Manager", "Engineer"]))
                    if has_owner
                    else ""
                ),
                "environment": "Default",
                "last_run_days_ago": int(RNG.choice([1, 3, 7, 20, 45, 90, 200])),
                "runs_last_30d": int(RNG.choice([0, 0, 2, 10, 40, 150, 600])),
                "users": int(RNG.integers(1, 80)),
                "uses_sensitive_connector": bool(RNG.random() < 0.25),
                "credits_month": int(RNG.integers(0, 400)),
                "business_critical": bool(RNG.random() < 0.15),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data/demo")
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)

    g = growers()
    g.to_csv(out / "growers.csv", index=False)
    scale_tickets(g).to_csv(out / "scale_tickets.csv", index=False)
    freight_history().to_csv(out / "freight_history.csv", index=False)
    (out / "carrier_bids.json").write_text(json.dumps(carrier_bids(), indent=2))
    weekly_tonnage().to_csv(out / "weekly_tonnage.csv", index=False)
    pos, receipts, invoices = finance()
    pos.to_csv(out / "purchase_orders.csv", index=False)
    receipts.to_csv(out / "goods_receipts.csv", index=False)
    invoices.to_csv(out / "invoices.csv", index=False)
    it_tickets().to_csv(out / "it_tickets.csv", index=False)
    workloads().to_csv(out / "workloads.csv", index=False)
    print(f"Demo data written to {out.resolve()}")


if __name__ == "__main__":
    main()
